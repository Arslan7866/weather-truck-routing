from __future__ import annotations

import csv
import gzip
import re
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

import requests
from django.conf import settings
from django.core.cache import cache

US_STATES: Dict[str, str] = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming", "DC": "District of Columbia",
}

STATE_NAME_TO_CODE: Dict[str, str] = {v.lower(): k for k, v in US_STATES.items()}
STATE_NAME_TO_CODE["washington dc"] = "DC"
STATE_NAME_TO_CODE["washington d c"] = "DC"
STATE_NAME_TO_CODE["d c"] = "DC"

NON_US_COUNTRY_HINTS = {
    "uk", "united kingdom", "england", "scotland", "wales", "canada", "mexico",
    "france", "germany", "italy", "spain", "japan", "china", "india", "pakistan",
    "australia", "brazil", "russia", "netherlands", "switzerland", "sweden",
    "norway", "ireland", "ontario", "quebec", "alberta", "british columbia",
}

_CITY_REPLS = [
    (re.compile(r"^st\s+"), "saint "),
    (re.compile(r"^ste\s+"), "sainte "),
    (re.compile(r"^ft\s+"), "fort "),
    (re.compile(r"^mt\s+"), "mount "),
    (re.compile(r"^pt\s+"), "point "),
    (re.compile(r"^n\s+"), "north "),
    (re.compile(r"^s\s+"), "south "),
    (re.compile(r"^e\s+"), "east "),
    (re.compile(r"^w\s+"), "west "),
    (re.compile(r"^so\s+"), "south "),
    (re.compile(r"^no\s+"), "north "),
    (re.compile(r"\bjct\b"), "junction"),
    (re.compile(r"\bhts\b"), "heights"),
    (re.compile(r"\bspgs\b"), "springs"),
    (re.compile(r"\bspg\b"), "spring"),
    (re.compile(r"\bcty\b"), "city"),
    (re.compile(r"\btwp\b"), "township"),
    (re.compile(r"\bvlg\b"), "village"),
    (re.compile(r"\bpk\b"), "park"),
    (re.compile(r"\bctr\b"), "center"),
    (re.compile(r"\bbch\b"), "beach"),
]

_COORD_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")
_ZIP_RE = re.compile(r"^\s*(\d{5})(?:-\d{4})?\s*$")
_TRAILING_USA_RE = re.compile(r",?\s*(?:usa|u\.s\.a\.|us|u\.s\.|united states(?: of america)?)\s*$", re.I)


class GeocodingError(ValueError):
    """Raised when a location cannot be resolved or is outside the United States."""


@dataclass(frozen=True)
class GeoPoint:
    query: str
    display_name: str
    latitude: float
    longitude: float
    state: Optional[str] = None
    external_calls: int = 0


def normalize_city(name: str) -> str:
    s = name.strip().lower()
    s = s.replace(".", " ").replace("-", " ").replace("'", "").replace(",", " ")
    s = re.sub(r"\s+", " ", s).strip()
    for pat, rep in _CITY_REPLS:
        s = pat.sub(rep, s)
    return re.sub(r"\s+", " ", s).strip()


def is_in_usa_bounds(lat: float, lon: float) -> bool:
    """Bounding box check covering CONUS, Alaska, and Hawaii."""
    if 24.3 <= lat <= 49.5 and -125.0 <= lon <= -66.8:
        return True
    if 51.2 <= lat <= 71.5 and -179.2 <= lon <= -129.9:
        return True
    if 18.8 <= lat <= 22.3 and -160.3 <= lon <= -154.7:
        return True
    return False


class USGazetteer:
    """Offline US city and ZIP code gazetteer loaded once from gzipped CSVs."""

    def __init__(self) -> None:
        self._loaded = False
        self.city_state: Dict[Tuple[str, str], Tuple[float, float, int]] = {}
        self.city_state_nospace: Dict[Tuple[str, str], Tuple[float, float, int]] = {}
        self.city_only: Dict[str, Tuple[str, float, float, int]] = {}
        self.zips: Dict[str, Tuple[str, str, float, float]] = {}

    def ensure_loaded(self) -> None:
        if self._loaded:
            return
        with gzip.open(settings.US_CITIES_GAZETTEER_PATH, "rt", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                cn = row["city_norm"]
                st = row["state"]
                lat = float(row["lat"])
                lon = float(row["lon"])
                pop = int(row["pop"]) if row["pop"] else 0
                self.city_state[(cn, st)] = (lat, lon, pop)

                ns = (cn.replace(" ", ""), st)
                prev_ns = self.city_state_nospace.get(ns)
                if prev_ns is None or pop > prev_ns[2]:
                    self.city_state_nospace[ns] = (lat, lon, pop)

                prev_city = self.city_only.get(cn)
                if prev_city is None or pop > prev_city[3]:
                    self.city_only[cn] = (st, lat, lon, pop)

        with gzip.open(settings.US_ZIPS_GAZETTEER_PATH, "rt", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                self.zips[row["zip"]] = (
                    row["city"],
                    row["state"],
                    float(row["lat"]),
                    float(row["lon"]),
                )
        self._loaded = True

    def lookup_city_state(self, city: str, state: str) -> Optional[Tuple[float, float]]:
        self.ensure_loaded()
        st = state.strip().upper()
        if st not in US_STATES:
            return None
        cn = normalize_city(city)
        hit = self.city_state.get((cn, st))
        if hit is not None:
            return hit[0], hit[1]
        hit_ns = self.city_state_nospace.get((cn.replace(" ", ""), st))
        if hit_ns is not None:
            return hit_ns[0], hit_ns[1]
        return None

    def geocode_us_location(self, raw_query: str) -> GeoPoint:
        self.ensure_loaded()
        query = (raw_query or "").strip()
        if not query:
            raise GeocodingError("Location cannot be empty.")

        # 1. Explicit "lat, lon" coordinates
        m_coord = _COORD_RE.match(query)
        if m_coord:
            lat = float(m_coord.group(1))
            lon = float(m_coord.group(2))
            if not is_in_usa_bounds(lat, lon):
                raise GeocodingError(
                    f"Coordinates ({lat}, {lon}) are outside the United States."
                )
            return GeoPoint(
                query=query,
                display_name=f"{lat:.5f}, {lon:.5f}",
                latitude=lat,
                longitude=lon,
                external_calls=0,
            )

        # 2. 5-digit US ZIP code
        m_zip = _ZIP_RE.match(query)
        if m_zip:
            zcode = m_zip.group(1)
            if zcode in self.zips:
                city, st, lat, lon = self.zips[zcode]
                return GeoPoint(
                    query=query,
                    display_name=f"{city}, {st} {zcode}",
                    latitude=lat,
                    longitude=lon,
                    state=st,
                    external_calls=0,
                )
            raise GeocodingError(f"US ZIP code '{zcode}' was not found.")

        # Strip optional trailing ", USA" / ", US" / ", United States"
        cleaned = _TRAILING_USA_RE.sub("", query).strip().rstrip(",").strip()

        # Check explicit non-US hints in comma-separated parts
        parts = [p.strip() for p in cleaned.split(",") if p.strip()]
        if len(parts) >= 2:
            last_low = parts[-1].lower().replace(".", "").strip()
            if last_low in NON_US_COUNTRY_HINTS:
                raise GeocodingError(
                    f"Location '{query}' is outside the United States. Both start and finish must be within the USA."
                )

        # 3. "City, ST" or "City, State Name" (with optional trailing ZIP)
        if len(parts) >= 2:
            last_part = parts[-1].strip()
            zip_in_last = re.search(r"\b(\d{5})(?:-\d{4})?\b", last_part)
            state_token = re.sub(r"\b\d{5}(?:-\d{4})?\b", "", last_part).strip()
            state_code = _parse_state(state_token)

            if state_code:
                if len(parts) == 2:
                    city_part = parts[0]
                    hit = self.lookup_city_state(city_part, state_code)
                    if hit is not None:
                        return GeoPoint(
                            query=query,
                            display_name=f"{city_part}, {state_code}",
                            latitude=hit[0],
                            longitude=hit[1],
                            state=state_code,
                            external_calls=0,
                        )
                if zip_in_last and zip_in_last.group(1) in self.zips:
                    city, st, lat, lon = self.zips[zip_in_last.group(1)]
                    return GeoPoint(
                        query=query,
                        display_name=query,
                        latitude=lat,
                        longitude=lon,
                        state=st,
                        external_calls=0,
                    )
                if len(parts) >= 3:
                    city_part = parts[-2]
                    hit = self.lookup_city_state(city_part, state_code)
                    if hit is not None:
                        return GeoPoint(
                            query=query,
                            display_name=query,
                            latitude=hit[0],
                            longitude=hit[1],
                            state=state_code,
                            external_calls=0,
                        )
            else:
                if len(state_token) == 2 and state_token.isalpha():
                    raise GeocodingError(
                        f"'{state_token.upper()}' is not a valid US state in '{query}'. Both locations must be within the USA."
                    )

        # 4. Single city name without state (e.g., "Chicago", "Seattle")
        if len(parts) == 1:
            cn = normalize_city(cleaned)
            if cn in self.city_only:
                st, lat, lon, pop = self.city_only[cn]
                if pop >= 10000:
                    return GeoPoint(
                        query=query,
                        display_name=f"{cleaned}, {st}",
                        latitude=lat,
                        longitude=lon,
                        state=st,
                        external_calls=0,
                    )

        # 5. Fallback to Nominatim ONLY for street addresses / landmarks not matched locally
        return _nominatim_geocode_us(query)


def _parse_state(token: str) -> Optional[str]:
    t = token.strip()
    if not t:
        return None
    up = t.upper()
    if up in US_STATES:
        return up
    low = re.sub(r"[^a-z\s]", "", t.lower()).strip()
    return STATE_NAME_TO_CODE.get(low)


def _nominatim_geocode_us(query: str) -> GeoPoint:
    cache_key = "nominatim:" + re.sub(r"\s+", " ", query.strip().lower())
    cached = cache.get(cache_key)
    if cached is not None:
        return GeoPoint(
            query=query,
            display_name=cached[0],
            latitude=cached[1],
            longitude=cached[2],
            external_calls=0,
        )
    try:
        resp = requests.get(
            "https://nominatim.openstreetmap.org/search",
            params={"q": query, "countrycodes": "us", "format": "json", "limit": 1},
            headers={"User-Agent": "WeatherTruckRouting/1.0 (github.com/Arslan7866/weather-truck-routing)"},
            timeout=8.0,
        )
        resp.raise_for_status()
        data = resp.json()
    except requests.RequestException as exc:
        raise GeocodingError(f"Could not geocode '{query}': {exc}") from exc

    if not data:
        raise GeocodingError(
            f"Location '{query}' could not be found within the United States."
        )

    item = data[0]
    lat = float(item["lat"])
    lon = float(item["lon"])
    if not is_in_usa_bounds(lat, lon):
        raise GeocodingError(f"Location '{query}' resolved outside the United States.")

    display_name = item.get("display_name", query)
    cache.set(cache_key, (display_name, lat, lon), timeout=7 * 24 * 3600)

    return GeoPoint(
        query=query,
        display_name=display_name,
        latitude=lat,
        longitude=lon,
        external_calls=1,
    )


_gazetteer = USGazetteer()


def get_gazetteer() -> USGazetteer:
    return _gazetteer
