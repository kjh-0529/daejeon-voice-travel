"""Build a one-day Daejeon itinerary from places, opening hours and the router.

Greedy: from where you are, go to the place where the visit can begin soonest, repeat.
Squares, parks and streets that never close count as further away than they are, or a
trip from the station would only see what lies around it. So do places not listed in
app/featured.txt; libraries and the like are never suggested. The day ends back at the start.
A place is added on its own only if the whole visit fits its opening hours, read either
with certainty (parse_status 'ok') or as the span common to every season and day listed
(hours.safe_hours), which is marked for the user to check. Places asked for with --must
are tried first and may have unreadable hours; those are marked too.

Usage (from the repository root):
    python app/itinerary.py --from "대전역" --date 2026-12-23 --start 10:00 --end 18:00
    python app/itinerary.py --from "대전역" --must "대전시립미술관" --must "한밭수목원"
    python app/itinerary.py --list-hours     # what was read from the uncertain texts
"""
import argparse
import copy
import datetime
import functools
import itertools
import math
import os
import re
import sqlite3
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "sync"))
from hours import clean, safe_hours, split_breaks, weekdays_only  # noqa: E402
from router import (MAX_WALK_ONLY_MIN, SPEED_RANGE_KMH, Router, describe_taxi,  # noqa: E402
                    metres, resolve, taxi_estimate, walk_min)

STAY_MIN = {12: 60, 14: 90}      # attraction, cultural site: assumptions, not in the data
FOOD = 39                        # TourAPI's type for restaurants
MAX_FOOD_WALK_MIN = 10           # one way; the lunch hour has to hold both ways
MAX_PLACES = 4
LUNCH_FROM, LUNCH_MIN = 11 * 60 + 30, 60
NO_LUNCH_AFTER = 13 * 60 + 30    # trips starting later than this skip lunch
MAX_WAIT_MIN = 30                # longest wait for a door to open while there are other options
ALL_DAY_PENALTY_MIN = 40         # for places open 24 h; both penalties are guesses, as TourAPI
UNLISTED_PENALTY_MIN = 60        # says nothing about how popular a place is
FEATURED = os.path.join(os.path.dirname(__file__), "featured.txt")
THEMES = os.path.join(os.path.dirname(__file__), "themes.txt")
WORTH_NAMED_MIN, WORTH_OTHER_MIN = 45, 30  # one more stop on a themed day is worth this much travel: guesses
ENOUGH_PLACES = 3                # a themed day has at least this many if it can, however far
MAX_CHOICES = 8                  # places a themed day chooses from; every group of them is tried
SHOP_MIN = 40                    # a stop at a shop; the city's bakery bus tour allows 40 to 50
NOT_SIGHTS = re.compile("도서관|문화원|연수원|문화센터|교육센터|전수교육관|문예회관|예술회관|라운지|컨벤션")
ROUTED = 10                      # nearest candidates sent to the router per step (~65 ms each)
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def to_min(hhmm):
    h, m = hhmm.split(":")
    if not (0 <= int(h) <= 24 and 0 <= int(m) < 60):
        raise ValueError(f"not a time: {hhmm}")
    return int(h) * 60 + int(m)


def hhmm(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def load_featured(path=FEATURED):
    with open(path, encoding="utf-8") as f:
        lines = [line.strip().replace(" ", "") for line in f]
    return [line for line in lines if line and not line.startswith("#")]


def load_themes(path=THEMES):
    """{button name: {"said": [...], "names": [...], "words": [...]}}, spaces dropped except in the name."""
    themes = {}
    with open(path, encoding="utf-8") as f:
        for line in map(str.strip, f):
            if line.startswith("["):
                said = [s.strip() for s in line.strip("[]").split("|")]
                theme = themes[said[0]] = {"said": [s.replace(" ", "") for s in said], "names": [], "words": []}
            elif line and not line.startswith("#"):
                theme["words" if line.startswith("+") else "names"].append(line.lstrip("+").replace(" ", ""))
    return themes


def merged(spans):
    """Overlapping spans as one: a break of 15~17 on weekdays and 16~17 on Sundays is 15~17."""
    out = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1]:
            out[-1] = out[-1][0], max(b, out[-1][1])
        else:
            out.append((a, b))
    return out


def theme_places(theme, sights, food):
    """What a themed day can choose from. "featured" are the ones listed by name.
    A shop is taken for a name only if no sight has it: "계족산" is not "매봉식당 계족산본점"."""
    flat = lambda p: p["title"].replace(" ", "")
    names, out = theme["names"], {}
    shops = [p | {"stay": SHOP_MIN, "shop": True} for p in food]
    pool = lambda name: [p for p in sights if name in flat(p)] or [p for p in shops if name in flat(p)]
    for name in names:  # of several branches, one that is open and has the plainest name
        if hits := pool(name):
            p = min(hits, key=lambda p: (not p["hours"] or p["closed"], len(p["title"])))
            out[p["id"]] = p | {"featured": True}
    for p in shops:
        if any(w in flat(p) + (p["menu"] or "") for w in theme["words"]) and not any(n in flat(p) for n in names):
            out[p["id"]] = p | {"featured": False}
    return list(out.values())


def load_places(conn, weekday, food=False):
    """All sights, or all restaurants, with coordinates; 'hours' is (open, close) in minutes, or
    None if unreadable; 'breaks' are closed spans within them; 'check' is True unless the hours were
    read with certainty."""
    out, featured = [], load_featured()
    has_menu = conn.execute("SELECT 1 FROM pragma_table_info('place_hours') WHERE name = 'menu'").fetchone()
    for cid, ctype, title, lat, lon, o, c, closed, status, use, rest, menu in conn.execute(
            "SELECT p.contentid, p.contenttypeid, p.title, p.lat, p.lon, h.open_time, h.close_time, "
            "h.closed_weekdays, h.parse_status, h.usetime_raw, h.restdate_raw, "
            + ("h.menu" if has_menu else "NULL") + " FROM places p LEFT JOIN place_hours h USING (contentid) "
            "WHERE p.lat IS NOT NULL AND (p.contenttypeid = ?) = ? ORDER BY p.contentid", (FOOD, food)):
        hours, days, safe = None, [], None
        if status == "ok":
            days = closed.split(",") + (["sat", "sun"] if weekdays_only(use) else [])
        elif safe := safe_hours(use, rest):
            o, c, closed = safe
            days = closed.split(",")
        if status == "ok" or safe:
            hours = to_min(o), to_min(c)
            if hours[1] <= hours[0]:
                hours = hours[0], hours[1] + 1440  # closes after midnight
        out.append({"id": cid, "title": title, "at": (lat, lon), "hours": hours,
                    "closed": weekday in days, "days": days, "check": status != "ok",
                    "featured": any(f in title.replace(" ", "") for f in featured),
                    "stay": STAY_MIN.get(ctype, 60), "menu": menu,
                    "breaks": merged([(to_min(a), to_min(b)) for a, b in split_breaks(use)[1]]) if hours else [],
                    "raw": " / ".join(clean(t).replace("\n", " ") for t in (use, rest) if t)})
    return out


def day_router(conn, day, routers):
    """(weekday, router for that kind of day); routers is a dict that keeps the ones built."""
    weekday = WEEKDAYS[day.weekday()]
    kind = weekday if weekday in ("sat", "sun") else "weekday"
    if kind not in routers:
        routers[kind] = Router(conn, kind)
    return weekday, routers[kind]


def open_during(p, begin, leave):
    return first_start(p, begin, leave - begin) == begin and leave <= p["hours"][1]


def first_start(p, t, stay):
    """The first minute from t on at which a stay does not run into a break or start too early."""
    t = max(t, p["hours"][0] if p["hours"] else 0)
    for a, b in sorted(p["breaks"]):
        if t < b and a < t + stay:
            t = b
    return t


def food_near(food, at, begin=None, leave=None):
    """[(minutes on foot, restaurant)] within reach and not known to be closed: those with known
    hours first, then the nearest. TourAPI says nothing about how good they are."""
    found = []
    for p in food:
        walk = walk_min(metres(*at, *p["at"]))
        fits = begin is None or not p["hours"] or open_during(p, begin, leave)
        if walk <= MAX_FOOD_WALK_MIN and fits and not p["closed"]:
            found.append((walk, p))
    return sorted(found, key=lambda f: (not f[1]["hours"], f[0], f[1]["id"]))


def find_place(places, text):
    text = text.replace(" ", "")
    hits = [p for p in places if text and text in p["title"].replace(" ", "")]
    if not hits:
        raise ValueError(f"No place matches '{text}'")
    return min(hits, key=lambda p: len(p["title"]))


def travel(router, a, b):
    """(whole minutes, legs, total), or None when there is no bus, subway or short walk."""
    total, legs = router.route(a, b)
    if all(l[0] == "walk" for l in legs) and total > MAX_WALK_ONLY_MIN:
        return None
    return math.ceil(router.shown_minutes(total, legs)), legs, total


def penalty(p):
    all_day = p["hours"] and p["hours"][1] - p["hours"][0] >= 1440
    return (ALL_DAY_PENALTY_MIN if all_day else 0) + (0 if p["featured"] else UNLISTED_PENALTY_MIN)


def least_min(a, b):
    """No trip is faster than this: a straight line at the fastest bus speed allowed."""
    return metres(*a, *b) / 1000 / SPEED_RANGE_KMH[1] * 60


def best_visit(router, here, now, end, home, places, max_wait):
    """The best next visit as (begin, place, trip, trip home), or None. Best is the earliest
    beginning (plus penalty) from which you are still home by the end."""
    near = []
    for p in places:
        closes = p["hours"][1] if p["hours"] else 1440
        soonest = first_start(p, now + least_min(here, p["at"]), p["stay"])
        if soonest + p["stay"] <= min(closes, end - least_min(p["at"], home)):
            near.append((soonest + penalty(p), p["id"], p))
    near.sort()
    for i in range(0, len(near), ROUTED):  # further places only if none of the nearer ones fits
        found = []
        for _, pid, p in near[i:i + ROUTED]:
            trip = travel(router, here, p["at"])
            if not trip:
                continue
            closes = p["hours"][1] if p["hours"] else 1440
            arrive = now + trip[0]
            begin = first_start(p, arrive, p["stay"])
            if begin - arrive <= max_wait and begin + p["stay"] <= min(closes, end):
                found.append((begin + penalty(p), trip[0], pid, begin, p, trip))
        for _, _, _, begin, p, trip in sorted(found, key=lambda f: f[:3]):
            back = travel(router, p["at"], home)
            if back and begin + p["stay"] + back[0] <= end:
                return begin, p, trip, back
    return None


def build(router, places, start_at, start, end, must=(), max_places=MAX_PLACES):
    """Return (items, left_out). Items are visit, lunch and return dicts
    in time order; the return is back at start_at by the end time."""
    if start >= end:
        raise ValueError("the end time must be after the start time")
    must = list({p["id"]: p for p in must}.values())
    max_places = max(max_places, len(must))
    must_ids = {p["id"] for p in must}
    left_out = [(p, "may be closed that day" if p["check"] else "closed that day") for p in must if p["closed"]]
    must = [p for p in must if not p["closed"]]
    others = [p for p in places if p["hours"] and not p["closed"] and p["id"] not in must_ids
              and not NOT_SIGHTS.search(p["title"])]
    items, here, now, visits, back = [], start_at, start, 0, None
    lunch_done = start > NO_LUNCH_AFTER
    while visits < max_places:
        if not lunch_done and now >= LUNCH_FROM and now + LUNCH_MIN <= end:
            items.append({"kind": "lunch", "at": here, "begin": now, "leave": now + LUNCH_MIN})
            now, lunch_done = now + LUNCH_MIN, True
        pick = best_visit(router, here, now, end, start_at, must, MAX_WAIT_MIN)
        if not pick and visits + len(must) < max_places:  # keep room for the places asked for
            pick = best_visit(router, here, now, end, start_at, others, MAX_WAIT_MIN)
        pick = pick or best_visit(router, here, now, end, start_at, must, 1440)
        if not pick:
            break
        begin, p, trip, back = pick
        eat = max(now, LUNCH_FROM)
        if not lunch_done and eat + LUNCH_MIN + trip[0] <= begin:  # eat instead of waiting at the door
            items.append({"kind": "lunch", "at": here, "begin": eat, "leave": eat + LUNCH_MIN})
            now, lunch_done = eat + LUNCH_MIN, True
        items.append({"kind": "visit", "place": p, "from": here, "depart": now,
                      "arrive": now + trip[0], "begin": begin, "leave": begin + p["stay"],
                      "legs": trip[1], "total": trip[2]})
        here, now, visits = p["at"], begin + p["stay"], visits + 1
        must = [m for m in must if m["id"] != p["id"]]
        others = [m for m in others if m["id"] != p["id"]]
    if items and items[-1]["kind"] == "lunch":
        items.pop()  # nothing follows, so the day simply ends before lunch
    if back:
        leave = items[-1]["leave"]
        items.append({"kind": "return", "from": here, "to": start_at, "depart": leave, "begin": leave,
                      "arrive": leave + back[0], "leave": leave + back[0],
                      "legs": back[1], "total": back[2]})
    left_out += [(p, "does not fit the time, or no route") for p in must]
    return items, left_out


def build_theme(router, places, start_at, start, end, must=()):
    """build() for every small group of the places; the best day has the most to see for the least
    time spent on the way. build() alone goes to the nearest place next, which can end far away."""
    router = copy.copy(router)
    router.route = functools.lru_cache(maxsize=None)(router.route)  # the groups share their trips
    must_ids = {p["id"] for p in must}
    places = [p for p in places if p["hours"] and not p["closed"] and p["id"] not in must_ids]
    places = sorted(places, key=lambda p: (not p["featured"], metres(*start_at, *p["at"])))[:MAX_CHOICES]
    worth = {p["id"]: WORTH_NAMED_MIN if p["featured"] else WORTH_OTHER_MIN for p in places}
    best = (-1, 0), None
    for size in range(MAX_PLACES + 1):
        for group in itertools.combinations(places, size):
            items, left_out = build(router, [p | {"featured": True} for p in group], start_at, start, end, must)
            useful = sum(it["leave"] - it["begin"] for it in items if it["kind"] != "return")
            on_the_way = items[-1]["leave"] - start - useful if items else 0
            seen = [it["place"]["id"] for it in items if it["kind"] == "visit"]
            score = min(len(seen), ENOUGH_PLACES), sum(worth.get(pid, 1440) for pid in seen) - on_the_way
            if score > best[0]:
                best = score, (items, left_out)
    return best[1]


def problems(router, items, start, end):
    """Check a finished plan against its own data; an empty list means every time holds."""
    bad, now = [], start
    for it in items:
        if it["kind"] == "visit":
            p, name = it["place"], it["place"]["title"]
            trip = travel(router, it["from"], p["at"])
            if it["depart"] != now or not trip or it["arrive"] != now + trip[0]:
                bad.append(f"{name}: travel time differs from the router")
            if it["begin"] < it["arrive"] or it["leave"] - it["begin"] != p["stay"]:
                bad.append(f"{name}: visit is cut short")
            if p["closed"] or (p["hours"] and not open_during(p, it["begin"], it["leave"])):
                bad.append(f"{name}: outside its opening hours")
        elif it["kind"] == "return":
            trip = travel(router, it["from"], it["to"])
            if it["depart"] != now or not trip or it["arrive"] != now + trip[0]:
                bad.append("return: travel time differs from the router")
        elif it["begin"] < now:
            bad.append("lunch overlaps another item")
        now = it["leave"]
    if now > end:
        bad.append("runs past the end time")
    return bad


def describe(router, items, left_out):
    lines = []
    for it in items:
        if it["kind"] == "lunch":
            lines.append(f"{hhmm(it['begin'])}~{hhmm(it['leave'])}  Lunch near where you are")
            continue
        to = it["place"]["at"] if it["kind"] == "visit" else it["to"]
        lines.append(f"{hhmm(it['depart'])}  " + router.describe(it["total"], it["legs"]).replace("\n", "\n     "))
        lines.append("       " + describe_taxi(taxi_estimate(it["from"], to)))
        if it["kind"] == "return":
            lines.append(f"{hhmm(it['arrive'])}  Back at the start")
            continue
        p = it["place"]
        wait = it["begin"] - it["arrive"]
        lines.append(f"{hhmm(it['begin'])}~{hhmm(it['leave'])}  {p['title']}"
                     + (f" (arrive {hhmm(it['arrive'])}, opens {hhmm(it['begin'])})" if wait else ""))
        if p["hours"]:
            lines.append(f"       open {hhmm(p['hours'][0])}~{hhmm(p['hours'][1])}")
        if p["check"]:
            lines.append(f"       CHECK OPENING HOURS: {p['raw'] or 'none given'}")
    if not items:
        lines.append("No place fits this time window.")
    lines += [f"Left out: {p['title']} ({why})" for p, why in left_out]
    lines.append("Visit lengths are assumptions (60 or 90 min). Public holidays are not checked.")
    return "\n".join(lines)


def main():
    sys.stdout.reconfigure(errors="replace")  # Windows pipes use cp949, which lacks some characters
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", default="data/places.db")
    ap.add_argument("--from", dest="src", help="place, station, bus stop or lat,lon")
    ap.add_argument("--date", type=datetime.date.fromisoformat, default=datetime.date.today())
    ap.add_argument("--start", type=to_min, default="10:00")
    ap.add_argument("--end", type=to_min, default="18:00", help="when you must be back at the start")
    ap.add_argument("--must", action="append", default=[], help="a place to include (repeatable)")
    ap.add_argument("--list-hours", action="store_true", help="list the uncertain places and what was read")
    args = ap.parse_args()
    if not (args.src or args.list_hours):
        ap.error("--from is required")
    conn = sqlite3.connect(args.db)
    weekday = WEEKDAYS[args.date.weekday()]
    places = load_places(conn, weekday)
    if args.list_hours:
        unsure = [p for p in places if p["check"]]
        usable = [p for p in unsure if p["hours"]]
        for p in usable + [p for p in unsure if not p["hours"]]:
            read = (f"{hhmm(p['hours'][0])}~{hhmm(p['hours'][1])}, closed {','.join(filter(None, p['days'])) or '-'}"
                    if p["hours"] else "not usable")
            print(f"- {p['title']}: {read}\n    {p['raw'] or 'no text'}")
        print(f"\nCertain: {len(places) - len(unsure)}; safe span, to check: {len(usable)}; "
              f"not usable: {len(unsure) - len(usable)}")
        titles = [p["title"].replace(" ", "") for p in places if p["hours"]]
        lost = [f for f in load_featured() if not any(f in t for t in titles)]
        print(f"In featured.txt but without usable hours or not in the data: {', '.join(lost) or 'none'}")
        return
    _, router = day_router(conn, args.date, {})
    try:
        lat, lon, name = resolve(conn, args.src)
        must = [find_place(places, t) for t in args.must]
        # Don't suggest the place you are already at, unless asked for.
        items, left_out = build(router, [p for p in places if p["title"] != name],
                                (lat, lon), args.start, args.end, must)
    except ValueError as e:
        sys.exit(str(e))
    print(f"{args.date} ({weekday}) from {name}, {hhmm(args.start)}~{hhmm(args.end)}\n")
    print(describe(router, items, left_out))
    bad = problems(router, items, args.start, args.end)
    print("Self-check: " + ("; ".join(bad) if bad else "all times fit the opening hours and the router"))


if __name__ == "__main__":
    main()
