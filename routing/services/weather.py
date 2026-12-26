"""Hourly weather forecasts from Open-Meteo, fetched in multi-coordinate batches.

Units: requests use wind_speed_unit=mph and precipitation_unit=inch. With
precipitation_unit=inch Open-Meteo reports both `rain` and `snowfall` in inches
(checked against the live `hourly_units` response), and hourly values are the
accumulation over the preceding hour, so they are used directly as in/hr.

Open-Meteo hourly timestamps mark the end of the accumulation period for rain
and snowfall, while wind is an instantaneous value. For a checkpoint ETA the
hourly slot whose period contains the ETA is used (the next whole hour), which
matches the precipitation period and stays within 30 minutes for wind.
"""
from __future__ import annotations

import bisect
import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Sequence, Tuple

import requests
from django.conf import settings
from django.core.cache import cache

USER_AGENT = "WeatherTruckRouting/1.0 (github.com/Arslan7866/weather-truck-routing)"
HOURLY_VARS = "wind_speed_10m,wind_gusts_10m,rain,snowfall,temperature_2m,weather_code"
BATCH_SIZE = 60
CACHE_SECONDS = 30 * 60


class WeatherError(RuntimeError):
    """Raised when the weather service cannot be reached."""


@dataclass
class HourlyForecast:
    times: List[datetime]
    wind: List[float]
    gust: List[float]
    rain: List[float]
    snow: List[float]
    temp: List[float]
    code: List[int]

    def index_for(self, when: datetime) -> int:
        """Index of the hourly slot that contains `when`."""
        slot = when.replace(minute=0, second=0, microsecond=0)
        if slot < when:
            slot += timedelta(hours=1)
        i = bisect.bisect_left(self.times, slot)
        if i >= len(self.times):
            return len(self.times) - 1
        return i

    def at(self, when: datetime) -> Dict:
        i = self.index_for(when)
        return {
            "forecast_time": self.times[i],
            "wind_mph": self.wind[i],
            "wind_gust_mph": self.gust[i],
            "rain_in_hr": self.rain[i],
            "snow_in_hr": self.snow[i],
            "temperature_c": self.temp[i],
            "weather_code": self.code[i],
        }


def _num(values, i, default=0.0) -> float:
    try:
        v = values[i]
    except (IndexError, TypeError):
        return default
    if v is None:
        return default
    return float(v)


def _parse(item: dict) -> HourlyForecast:
    h = item["hourly"]
    times = [
        datetime.fromisoformat(t).replace(tzinfo=timezone.utc) for t in h["time"]
    ]
    n = len(times)
    return HourlyForecast(
        times=times,
        wind=[_num(h.get("wind_speed_10m"), i) for i in range(n)],
        gust=[_num(h.get("wind_gusts_10m"), i) for i in range(n)],
        rain=[_num(h.get("rain"), i) for i in range(n)],
        snow=[_num(h.get("snowfall"), i) for i in range(n)],
        temp=[_num(h.get("temperature_2m"), i, None) for i in range(n)],
        code=[int(_num(h.get("weather_code"), i)) for i in range(n)],
    )


def _fetch_batch(points: Sequence[Tuple[float, float]], forecast_days: int) -> List[HourlyForecast]:
    params = {
        "latitude": ",".join(f"{lat:.3f}" for lat, _ in points),
        "longitude": ",".join(f"{lng:.3f}" for _, lng in points),
        "hourly": HOURLY_VARS,
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "forecast_days": str(forecast_days),
        "past_days": "1",
        "timezone": "UTC",
    }
    try:
        resp = requests.get(
            settings.OPEN_METEO_URL,
            params=params,
            headers={"User-Agent": USER_AGENT},
            timeout=25,
        )
        resp.raise_for_status()
        data = resp.json()
    except (requests.RequestException, ValueError) as exc:
        raise WeatherError(f"Weather service request failed: {exc}") from exc

    if isinstance(data, dict):
        if data.get("error"):
            raise WeatherError(f"Weather service error: {data.get('reason')}")
        data = [data]
    if len(data) != len(points):
        raise WeatherError("Weather service returned an unexpected number of locations.")
    return [_parse(item) for item in data]


def fetch_forecasts(
    points: Sequence[Tuple[float, float]], forecast_days: int = 5
) -> Tuple[List[HourlyForecast], int]:
    """Return one hourly forecast per point, and the number of HTTP calls made.

    Points are rounded to 3 decimals (~100 m) for caching, which is far finer
    than the weather model grid.
    """
    results: List[HourlyForecast] = [None] * len(points)  # type: ignore[list-item]
    missing: Dict[Tuple[float, float], List[int]] = {}
    for i, (lat, lng) in enumerate(points):
        key = (round(lat, 3), round(lng, 3))
        cached = cache.get(f"wx:{forecast_days}:{key[0]}:{key[1]}")
        if cached is not None:
            results[i] = cached
        else:
            missing.setdefault(key, []).append(i)

    unique = list(missing.keys())
    batches = [unique[i : i + BATCH_SIZE] for i in range(0, len(unique), BATCH_SIZE)]
    if batches:
        with ThreadPoolExecutor(max_workers=min(4, len(batches))) as pool:
            fetched = list(pool.map(lambda b: _fetch_batch(b, forecast_days), batches))
        for batch, forecasts in zip(batches, fetched):
            for key, fc in zip(batch, forecasts):
                cache.set(f"wx:{forecast_days}:{key[0]}:{key[1]}", fc, timeout=CACHE_SECONDS)
                for i in missing[key]:
                    results[i] = fc
    return results, len(batches)


def forecast_days_needed(latest: datetime, now: datetime) -> int:
    hours = (latest - now).total_seconds() / 3600.0
    days = int(math.ceil(hours / 24.0)) + 1
    return max(2, min(16, days))
