"""Polyline helpers: distances, interpolation and checkpoint placement."""
from __future__ import annotations

import math
from typing import List, Sequence, Tuple

EARTH_RADIUS_MILES = 3958.7613

LatLng = Tuple[float, float]  # (lat, lng)


def haversine_miles(a: LatLng, b: LatLng) -> float:
    lat1, lon1 = math.radians(a[0]), math.radians(a[1])
    lat2, lon2 = math.radians(b[0]), math.radians(b[1])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * math.asin(min(1.0, math.sqrt(h)))


def cumulative_miles(points: Sequence[LatLng]) -> List[float]:
    cum = [0.0]
    for i in range(1, len(points)):
        cum.append(cum[-1] + haversine_miles(points[i - 1], points[i]))
    return cum


def point_at_mile(points: Sequence[LatLng], cum: Sequence[float], mile: float) -> LatLng:
    """Linear interpolation along the polyline at a given distance from the start."""
    if mile <= 0:
        return points[0]
    if mile >= cum[-1]:
        return points[-1]
    lo, hi = 0, len(cum) - 1
    while lo < hi - 1:
        mid = (lo + hi) // 2
        if cum[mid] <= mile:
            lo = mid
        else:
            hi = mid
    seg = cum[hi] - cum[lo]
    t = 0.0 if seg <= 0 else (mile - cum[lo]) / seg
    lat = points[lo][0] + (points[hi][0] - points[lo][0]) * t
    lng = points[lo][1] + (points[hi][1] - points[lo][1]) * t
    return (lat, lng)


def checkpoint_miles(total_miles: float, interval_miles: float) -> List[float]:
    """Mile markers at 0, interval, 2*interval, ... plus the destination.

    A trailing checkpoint closer than 20% of the interval to the destination is
    dropped so the destination marker does not sit on top of another marker.
    """
    if total_miles <= 0:
        return [0.0]
    marks = []
    m = 0.0
    while m < total_miles - 1e-9:
        marks.append(round(m, 4))
        m += interval_miles
    if marks and total_miles - marks[-1] < 0.2 * interval_miles and len(marks) > 1:
        marks.pop()
    marks.append(round(total_miles, 4))
    return marks


def destination_point(origin: LatLng, bearing_deg: float, distance_miles: float) -> LatLng:
    lat1 = math.radians(origin[0])
    lon1 = math.radians(origin[1])
    brg = math.radians(bearing_deg)
    d = distance_miles / EARTH_RADIUS_MILES
    lat2 = math.asin(math.sin(lat1) * math.cos(d) + math.cos(lat1) * math.sin(d) * math.cos(brg))
    lon2 = lon1 + math.atan2(
        math.sin(brg) * math.sin(d) * math.cos(lat1),
        math.cos(d) - math.sin(lat1) * math.sin(lat2),
    )
    return (math.degrees(lat2), (math.degrees(lon2) + 540) % 360 - 180)


def initial_bearing(a: LatLng, b: LatLng) -> float:
    lat1, lat2 = math.radians(a[0]), math.radians(b[0])
    dlon = math.radians(b[1] - a[1])
    x = math.sin(dlon) * math.cos(lat2)
    y = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def simplify(points: Sequence[LatLng], tolerance_miles: float = 0.05) -> List[LatLng]:
    """Douglas-Peucker simplification (iterative) to keep payloads small."""
    if len(points) < 3:
        return list(points)
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    cos_lat = math.cos(math.radians(points[len(points) // 2][0]))

    def dist(p, a, b):
        # planar approximation in miles
        px, py = p[1] * cos_lat * 69.17, p[0] * 69.17
        ax, ay = a[1] * cos_lat * 69.17, a[0] * 69.17
        bx, by = b[1] * cos_lat * 69.17, b[0] * 69.17
        dx, dy = bx - ax, by - ay
        if dx == 0 and dy == 0:
            return math.hypot(px - ax, py - ay)
        t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
        return math.hypot(px - (ax + t * dx), py - (ay + t * dy))

    while stack:
        start, end = stack.pop()
        max_d, index = 0.0, -1
        for i in range(start + 1, end):
            d = dist(points[i], points[start], points[end])
            if d > max_d:
                max_d, index = d, i
        if index != -1 and max_d > tolerance_miles:
            keep[index] = True
            stack.append((start, index))
            stack.append((index, end))
    return [p for p, k in zip(points, keep) if k]
