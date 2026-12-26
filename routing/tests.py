import os
from datetime import datetime, timedelta, timezone
from unittest import skipUnless
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase

from routing.services.geometry import checkpoint_miles, cumulative_miles, haversine_miles
from routing.services.planner import (
    build_checkpoints,
    rank_routes,
    ranking_key,
    segment_lengths,
    summarize_route,
)
from routing.services.risk import (
    HIGH,
    LOW,
    MODERATE,
    NO_TRAVEL,
    SEVERE,
    classify_checkpoint,
    rain_risk,
    snow_risk,
    wind_risk,
)
from routing.services.routes import RoadRoute


class WindThresholdTests(SimpleTestCase):
    def test_boundaries(self):
        cases = [
            (0, LOW), (24.9, LOW), (24.99, LOW),
            (25, MODERATE), (30, MODERATE), (34, MODERATE), (34.99, MODERATE),
            (35, HIGH), (40, HIGH), (44, HIGH), (44.99, HIGH),
            (45, SEVERE), (50, SEVERE), (54, SEVERE), (54.99, SEVERE),
            (55, NO_TRAVEL), (60, NO_TRAVEL), (90, NO_TRAVEL),
        ]
        for wind, expected in cases:
            with self.subTest(wind=wind):
                self.assertEqual(wind_risk(wind), expected)


class RainThresholdTests(SimpleTestCase):
    def test_boundaries(self):
        cases = [
            (0, LOW), (0.099, LOW),
            (0.10, MODERATE), (0.2, MODERATE), (0.25, MODERATE),
            (0.2501, HIGH), (0.4, HIGH), (0.50, HIGH),
            (0.5001, SEVERE), (0.75, SEVERE), (1.00, SEVERE),
            (1.0001, NO_TRAVEL), (1.5, NO_TRAVEL),
        ]
        for rain, expected in cases:
            with self.subTest(rain=rain):
                self.assertEqual(rain_risk(rain), expected)


class SnowThresholdTests(SimpleTestCase):
    def test_boundaries(self):
        cases = [
            (0, LOW), (0.49, LOW),
            (0.5, MODERATE), (0.8, MODERATE), (1.0, MODERATE),
            (1.01, HIGH), (1.5, HIGH), (2.0, HIGH),
            (2.01, SEVERE), (2.5, SEVERE), (3.0, SEVERE),
            (3.01, NO_TRAVEL), (4.0, NO_TRAVEL),
        ]
        for snow, expected in cases:
            with self.subTest(snow=snow):
                self.assertEqual(snow_risk(snow), expected)


class LoadRuleTests(SimpleTestCase):
    def classify(self, wind, load, rain=0.0, snow=0.0):
        return classify_checkpoint(wind, rain, snow, load)

    def test_base_risk_is_max_of_three(self):
        result = self.classify(10, 20000, rain=0.3, snow=0.2)
        self.assertEqual(result["base_risk"], "High")
        self.assertEqual(result["risk"], "High")
        self.assertFalse(result["load_escalated"])

    def test_wind_55_is_no_travel_for_any_load(self):
        for load in (0, 10000, 30000, 45000, 80000):
            with self.subTest(load=load):
                result = self.classify(55, load)
                self.assertEqual(result["risk"], "No Travel")

    def test_wind_45_to_54_over_30000_escalates_to_no_travel(self):
        for wind in (45, 50, 54.9):
            with self.subTest(wind=wind):
                result = self.classify(wind, 30001)
                self.assertEqual(result["base_risk"], "Severe")
                self.assertEqual(result["risk"], "No Travel")
                self.assertTrue(result["load_escalated"])
                self.assertTrue(any("Load rule" in r for r in result["risk_reasons"]))

    def test_wind_45_to_54_at_or_below_30000_stays_severe(self):
        for load in (20000, 30000):
            with self.subTest(load=load):
                result = self.classify(50, load)
                self.assertEqual(result["risk"], "Severe")
                self.assertFalse(result["load_escalated"])

    def test_wind_35_to_44_over_40000_escalates_to_severe(self):
        for wind in (35, 40, 44.9):
            with self.subTest(wind=wind):
                result = self.classify(wind, 40001)
                self.assertEqual(result["base_risk"], "High")
                self.assertEqual(result["risk"], "Severe")
                self.assertTrue(result["load_escalated"])

    def test_wind_35_to_44_at_or_below_40000_stays_high(self):
        for load in (35000, 40000):
            with self.subTest(load=load):
                result = self.classify(40, load)
                self.assertEqual(result["risk"], "High")
                self.assertFalse(result["load_escalated"])

    def test_wind_35_to_44_heavy_load_does_not_downgrade_no_travel(self):
        result = self.classify(40, 45000, rain=1.5)
        self.assertEqual(result["risk"], "No Travel")
        self.assertFalse(result["load_escalated"])

    def test_wind_35_to_44_heavy_load_keeps_existing_severe(self):
        result = self.classify(40, 45000, snow=2.5)
        self.assertEqual(result["risk"], "Severe")
        self.assertFalse(result["load_escalated"])

    def test_heavy_load_with_low_wind_is_not_escalated(self):
        result = self.classify(30, 60000)
        self.assertEqual(result["risk"], "Moderate")
        self.assertFalse(result["load_escalated"])

    def test_wind_below_35_with_very_heavy_load_is_not_escalated(self):
        result = self.classify(34.9, 50000)
        self.assertEqual(result["risk"], "Moderate")
        self.assertFalse(result["load_escalated"])


def make_route(name, no_travel=0, severe=0, high=0, avg=1.0, hours=10.0):
    return {
        "name": name,
        "duration_hours": hours,
        "summary": {
            "no_travel_miles": no_travel,
            "severe_miles": severe,
            "high_miles": high,
            "average_risk_score": avg,
        },
    }


class RecommendationTests(SimpleTestCase):
    def order(self, routes):
        return [r["name"] for r in rank_routes(routes)]

    def test_rule_1_fewest_severe_miles(self):
        routes = [
            make_route("A", severe=50, high=0, avg=1.0, hours=5),
            make_route("B", severe=10, high=90, avg=2.5, hours=12),
            make_route("C", severe=30),
        ]
        self.assertEqual(self.order(routes)[0], "B")

    def test_rule_1_no_travel_counts_against_route_before_severe(self):
        routes = [
            make_route("A", no_travel=5, severe=0),
            make_route("B", no_travel=0, severe=40),
            make_route("C", no_travel=0, severe=60),
        ]
        self.assertEqual(self.order(routes), ["B", "C", "A"])

    def test_rule_1_combined_severe_and_no_travel(self):
        routes = [
            make_route("A", no_travel=0, severe=30),
            make_route("B", no_travel=10, severe=10),
            make_route("C", no_travel=0, severe=20),
        ]
        ranked = rank_routes(routes)
        self.assertEqual(ranked[0]["name"], "C")

    def test_rule_2_fewest_high_miles(self):
        routes = [
            make_route("A", severe=10, high=80, avg=1.2, hours=5),
            make_route("B", severe=10, high=20, avg=2.0, hours=9),
            make_route("C", severe=10, high=40, avg=1.0, hours=4),
        ]
        self.assertEqual(self.order(routes)[0], "B")

    def test_rule_3_lowest_average_risk(self):
        routes = [
            make_route("A", high=10, avg=1.8, hours=5),
            make_route("B", high=10, avg=1.3, hours=9),
            make_route("C", high=10, avg=1.5, hours=4),
        ]
        self.assertEqual(self.order(routes)[0], "B")

    def test_rule_4_shortest_travel_time(self):
        routes = [
            make_route("A", avg=1.0, hours=11),
            make_route("B", avg=1.0, hours=9),
            make_route("C", avg=1.0, hours=10),
        ]
        self.assertEqual(self.order(routes), ["B", "C", "A"])

    def test_recommended_flag_and_reason(self):
        routes = [
            make_route("A", severe=0, hours=10),
            make_route("B", severe=25, hours=9),
            make_route("C", severe=5, hours=9.5),
        ]
        ranked = rank_routes(routes)
        self.assertTrue(ranked[0]["recommended"])
        self.assertEqual(ranked[0]["name"], "A")
        self.assertIn("Severe", ranked[0]["recommendation_reason"])
        self.assertFalse(ranked[1]["recommended"])
        self.assertEqual([r["rank"] for r in ranked], [1, 2, 3])

    def test_ranking_key_order(self):
        a = make_route("A", no_travel=0, severe=1, high=0, avg=1, hours=1)
        b = make_route("B", no_travel=1, severe=0, high=0, avg=1, hours=1)
        self.assertLess(ranking_key(a), ranking_key(b))


class CheckpointTests(SimpleTestCase):
    def test_intervals_include_origin_and_destination(self):
        for interval, expected_count in ((10, 11), (25, 5), (50, 3)):
            marks = checkpoint_miles(100.0, interval)
            with self.subTest(interval=interval):
                self.assertEqual(marks[0], 0.0)
                self.assertEqual(marks[-1], 100.0)
                self.assertEqual(len(marks), expected_count)

    def test_trailing_short_segment_is_merged(self):
        marks = checkpoint_miles(102.0, 25)
        self.assertEqual(marks, [0.0, 25.0, 50.0, 75.0, 102.0])

    def test_short_route(self):
        self.assertEqual(checkpoint_miles(6.0, 25), [0.0, 6.0])

    def test_eta_is_proportional_to_distance(self):
        pts = [(41.85, -87.65), (41.85, -80.0), (39.74, -104.99)]
        route = RoadRoute(points=pts, distance_miles=1000.0, osrm_duration_seconds=10 * 3600)
        departure = datetime(2026, 12, 27, 8, 0, tzinfo=timezone.utc)
        cps = build_checkpoints(route, 25, departure)
        self.assertEqual(cps[0]["eta_dt"], departure)
        duration = route.truck_duration_seconds
        self.assertAlmostEqual(duration, 1000 / 55 * 3600, places=3)
        last = cps[-1]
        self.assertAlmostEqual((last["eta_dt"] - departure).total_seconds(), duration, places=3)
        mid = next(c for c in cps if c["mile"] == 500.0)
        self.assertAlmostEqual((mid["eta_dt"] - departure).total_seconds(), duration / 2, places=0)
        self.assertAlmostEqual(cps[0]["lat"], 41.85, places=3)
        self.assertAlmostEqual(last["lng"], -104.99, places=3)

    def test_slow_osrm_duration_is_kept(self):
        route = RoadRoute(points=[(40, -100), (40, -99)], distance_miles=55.0, osrm_duration_seconds=2 * 3600)
        self.assertEqual(route.truck_duration_seconds, 2 * 3600)

    def test_segment_lengths_sum_to_total(self):
        marks = checkpoint_miles(263.0, 25)
        lengths = segment_lengths(marks, 263.0)
        self.assertAlmostEqual(sum(lengths), 263.0, places=6)

    def test_summary_miles(self):
        cps = [
            {"mile": 0.0, "risk_score": 1, "load_escalated": False},
            {"mile": 25.0, "risk_score": 4, "load_escalated": True},
            {"mile": 50.0, "risk_score": 5, "load_escalated": False},
            {"mile": 75.0, "risk_score": 2, "load_escalated": False},
            {"mile": 100.0, "risk_score": 1, "load_escalated": False},
        ]
        s = summarize_route(cps, 100.0)
        self.assertAlmostEqual(s["low_miles"], 25.0)
        self.assertAlmostEqual(s["severe_miles"], 25.0)
        self.assertAlmostEqual(s["no_travel_miles"], 25.0)
        self.assertAlmostEqual(s["moderate_miles"], 25.0)
        self.assertEqual(s["max_risk"], "No Travel")
        self.assertEqual(s["load_escalated_checkpoints"], 1)
        self.assertAlmostEqual(s["average_risk_score"], (1 * 12.5 + 4 * 25 + 5 * 25 + 2 * 25 + 1 * 12.5) / 100, places=3)

    def test_haversine(self):
        chicago = (41.8781, -87.6298)
        denver = (39.7392, -104.9903)
        self.assertAlmostEqual(haversine_miles(chicago, denver), 920, delta=10)
        self.assertEqual(cumulative_miles([chicago, denver])[0], 0.0)


def fake_route_payload(coords, distance_m, duration_s):
    return {
        "points": coords,
        "distance_miles": distance_m / 1609.344,
        "osrm_duration_seconds": duration_s,
    }


class ApiValidationTests(TestCase):
    def post(self, payload):
        return self.client.post("/api/plan/", data=payload, content_type="application/json")

    def test_missing_fields(self):
        resp = self.post({})
        self.assertEqual(resp.status_code, 400)
        errors = resp.json()["errors"]
        self.assertIn("origin", errors)
        self.assertIn("destination", errors)

    def test_bad_interval(self):
        resp = self.post({"origin": "Chicago, IL", "destination": "Denver, CO", "interval_miles": 15})
        self.assertEqual(resp.status_code, 400)
        self.assertIn("interval_miles", resp.json()["errors"])

    def test_bad_load(self):
        resp = self.post({"origin": "Chicago, IL", "destination": "Denver, CO", "load_weight_lbs": -5})
        self.assertEqual(resp.status_code, 400)
        self.assertIn("load_weight_lbs", resp.json()["errors"])

    def test_bad_departure(self):
        resp = self.post({"origin": "Chicago, IL", "destination": "Denver, CO", "departure_time": "tomorrow"})
        self.assertEqual(resp.status_code, 400)
        self.assertIn("departure_time", resp.json()["errors"])

    def test_unknown_location(self):
        resp = self.post({"origin": "London, UK", "destination": "Denver, CO"})
        self.assertEqual(resp.status_code, 400)
        self.assertIn("origin", resp.json()["errors"])

    def test_health(self):
        self.assertEqual(self.client.get("/api/health/").status_code, 200)

    def test_geocode_city_and_zip(self):
        resp = self.client.get("/api/geocode/", {"q": "Chicago, IL"})
        self.assertEqual(resp.status_code, 200)
        self.assertAlmostEqual(resp.json()["lat"], 41.85, places=1)
        resp = self.client.get("/api/geocode/", {"q": "80202"})
        self.assertEqual(resp.status_code, 200)
        self.assertAlmostEqual(resp.json()["lng"], -104.99, delta=0.2)


def synthetic_forecast(points, forecast_days=5):
    from routing.services.weather import HourlyForecast

    start = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) - timedelta(days=1)
    times = [start + timedelta(hours=i) for i in range(24 * 8)]
    out = []
    for idx, (lat, lng) in enumerate(points):
        n = len(times)
        # Western half of the corridor gets strong wind so risk differs by route.
        windy = lng < -95
        out.append(
            HourlyForecast(
                times=times,
                wind=[48.0 if windy else 12.0] * n,
                gust=[55.0 if windy else 18.0] * n,
                rain=[0.0] * n,
                snow=[0.0] * n,
                temp=[0.0] * n,
                code=[3] * n,
            )
        )
    return out, 1


def synthetic_routes(start, end):
    north = [start, (43.0, -93.0), (42.0, -99.0), end]
    south = [start, (39.5, -93.0), (39.0, -99.0), end]
    middle = [start, (41.0, -93.0), (40.5, -99.0), end]
    routes = [
        RoadRoute(points=north, distance_miles=1000.0, osrm_duration_seconds=60000),
        RoadRoute(points=middle, distance_miles=1020.0, osrm_duration_seconds=61000),
        RoadRoute(points=south, distance_miles=1040.0, osrm_duration_seconds=62000),
    ]
    return routes, {"osrm_alternatives": 3, "generated_via_waypoints": 0, "osrm_calls": 1}


class MockedPlanTests(TestCase):
    def setUp(self):
        cache.clear()

    @patch("routing.services.planner.fetch_forecasts", side_effect=synthetic_forecast)
    @patch("routing.services.planner.build_three_routes", side_effect=synthetic_routes)
    def test_plan_payload(self, _routes, _wx):
        resp = self.client.post(
            "/api/plan/",
            data={
                "origin": "Chicago, IL",
                "destination": "Denver, CO",
                "load_weight_lbs": 35000,
                "interval_miles": 25,
            },
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200, resp.content[:300])
        data = resp.json()
        self.assertEqual(len(data["routes"]), 3)
        self.assertEqual(sum(1 for r in data["routes"] if r["recommended"]), 1)
        self.assertEqual(len(data["heatmap"]["hours"]), 49)
        for p in data["heatmap"]["points"]:
            self.assertEqual(len(p["risk"]), 49)
            self.assertEqual(len(p["wind"]), 49)
        for route in data["routes"]:
            cps = route["checkpoints"]
            self.assertEqual(cps[0]["mile"], 0)
            self.assertAlmostEqual(cps[-1]["mile"], route["total_miles"], places=1)
            etas = [c["eta"] for c in cps]
            self.assertEqual(etas, sorted(etas))
            for c in cps:
                self.assertIn("load_escalated", c)
                self.assertIn("risk_reasons", c)
        # 35,000 lb with 48 mph wind on the northern routes triggers No Travel.
        by_name = {r["name"]: r for r in data["routes"]}
        self.assertGreater(by_name["Route A"]["summary"]["no_travel_miles"], 0)
        self.assertEqual(data["routes"][0]["name"], "Route C")
        self.assertTrue(data["routes"][0]["recommended"])

    @patch("routing.services.planner.fetch_forecasts", side_effect=synthetic_forecast)
    @patch("routing.services.planner.build_three_routes", side_effect=synthetic_routes)
    def test_light_load_does_not_escalate(self, _routes, _wx):
        resp = self.client.post(
            "/api/plan/",
            data={"origin": "Chicago, IL", "destination": "Denver, CO", "load_weight_lbs": 20000},
            content_type="application/json",
        )
        data = resp.json()
        route_a = next(r for r in data["routes"] if r["name"] == "Route A")
        self.assertEqual(route_a["summary"]["no_travel_miles"], 0)
        self.assertGreater(route_a["summary"]["severe_miles"], 0)


@skipUnless(os.environ.get("RUN_LIVE_TESTS") == "1", "live integration test; set RUN_LIVE_TESTS=1")
class LiveIntegrationTests(TestCase):
    def test_live_chicago_denver(self):
        resp = self.client.post(
            "/api/plan/",
            data={
                "origin": "Chicago, IL",
                "destination": "Denver, CO",
                "load_weight_lbs": 35000,
                "interval_miles": 25,
            },
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200, resp.content[:300])
        data = resp.json()
        self.assertEqual(len(data["routes"]), 3)
        geometries = {tuple(map(tuple, r["geometry"])) for r in data["routes"]}
        self.assertEqual(len(geometries), 3)
        self.assertEqual(len(data["heatmap"]["hours"]), 49)
