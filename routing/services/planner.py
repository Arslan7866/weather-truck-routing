"""Trip planning: checkpoints, ETA weather sampling, risk summary, recommendation
and the 0-48 hour corridor heatmap."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Dict, List, Sequence, Tuple

from .geometry import checkpoint_miles, haversine_miles, point_at_mile, simplify
from .risk import NO_TRAVEL, RISK_KEYS, RISK_LABELS, SEVERE, classify_checkpoint, heatmap_risk_score
from .routes import RoadRoute, build_three_routes
from .weather import fetch_forecasts, forecast_days_needed

ROUTE_NAMES = ["Route A", "Route B", "Route C"]
ROUTE_COLORS = ["#2563eb", "#9333ea", "#ea580c"]
HEATMAP_HOURS = 48


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def build_checkpoints(route: RoadRoute, interval: float, departure: datetime) -> List[Dict]:
    total = route.distance_miles
    geom_total = route.cum[-1] or 1.0
    duration = route.truck_duration_seconds
    checkpoints = []
    for mile in checkpoint_miles(total, interval):
        # Scale the road-mile marker onto the polyline length so rounding
        # differences between OSRM distance and haversine length do not drift.
        frac = 0.0 if total <= 0 else min(1.0, mile / total)
        lat, lng = point_at_mile(route.points, route.cum, frac * geom_total)
        eta = departure + timedelta(seconds=duration * frac)
        checkpoints.append(
            {
                "mile": round(mile, 1),
                "lat": round(lat, 5),
                "lng": round(lng, 5),
                "eta_dt": eta,
            }
        )
    return checkpoints


def segment_lengths(marks: Sequence[float], total: float) -> List[float]:
    """Miles represented by each checkpoint: half the distance to each neighbour."""
    n = len(marks)
    if n == 1:
        return [total]
    lengths = []
    for i in range(n):
        left = marks[0] if i == 0 else (marks[i - 1] + marks[i]) / 2
        right = marks[-1] if i == n - 1 else (marks[i] + marks[i + 1]) / 2
        lengths.append(max(0.0, right - left))
    return lengths


def summarize_route(checkpoints: List[Dict], total_miles: float) -> Dict:
    marks = [c["mile"] for c in checkpoints]
    lengths = segment_lengths(marks, total_miles)
    miles = {f"{k}_miles": 0.0 for k in RISK_KEYS.values()}
    weighted = 0.0
    for cp, seg in zip(checkpoints, lengths):
        cp["segment_miles"] = round(seg, 1)
        miles[f"{RISK_KEYS[cp['risk_score']]}_miles"] += seg
        weighted += seg * cp["risk_score"]
    denom = sum(lengths) or 1.0
    max_score = max(cp["risk_score"] for cp in checkpoints)
    counts = {f"{k}_checkpoints": 0 for k in RISK_KEYS.values()}
    for cp in checkpoints:
        counts[f"{RISK_KEYS[cp['risk_score']]}_checkpoints"] += 1
    return {
        **{k: round(v, 1) for k, v in miles.items()},
        **counts,
        "severe_or_no_travel_miles": round(miles["severe_miles"] + miles["no_travel_miles"], 1),
        "average_risk_score": round(weighted / denom, 3),
        "max_risk": RISK_LABELS[max_score],
        "max_risk_score": max_score,
        "load_escalated_checkpoints": sum(1 for cp in checkpoints if cp["load_escalated"]),
    }


def ranking_key(route: Dict):
    """Recommendation order.

    1. Fewest Severe / No Travel miles. No Travel is worse than Severe, so No
       Travel miles are compared first, then Severe miles.
    2. Fewest High miles.
    3. Lowest average risk.
    4. Shortest travel time.
    """
    s = route["summary"]
    return (
        s["no_travel_miles"],
        s["severe_miles"],
        s["high_miles"],
        s["average_risk_score"],
        route["duration_hours"],
    )


def _miles(v: float) -> str:
    return f"{v:,.0f} mi"


def _hours(h: float) -> str:
    whole = int(h)
    mins = int(round((h - whole) * 60))
    if mins == 60:
        whole, mins = whole + 1, 0
    return f"{whole}h {mins:02d}m"


def explain_win(best: Dict, other: Dict) -> str:
    b, o = best["summary"], other["summary"]
    name = other["name"]
    if b["no_travel_miles"] < o["no_travel_miles"]:
        return f"{_miles(b['no_travel_miles'])} vs {_miles(o['no_travel_miles'])} of No Travel conditions compared with {name}"
    if b["severe_miles"] < o["severe_miles"]:
        return f"{_miles(b['severe_miles'])} vs {_miles(o['severe_miles'])} of Severe conditions compared with {name}"
    if b["high_miles"] < o["high_miles"]:
        return f"fewer High-risk miles than {name} ({_miles(b['high_miles'])} vs {_miles(o['high_miles'])})"
    if b["average_risk_score"] < o["average_risk_score"]:
        return f"a lower average risk than {name} ({b['average_risk_score']:.2f} vs {o['average_risk_score']:.2f})"
    if best["duration_hours"] < other["duration_hours"]:
        return f"a shorter travel time than {name} ({_hours(best['duration_hours'])} vs {_hours(other['duration_hours'])})"
    return f"it ties with {name} on every rule and is listed first"


def rank_routes(routes: List[Dict]) -> List[Dict]:
    ordered = sorted(routes, key=ranking_key)
    for i, r in enumerate(ordered):
        r["rank"] = i + 1
        r["recommended"] = i == 0
    best = ordered[0]
    others = ordered[1:]
    if others:
        parts = [explain_win(best, o) for o in others]
        reason = f"{best['name']} is recommended because it has " + " and ".join(parts) + "."
    else:
        reason = f"{best['name']} is the only route available."
    if best["summary"]["no_travel_miles"] > 0:
        reason += (
            f" Warning: even this route has {_miles(best['summary']['no_travel_miles'])}"
            " under No Travel conditions; consider delaying departure."
        )
    best["recommendation_reason"] = reason
    for o in others:
        o["recommendation_reason"] = ""
    return ordered


def _corridor_points(routes: List[RoadRoute], target: int = 48) -> List[Tuple[float, float]]:
    """Points spread along each route, with short lateral offsets for width."""
    per_route = max(6, target // max(1, len(routes)))
    pts: List[Tuple[float, float]] = []
    for route in routes:
        total = route.cum[-1]
        for i in range(per_route):
            frac = i / (per_route - 1)
            p = point_at_mile(route.points, route.cum, total * frac)
            pts.append(p)
    unique: List[Tuple[float, float]] = []
    for p in pts:
        if all(haversine_miles(p, q) > 8.0 for q in unique):
            unique.append(p)
    return unique


def build_heatmap(routes: List[RoadRoute], departure: datetime, load: float, now: datetime) -> Tuple[Dict, int]:
    start_hour = departure.replace(minute=0, second=0, microsecond=0)
    hours = [start_hour + timedelta(hours=h) for h in range(HEATMAP_HOURS + 1)]
    points = _corridor_points(routes)
    days = forecast_days_needed(hours[-1] + timedelta(hours=1), now)
    forecasts, calls = fetch_forecasts(points, forecast_days=days)

    out_points = []
    for (lat, lng), fc in zip(points, forecasts):
        wind, rain, snow, risk = [], [], [], []
        for h in hours:
            # Use the middle of the hour so the slice represents that hour.
            w = fc.at(h + timedelta(minutes=30))
            wind.append(round(w["wind_mph"], 1))
            rain.append(round(w["rain_in_hr"], 3))
            snow.append(round(w["snow_in_hr"], 3))
            risk.append(heatmap_risk_score(w["wind_mph"], w["rain_in_hr"], w["snow_in_hr"], load))
        out_points.append(
            {
                "lat": round(lat, 4),
                "lng": round(lng, 4),
                "wind": wind,
                "rain": rain,
                "snow": snow,
                "risk": risk,
            }
        )
    return {"hours": [_iso(h) for h in hours], "points": out_points}, calls


def plan_trip(
    origin: Dict,
    destination: Dict,
    departure: datetime,
    load_weight_lbs: float,
    interval_miles: float,
    now: datetime | None = None,
) -> Dict:
    now = now or datetime.now(timezone.utc)
    start = (origin["lat"], origin["lng"])
    end = (destination["lat"], destination["lng"])

    road_routes, route_meta = build_three_routes(start, end)

    routes: List[Dict] = []
    all_checkpoints: List[Dict] = []
    for idx, road in enumerate(road_routes):
        cps = build_checkpoints(road, interval_miles, departure)
        all_checkpoints.extend(cps)
        routes.append(
            {
                "id": idx + 1,
                "name": ROUTE_NAMES[idx],
                "color": ROUTE_COLORS[idx],
                "source": road.source,
                "total_miles": round(road.distance_miles, 1),
                "duration_hours": round(road.truck_duration_seconds / 3600.0, 2),
                "osrm_duration_hours": round(road.osrm_duration_seconds / 3600.0, 2),
                "arrival_time": _iso(departure + timedelta(seconds=road.truck_duration_seconds)),
                "geometry": [[round(lat, 5), round(lng, 5)] for lat, lng in simplify(road.points, 0.03)],
                "checkpoints": cps,
            }
        )

    latest_eta = max(cp["eta_dt"] for cp in all_checkpoints)
    days = forecast_days_needed(latest_eta + timedelta(hours=1), now)
    forecasts, wx_calls = fetch_forecasts([(c["lat"], c["lng"]) for c in all_checkpoints], forecast_days=days)

    beyond_forecast = False
    for cp, fc in zip(all_checkpoints, forecasts):
        eta = cp.pop("eta_dt")
        w = fc.at(eta)
        if eta > fc.times[-1]:
            beyond_forecast = True
        cp["eta"] = _iso(eta)
        cp["forecast_time"] = _iso(w["forecast_time"])
        cp["wind_mph"] = round(w["wind_mph"], 1)
        cp["wind_gust_mph"] = round(w["wind_gust_mph"], 1)
        cp["rain_in_hr"] = round(w["rain_in_hr"], 3)
        cp["snow_in_hr"] = round(w["snow_in_hr"], 3)
        cp["temperature_f"] = None if w["temperature_c"] is None else round(w["temperature_c"] * 9 / 5 + 32, 1)
        cp["weather_code"] = w["weather_code"]
        cp.update(
            classify_checkpoint(
                w["wind_mph"], w["rain_in_hr"], w["snow_in_hr"], load_weight_lbs, w["wind_gust_mph"]
            )
        )

    for r in routes:
        r["summary"] = summarize_route(r["checkpoints"], r["total_miles"])

    ranked = rank_routes(routes)
    heatmap, hm_calls = build_heatmap(road_routes, departure, load_weight_lbs, now)

    warnings = []
    if len(routes) < 3:
        warnings.append("The road network only offered fewer than 3 distinct routes for this trip.")
    if beyond_forecast:
        warnings.append(
            "Some checkpoints arrive after the end of the available forecast; the last forecast hour was used."
        )

    return {
        "origin": origin,
        "destination": destination,
        "departure_time": _iso(departure),
        "load_weight_lbs": load_weight_lbs,
        "interval_miles": interval_miles,
        "routes": ranked,
        "recommended_route_id": ranked[0]["id"],
        "heatmap": heatmap,
        "warnings": warnings,
        "meta": {
            **route_meta,
            "weather_calls": wx_calls,
            "heatmap_weather_calls": hm_calls,
            "truck_max_avg_mph": 55,
        },
    }
