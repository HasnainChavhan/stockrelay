import csv
import io
import itertools
import random
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from relay.api import app
from relay.demand import evaluate
from relay.feed import join
from relay.planning import archive, forecast, plan
from relay.solver import check, solve


class FlowTests(unittest.TestCase):
    def test_reroute(self):
        # Greedy takes A-X, stranding B. The residual graph must undo it.
        routes = [(1, "A", "X"), (2, "B", "X"), (3, "A", "Y")]
        result = solve({"A": 1, "B": 1}, {"X": 1, "Y": 1}, routes, 2)
        self.assertEqual(result, [("B", "X", 1, 2), ("A", "Y", 1, 3)])

    def test_exhaustive_small_networks(self):
        rng = random.Random(41)
        for _ in range(300):
            origins = {a: rng.randrange(1, 4) for a in "AB"}
            targets = {a: rng.randrange(1, 4) for a in "XY"}
            lanes = [(rng.randrange(0, 8), a, b) for a in origins for b in targets if rng.random() < .8]
            budget = rng.randrange(1, 6)
            actual = solve(origins, targets, lanes, budget)
            best = (0, 0)
            for counts in itertools.product(range(4), repeat=len(lanes)):
                pairs = list(zip(counts, lanes))
                if sum(counts) > budget:
                    continue
                if any(sum(n for n, (_, a, _) in pairs if a == s) > cap for s, cap in origins.items()):
                    continue
                if any(sum(n for n, (_, _, b) in pairs if b == s) > cap for s, cap in targets.items()):
                    continue
                best = min(best, (-sum(counts), sum(n*d for n, (d, _, _) in pairs)))
            self.assertEqual((-sum(n for _, _, n, _ in actual), sum(n*d for _, _, n, d in actual)), best)

    def test_invalid_capacity_or_distance(self):
        for n, d in [(0, 0), (2, 0), (1, 1)]:
            with self.assertRaises(ValueError):
                check({"A": 1}, {"B": 1}, [("A", "B", n, d)], 4, 500,
                      {"A": ["A", 59.9, 10.7], "B": ["B", 59.9, 10.7]})

    def test_replay_contract(self):
        p = plan("replay", 24, "am", 6, 750, 100)
        self.assertEqual((p["units"], p["work"], p["need"]), (54, 30686, 232))
        self.assertEqual(p["baseline"]["units"], 49)
        self.assertEqual(p["suggestion"]["units"], 100)
        self.assertEqual(p["params"]["radius"], 750)

    def test_holdout_is_causal(self):
        forecasts, report = forecast("am")
        counts = archive()["counts"].copy()
        counts["24-am"] = {}
        changed, second = evaluate(counts, "am")
        self.assertEqual(report["validation"], second["validation"])
        self.assertEqual(forecasts[24], changed[24])
        self.assertNotEqual(report["test"], second["test"])

    def test_entire_holdout(self):
        for shift in ("am", "pm"):
            for day in range(23, 31):
                for mode in ("forecast", "replay"):
                    p = plan(mode, day, shift, 6, 750, 100)
                    self.assertLessEqual(p["units"], min(100, p["need"], p["available"]))
                    self.assertGreaterEqual(p["units"], p["baseline"]["units"])

    def test_archive(self):
        data = archive()
        self.assertEqual(data["quality"]["accepted"], 138416)
        self.assertEqual(len(data["sites"]), 267)
        self.assertEqual(sum(sum(pair) for row in data["counts"].values() for pair in row.values()),
                         data["quality"]["events"])


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.api = TestClient(app)

    def test_export_contract(self):
        p = self.api.get("/api/plan").json()
        options = {"reviewed": "yes", "plan_id": p["id"]}
        resp = self.api.get("/api/manifest.csv", params=options)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.content, self.api.get("/api/manifest.csv", params=options).content)
        records = list(csv.DictReader(io.StringIO(resp.text)))
        self.assertEqual(sum(int(r["bikes"]) for r in records), p["units"])
        self.assertEqual(self.api.get("/api/manifest.csv", params={**options, "budget": 20}).status_code, 409)
        self.assertEqual(self.api.get("/api/manifest.csv", params={"plan_id": p["id"]}).status_code, 422)

    def test_bounds(self):
        for query in ["mode=other", "radius=90", "budget=-2", "day=16", "buffer=0", "file=abc"]:
            self.assertEqual(self.api.get("/api/plan?" + query).status_code, 422)
        self.assertEqual(self.api.get("/api/plan?" + "a"*600).status_code, 414)
        self.assertEqual(self.api.post("/api/plan").status_code, 405)

    def test_health_and_headers(self):
        for path in ["/", "/health", "/api/evaluation", "/static/app.js", "/static/style.css"]:
            response = self.api.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])

    @patch("relay.planning.live", side_effect=TimeoutError)
    def test_no_silent_fallback(self, _):
        self.assertEqual(self.api.get("/api/plan?mode=live").status_code, 503)
        self.assertEqual(self.api.get("/api/plan").status_code, 200)

    def test_station_exclusions(self):
        info = {"data": {"stations": [
            {"station_id": str(i), "name": "Test", "lat": 59.91, "lon": 10.73} for i in range(5)]}}
        status = {"last_updated": 2000, "data": {"stations": [
            {"station_id": str(i), "is_renting": int(i != 2), "is_installed": 1, "is_returning": 1,
             "last_reported": 2000 if i != 3 else 500, "num_bikes_available": 22 if i == 0 else 0,
             "num_docks_available": 0 if i in (0, 4) else 24} for i in range(5)]}}
        snapshot = join(info, status, 2010)
        self.assertEqual(snapshot[3], 3)
        with patch("relay.planning.live", return_value=snapshot):
            p = self.api.get("/api/plan?mode=live").json()
            self.assertEqual(p["units"], 5)
        with self.assertRaises(ValueError):
            join(info, status, 2700)
        status["data"]["stations"].append(status["data"]["stations"][0])
        with self.assertRaises(ValueError):
            join(info, status, 2010)


class AdvisorTests(unittest.TestCase):
    def test_verified_goal(self):
        client = TestClient(app)
        advice = client.get("/api/advice").json()
        self.assertEqual(advice["radius"], 1250)
        self.assertEqual(advice["probes"][-1]["units"], 87)
        self.assertEqual(advice["plan_id"], client.get("/api/plan").json()["id"])
        self.assertEqual(client.get("/api/plan?radius=1250").json()["units"], 100)

    def test_search_matches_enumeration(self):
        from relay.advisor import propose
        from relay.planning import observe
        from relay.solver import profile
        for day in range(23, 31):
            for shift in ("am", "pm"):
                sites, _, flow, _, _ = observe("replay", day, shift)
                result = propose(sites, *profile(flow, 6), 80)
                radius = next((r for r in range(250, 4001, 250)
                               if plan("replay", day, shift, 6, r, 80)["units"] == 80), None)
                self.assertEqual(result.get("radius"), radius)
                self.assertLessEqual(len(result["probes"]), 6)

    def test_rebuild_training_examples(self):
        from relay.advisor import train, corpus
        self.assertEqual(train()["cases"], corpus())

    def test_no_supply_and_no_lane(self):
        from relay.advisor import propose
        self.assertEqual(propose({}, {}, {"a": 12}, 10)["status"], "insufficient")
        sites = {"a": ["A", 59.9, 10.8], "b": ["B", 60, 10.8]}
        self.assertEqual(propose(sites, {"a": 12}, {"b": 12}, 10)["status"], "unreachable")
