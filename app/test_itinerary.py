"""Itinerary checks on the router tests' tiny network. Run:  python -m unittest (in app/)"""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import itinerary as it  # noqa: E402
import router  # noqa: E402
import tourapi_hours  # noqa: E402
import tourapi_sync  # noqa: E402
from test_router import STOPS, network  # noqa: E402

START, END = 600, 1080  # 10:00-18:00


def place(pid, stop, hours=(540, 1080), closed=False, stay=60, featured=True, breaks=()):
    return {"id": pid, "title": pid, "at": STOPS[stop], "hours": hours, "closed": closed,
            "stay": stay, "breaks": breaks, "check": hours is None,
            "featured": featured, "raw": "매주 다름"}


def names(items):
    return [i["place"]["id"] if i["kind"] == "visit" else "lunch" for i in items
            if i["kind"] != "return"]


class TestItinerary(unittest.TestCase):
    def setUp(self):
        conn = network()  # its buses run one way; add the way back
        conn.execute("INSERT INTO bus_routes VALUES ('r3','1',NULL,10,10,10,'0600','2300',12,4.0,3)")
        conn.execute("INSERT INTO bus_routes VALUES ('r4','2',NULL,20,20,20,'0600','2300',6,2.0,2)")
        for cd, seq, sid, dist in (("r3", 1, "C", 0), ("r3", 2, "B", 2000), ("r3", 3, "A", 4000),
                                   ("r4", 1, "D", 0), ("r4", 2, "B", 2000)):
            conn.execute("INSERT INTO bus_route_stops VALUES (?,?,?,?,?,?,?,?)",
                         (cd, seq, sid, None, sid, *STOPS[sid], dist))
        self.r = router.Router(conn)

    def plan(self, places, start=START, end=END, **kw):
        items, left = it.build(self.r, places, STOPS["A"], start, end, **kw)
        self.assertEqual(it.problems(self.r, items, start, end), [])
        return items, left

    def test_nearest_first_with_lunch(self):
        items, _ = self.plan([place("far", "C"), place("mid", "B")])
        # 10:00 A→B: wait 5 + ride 6 = 10:11-11:11, then B→C 10:11 more, visit to 12:22
        self.assertEqual(names(items), ["mid", "far"])
        self.assertEqual((items[0]["begin"], items[0]["leave"]), (611, 671))
        self.assertEqual(items[1]["begin"], 682)
        items, _ = self.plan([place(x, s) for x, s in zip("abc", "ABC")])
        self.assertEqual(names(items), ["a", "b", "lunch", "c"])

    def test_closed_uncertain_or_too_short_hours_are_not_suggested(self):
        items, _ = self.plan([place("closed", "B", closed=True), place("unsure", "B", hours=None),
                              place("shuts early", "B", hours=(540, 660))])  # 10:11 + 60 > 11:00
        self.assertEqual(items, [])

    def test_must(self):
        items, left = self.plan([place("near", "A")], must=[
            place("unsure", "C", hours=None), place("closed", "B", closed=True)])
        self.assertEqual(names(items)[0], "unsure")
        self.assertEqual([(p["id"], why) for p, why in left], [("closed", "closed that day")])
        text = it.describe(self.r, items, left)
        self.assertIn("CHECK OPENING HOURS: 매주 다름", text)
        self.assertIn("Left out: closed", text)

    def test_waits_for_a_late_must_after_filling_in(self):
        items, _ = self.plan([place("near", "A")], must=[place("late", "B", hours=(840, 1080))])
        self.assertEqual(names(items), ["near", "lunch", "late"])
        self.assertEqual(items[-2]["begin"], 840)

    def test_back_at_the_start_by_the_end(self):
        # B: 10:11-11:11, then 11 min back = 11:22
        items, _ = self.plan([place("mid", "B")], end=682)
        self.assertEqual((items[-1]["kind"], items[-1]["arrive"]), ("return", 682))
        self.assertIn("11:22  Back at the start", it.describe(self.r, items, []))
        self.assertEqual(self.plan([place("mid", "B")], end=681)[0], [])

    def test_all_day_places_give_way_to_a_place_with_a_door(self):
        ps = [place("square", "A", hours=(0, 1440)), place("museum", "B")]
        self.assertEqual(names(self.plan(ps)[0])[0], "museum")

    def test_random_plans_hold(self):
        rnd = random.Random(1)
        for _ in range(200):
            ps = [place(str(i), rnd.choice("ABCD"), (o := rnd.randrange(480, 900, 30), o + rnd.randrange(60, 600, 30)),
                        rnd.random() < .2, rnd.choice((60, 90))) for i in range(8)]
            items, _ = self.plan(ps, rnd.randrange(480, 900, 15), rnd.randrange(960, 1300, 15), must=ps[:2])
            self.assertLessEqual(sum(i["kind"] == "visit" for i in items), it.MAX_PLACES)

    def test_no_visit_runs_into_a_break(self):
        items, _ = self.plan([], must=[place("cook", "A", breaks=[(630, 700)])])
        self.assertEqual(items[0]["begin"], 700)
        self.assertEqual(it.problems(self.r, items, START, END), [])
        items[0]["place"]["breaks"] = [(720, 730)]
        self.assertEqual(it.problems(self.r, items, START, END), ["cook: outside its opening hours"])

    def test_food_near_skips_a_break(self):
        noodles = place("noodles", "A", hours=(660, 1320), breaks=[(900, 1020)])
        found = lambda t: bool(it.food_near([noodles], STOPS["A"], t, t + 60))
        self.assertEqual([found(t) for t in (650, 720, 840, 850, 960, 1020, 1270)],
                         [False, True, True, False, False, True, False])

    def test_themed_day_leaves_out_what_is_far(self):
        near = [place("a1", "A"), place("a2", "A"), place("b", "B")]
        def day(*more):
            items, _ = it.build_theme(self.r, near + list(more), STOPS["A"], START, END)
            self.assertEqual(it.problems(self.r, items, START, END), [])
            return sorted(n for n in names(items) if n != "lunch")
        self.assertEqual(day(), ["a1", "a2", "b"])
        self.assertEqual(day(place("a3", "A", featured=False)), ["a1", "a2", "a3", "b"])
        self.assertEqual(day(place("far", "D", featured=False)), ["a1", "a2", "b"])
        self.assertEqual(day(place("shut", "A", closed=True), place("unknown", "A", hours=None)), ["a1", "a2", "b"])
        items, _ = it.build_theme(self.r, [place("far", "D")], STOPS["A"], START, END)
        self.assertEqual(names(items), ["far"])  # better than nothing
        self.assertEqual(it.build_theme(self.r, [], STOPS["A"], START, END), ([], []))

    def test_problems_finds_a_broken_plan(self):
        items, _ = self.plan([place("mid", "B")])
        items[0]["place"]["hours"] = (700, 800)
        self.assertEqual(it.problems(self.r, items, START, END), ["mid: outside its opening hours"])

    def test_featured_first_and_no_libraries(self):
        ps = [place("plain", "A", featured=False), place("known", "B"), place("구립도서관", "A")]
        self.assertEqual(names(self.plan(ps)[0]), ["known", "plain"])

    def test_load_places(self):
        conn = network()
        conn.executescript(tourapi_sync.SCHEMA)
        conn.executescript(tourapi_hours.SCHEMA)
        for cid, ctype in (("1", 12), ("2", 14), ("3", 12)):
            conn.execute("INSERT INTO places (contentid, contenttypeid, title, lat, lon, fetched_at) "
                         "VALUES (?,?,?,36.35,127.38,'')", (cid, ctype, "곳" + cid))
        conn.execute("INSERT INTO place_hours VALUES ('1','','','18:00','02:00','mon','ok','',NULL)")
        conn.execute("INSERT INTO place_hours VALUES ('2','하절기<br>동절기','','09:00','18:00',NULL,'partial','',NULL)")
        a, b, c = it.load_places(conn, "mon")
        self.assertEqual((a["hours"], a["closed"], a["stay"]), ((1080, 1560), True, 60))
        self.assertEqual((b["hours"], b["closed"], b["stay"], b["raw"]), (None, False, 90, "하절기 동절기"))
        self.assertIsNone(c["hours"])
        conn.execute("INSERT INTO place_hours VALUES ('3','3월~10월 10:00~19:00<br>11월~2월 10:00~18:00',"
                     "'추석, 매주 월요일','10:00','19:00','mon','partial','',NULL)")
        c = it.load_places(conn, "mon")[2]
        self.assertEqual((c["hours"], c["closed"], c["check"]), ((600, 1080), True, True))
        self.assertFalse(it.load_places(conn, "tue")[0]["closed"])
        self.assertEqual(router.resolve(conn, "곳2")[2], "곳2")
        self.assertEqual(router.resolve(conn, "A")[2], "A")  # falls back to a bus stop name


if __name__ == "__main__":
    unittest.main()
