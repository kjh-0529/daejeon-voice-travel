"""Router checks on a tiny made-up network. Run:  python -m unittest app/test_router.py

    A ---bus 1--- B ---bus 1--- C            (east-west, 2 km apart)
                  |
                bus 2                         (B to D, 2 km north)
                  |
                  D
"""
import os
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "sync"))
import router  # noqa: E402
from transit_sync import SCHEMA  # noqa: E402

LAT, LON = 36.35, 127.38
DLON = 2000 / (111320 * 0.8053)   # 2 km east at this latitude
DLAT = 2000 / 110574              # 2 km north
STOPS = {"A": (LAT, LON), "B": (LAT, LON + DLON), "C": (LAT, LON + 2 * DLON),
         "D": (LAT + DLAT, LON + DLON)}


def network():
    conn = sqlite3.connect(":memory:")
    conn.executescript(SCHEMA)
    # route_cd, no, tp, interval weekday/sat/sun, first, last, run_tm, half, stops
    conn.execute("INSERT INTO bus_routes VALUES ('r1','1',NULL,10,10,10,'0600','2300',12,4.0,3)")
    conn.execute("INSERT INTO bus_routes VALUES ('r2','2',NULL,20,20,20,'0600','2300',6,2.0,2)")
    rows = [("r1", 1, "A", 0), ("r1", 2, "B", 2000), ("r1", 3, "C", 4000),
            ("r2", 1, "B", 0), ("r2", 2, "D", 2000)]
    for cd, seq, sid, dist in rows:
        lat, lon = STOPS[sid]
        conn.execute("INSERT INTO bus_route_stops VALUES (?,?,?,?,?,?,?,?)",
                     (cd, seq, sid, None, sid, lat, lon, dist))
    return conn


class TestRouter(unittest.TestCase):
    def setUp(self):
        self.r = router.Router(network())

    def test_speed_from_run_tm(self):
        self.assertAlmostEqual(self.r.speeds["1"], 20.0)  # 4 km in 12 min

    def test_one_bus(self):
        total, legs = self.r.route(STOPS["A"], STOPS["C"])
        kinds = [l[0] for l in legs]
        self.assertEqual(kinds, ["walk", "wait", "ride", "walk"])
        # wait 5 + penalty 3 + ride 12 = 20 (start and end are on the stops)
        self.assertAlmostEqual(total, 20.0, places=3)

    def test_transfer(self):
        total, legs = self.r.route(STOPS["A"], STOPS["D"])
        rides = [self.r.route_info[l[1]][0] for l in legs if l[0] == "ride"]
        self.assertEqual(rides, ["1", "2"])
        # wait 5+3, ride 6, wait 10+3, ride 6 = 33
        self.assertAlmostEqual(total, 33.0, places=3)
        self.assertIn("Estimated 27 min", self.r.describe(total, legs))  # penalties not shown

    def test_short_trip_walks(self):
        near_a = (LAT + 0.002, LON)  # ~220 m away
        total, legs = self.r.route(STOPS["A"], near_a)
        self.assertEqual([l[0] for l in legs], ["walk"])
        self.assertLess(total, 5)

    def test_speed_uses_half_distance(self):
        conn = network()
        conn.execute("UPDATE bus_routes SET run_dist_half = NULL")  # fall back to length / 2
        self.assertAlmostEqual(router.Router(conn).speeds["1"], 10.0)  # 2 km in 12 min

    def test_taxi_fare_meter(self):
        self.assertEqual(router.taxi_fare(1000, 0), 4800)            # within the base distance
        self.assertEqual(router.taxi_fare(1650 + 125, 0), 4900)      # one distance step
        self.assertEqual(router.taxi_fare(1650 + 126, 29), 5100)     # two distance + one time step

    def test_taxi_estimate(self):
        t = router.taxi_estimate(STOPS["A"], STOPS["C"])   # 4 km straight
        self.assertAlmostEqual(t["km"], 5.4, delta=0.05)
        self.assertAlmostEqual(t["minutes"], 13.0, delta=0.2)
        # 5.4 km road: 4,590 m by distance -> 4,800 + 24 x 100; 117 s slow -> 4 x 100; = 7,600
        self.assertEqual((t["fare_low"], t["fare_high"]), (6800, 8700))  # 7,600 x 0.9 / x 1.15

    def test_weighted_choice_reports_real_minutes(self):
        # B to a point 1.6 km north (toward D): walking ~28 min; bus 2 to D and walking
        # back ~400 m is ~23 min. The answer must show real minutes, not weighted cost.
        target = (STOPS["B"][0] + 1600 / 110574, STOPS["B"][1])
        total, legs = self.r.route(STOPS["B"], target)
        self.assertIn("ride", [l[0] for l in legs])
        self.assertAlmostEqual(total - router.TRANSFER_PENALTY_MIN, 10 + 6 + 400 * 1.3 / 75, delta=0.2)

    def test_subway_used_when_faster(self):
        conn = network()
        from subway_sync import SCHEMA as SUBWAY
        conn.executescript(SUBWAY)
        # Stations 101 at A and 102 at C, 4 km apart, 4 minutes by train.
        conn.execute("INSERT INTO subway_stations VALUES (101,'가',?,?,1)", STOPS["A"])
        conn.execute("INSERT INTO subway_stations VALUES (102,'나',?,?,1)", STOPS["C"])
        conn.executemany("INSERT INTO subway_links VALUES (?,?,240,4.0)", [(101, 102), (102, 101)])
        r = router.Router(conn)
        total, legs = r.route(STOPS["A"], STOPS["C"])
        self.assertEqual([r.route_info[l[1]][0] for l in legs if l[0] == "ride"], ["Line 1"])
        self.assertIn("subway Line 1", r.describe(total, legs))
        self.assertAlmostEqual(total, 5 + 3 + 4, places=3)  # wait + penalty + 4 min
        # B → D is one bus ride; A → D with need_subway must ride the train and then change
        _, legs = r.route(STOPS["B"], STOPS["D"])
        self.assertNotIn("Line 1", [r.route_info[l[1]][0] for l in legs if l[0] == "ride"])
        _, legs = r.route(STOPS["A"], STOPS["D"], need_subway=True)
        rides = [r.route_info[l[1]][0] for l in legs if l[0] == "ride"]
        self.assertIn("Line 1", rides)
        self.assertGreater(len(rides), 1)
        self.assertEqual(self.r.route(STOPS["A"], STOPS["D"], need_subway=True), (None, None))

    def test_subway_station_without_position_does_not_cut_line(self):
        conn = network()
        from subway_sync import SCHEMA as SUBWAY
        conn.executescript(SUBWAY)
        # 102 has no position: the train still runs 101 → 103 in 2 + 2 min.
        conn.execute("INSERT INTO subway_stations VALUES (101,'가',?,?,1)", STOPS["A"])
        conn.execute("INSERT INTO subway_stations VALUES (102,'나',NULL,NULL,0)")
        conn.execute("INSERT INTO subway_stations VALUES (103,'다',?,?,1)", STOPS["C"])
        conn.executemany("INSERT INTO subway_links VALUES (?,?,120,2.0)",
                         [(101, 102), (102, 101), (102, 103), (103, 102)])
        r = router.Router(conn)
        total, legs = r.route(STOPS["A"], STOPS["C"])
        self.assertEqual([r.route_info[l[1]][0] for l in legs if l[0] == "ride"], ["Line 1"])
        self.assertAlmostEqual(total, 5 + 3 + 4, places=3)

    def test_short_taxi_costs_at_least_the_base_fare(self):
        self.assertEqual(router.taxi_estimate(STOPS["A"], (LAT, LON + DLON / 10))["fare_low"], 4800)

    def test_far_end_widens_access(self):
        # 1 km north of D: no stop within 700 m, so the search widens to 1,500 m.
        far = (STOPS["D"][0] + 1000 / 110574, STOPS["D"][1])
        total, legs = self.r.route(STOPS["A"], far)
        self.assertIn("ride", [l[0] for l in legs])
        self.assertEqual(legs[-1][0], "walk")
        self.assertGreater(legs[-1][4], 15)  # about 1 km x 1.3 at 4.5 km/h

    def test_unreachable_says_so(self):
        total, legs = self.r.route(STOPS["A"], (36.10, 127.38))  # 28 km south, no stops
        self.assertIn("No bus route found", self.r.describe(total, legs))


if __name__ == "__main__":
    unittest.main()
