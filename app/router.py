"""Approximate bus + walking router over the stop data in data/places.db.

Graph (built in memory, a second or two):
  stop node        one per BUS_STOP_ID
  route-stop node  one per (route, sequence): you are on that bus at that stop
  board   stop → route-stop      wait = half the headway + a transfer penalty
  ride    route-stop → next      time = distance ÷ the route's own average speed
  alight  route-stop → stop      0
  walk    stop → stop ≤ 500 m    straight-line distance × 1.3 at 4.5 km/h
The start and end points walk to stops within 700 m. All times are estimates:
there is no timetable, only headways, and no live traffic.

Usage (from the repository root):
    python app/router.py --from 36.3504,127.3845 --to 36.3326,127.4342
    python app/router.py --from "대전시립미술관" --to "대동벽화마을"
    python app/router.py --stats        # route speeds implied by RUN_TM
"""
import argparse
import heapq
import math
import sqlite3
import statistics
import sys
from collections import defaultdict

WALK_KMH = 4.5
DETOUR = 1.3              # streets are longer than a straight line
WALK_LINK_M = 500         # stop-to-stop walking links
ACCESS_M = 700            # walking from the start / to the end
ACCESS_MAX_M = 1500       # widened when fewer than 3 stops are that close (hills, parks)
MAX_WALK_ONLY_MIN = 40    # longer walk-only answers are reported as "no route"
WALK_WEIGHT = 1.5         # a walking minute counts 1.5x when choosing (shown as real minutes),
                          # so a bus wins over a slightly shorter but long walk
TRANSFER_PENALTY_MIN = 3  # discourages needless changes
DEFAULT_KMH = 18          # used when a route's RUN_TM gives an implausible speed
SUBWAY_HEADWAY_MIN = 10   # Line 1 runs every 5-10 min; off-peak value, so waits are not optimistic
SPEED_RANGE_KMH = (8, 40)

# Taxi estimate. Fares: Daejeon medium taxi from 2026-11-01 as reported by Ajou News
# (2026-10-28); not yet checked against the city's official notice. Daytime only.
TAXI_BASE_WON, TAXI_BASE_M = 4800, 1650
TAXI_STEP_WON, TAXI_STEP_M, TAXI_STEP_S = 100, 125, 29
ROAD_FACTOR = 1.35        # road distance / straight line, typical for a city grid
CAR_KMH = 25              # average door-to-door city speed, lights included
SLOW_SHARE = 0.15         # share of the ride below 15 km/h, billed by time instead


def metres(lat1, lon1, lat2, lon2):
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 2 * r * math.asin(math.sqrt(a))


def walk_min(m):
    return m * DETOUR / (WALK_KMH * 1000 / 60)


class Router:
    def __init__(self, conn, day="weekday"):
        self.stops = {}                       # stop_id -> (name, lat, lon)
        self.edges = defaultdict(list)        # node -> [(next, minutes, kind, info)]
        self.route_info = {}
        interval_col = {"weekday": "interval_min", "sat": "interval_sat", "sun": "interval_sun"}[day]
        routes = conn.execute(f"SELECT route_cd, route_no, {interval_col}, run_tm_min, run_dist_half "
                              "FROM bus_routes")
        stops_by_route = defaultdict(list)
        for cd, seq, sid, name, lat, lon, dist in conn.execute(
                "SELECT route_cd, seq, stop_id, name, lat, lon, total_dist "
                "FROM bus_route_stops ORDER BY route_cd, seq"):
            stops_by_route[cd].append((seq, sid, dist))
            self.stops.setdefault(sid, (name, lat, lon))
        self.speeds = {}
        for cd, no, interval, run_tm, half_km in routes:
            seq = stops_by_route.get(cd, [])
            if len(seq) < 2:
                continue
            # RUN_TM is the time for one direction: route 1 has RUN_DIST_HALF 23.4 km and
            # RUN_TM 70 min (20 km/h); dividing the whole loop by it gave a 28.5 km/h median.
            half_km = half_km or (seq[-1][2] or 0) / 2000
            kmh = half_km / (run_tm / 60) if run_tm else 0
            if not SPEED_RANGE_KMH[0] <= kmh <= SPEED_RANGE_KMH[1]:
                kmh = DEFAULT_KMH  # shortcut: one speed per route; no rush-hour model
            self.speeds[no] = kmh
            wait = (interval or 15) / 2
            self.route_info[cd] = (no, interval)
            for i, (s, sid, dist) in enumerate(seq):
                here = ("R", cd, s)
                self.edges[("S", sid)].append((here, wait + TRANSFER_PENALTY_MIN, "board", cd))
                self.edges[here].append((("S", sid), 0.0, "alight", cd))
                if i + 1 < len(seq):
                    s2, _, dist2 = seq[i + 1]
                    d = max((dist2 or 0) - (dist or 0), 0)
                    minutes = max(d / 1000 / kmh * 60, 0.5)
                    self.edges[here].append((("R", cd, s2), minutes, "ride", cd))
        self._add_subway(conn)
        self._add_walk_links()

    def _add_subway(self, conn):
        """Line 1 as two routes (up and down); stations join the walking network like stops."""
        has = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='subway_links'").fetchone()[0]
        if not has:
            return
        st = {no: (name, lat, lon) for no, name, lat, lon in conn.execute(
            "SELECT no, name, lat, lon FROM subway_stations WHERE lat IS NOT NULL")}
        secs = {(a, b): s for a, b, s in conn.execute("SELECT from_no, to_no, seconds FROM subway_links")}
        for no, (name, lat, lon) in st.items():
            self.stops[f"M{no}"] = (f"{name}역", lat, lon)
        order = sorted(st)
        for cd, seq in (("M1+", order), ("M1-", order[::-1])):
            self.route_info[cd] = ("Line 1", SUBWAY_HEADWAY_MIN)
            for i, no in enumerate(seq):
                here, sid = ("R", cd, i), f"M{no}"
                self.edges[("S", sid)].append((here, SUBWAY_HEADWAY_MIN / 2 + TRANSFER_PENALTY_MIN, "board", cd))
                self.edges[here].append((("S", sid), 0.0, "alight", cd))
                if i + 1 < len(seq):
                    # Sum the links in between, so a station without a position doesn't cut the line.
                    step = 1 if seq[i + 1] > no else -1
                    hops = [secs.get((k, k + step)) for k in range(no, seq[i + 1], step)]
                    if None not in hops:
                        # Station stops are already inside these times: the API gives 판암 → 정부청사
                        # 21.8 min, and press reports at the 2006 opening said 21 min.
                        minutes = sum(hops) / 60
                        self.edges[here].append((("R", cd, i + 1), minutes, "ride", cd))

    def _grid(self):
        grid = defaultdict(list)
        for sid, (_, lat, lon) in self.stops.items():
            grid[(round(lat, 2), round(lon, 2))].append(sid)  # ~1 km cells
        return grid

    def near(self, lat, lon, radius):
        out = []
        span = [k * 0.01 for k in range(-(int(radius / 800) + 1), int(radius / 800) + 2)]
        for dlat in span:
            for dlon in span:
                for sid in self._cells.get((round(lat + dlat, 2), round(lon + dlon, 2)), []):
                    _, la, lo = self.stops[sid]
                    m = metres(lat, lon, la, lo)
                    if m <= radius:
                        out.append((sid, m))
        return out

    def access(self, lat, lon):
        links = self.near(lat, lon, ACCESS_M)
        return links if len(links) >= 3 else self.near(lat, lon, ACCESS_MAX_M)

    def _add_walk_links(self):
        self._cells = self._grid()
        for sid, (_, lat, lon) in self.stops.items():
            for other, m in self.near(lat, lon, WALK_LINK_M):
                if other != sid:
                    self.edges[("S", sid)].append((("S", other), walk_min(m), "walk", None))

    def route(self, start, end, need_subway=False):
        """start and end are (lat, lon). Returns (total_minutes, legs); the weighted cost that
        chose it is left in self.last_cost. need_subway keeps only trips that ride the subway
        somewhere (buses allowed too) and returns (None, None) if there is none."""
        first = (("START",), not need_subway)  # state: (node, subway requirement met)
        heap, best, prev = [(0.0, first)], {first: 0.0}, {}
        start_links = [(("S", sid), walk_min(m), "walk", None) for sid, m in self.access(*start)]
        end_links = dict(self.access(*end))
        best_cost, legs = math.inf, None
        if not need_subway:
            direct = walk_min(metres(*start, *end))
            best_cost, legs = direct * WALK_WEIGHT, [("walk", None, None, None, direct)]
        while heap:
            t, state = heapq.heappop(heap)  # t is the weighted cost, not the shown time
            if t > best.get(state, math.inf) or t >= best_cost:
                continue
            node, met = state
            if met and node[0] == "S" and node[1] in end_links:
                cost = t + walk_min(end_links[node[1]]) * WALK_WEIGHT
                if cost < best_cost:
                    best_cost, legs = cost, self._legs(prev, state, end_links[node[1]])
            nexts = start_links if node == ("START",) else self.edges.get(node, [])
            for nxt, w, kind, cd in nexts:
                new = (nxt, met or (kind == "ride" and cd.startswith("M1")))
                nt = t + (w * WALK_WEIGHT if kind == "walk" else w)
                if nt < best.get(new, math.inf):
                    best[new], prev[new] = nt, (state, kind, cd, w)
                    heapq.heappush(heap, (nt, new))
        self.last_cost = best_cost
        return (sum(l[4] for l in legs) if legs else None), legs  # real minutes (waits hold the penalty)

    def _legs(self, prev, state, last_walk_m):
        node, steps = state[0], []
        while state in prev:
            p, kind, cd, w = prev[state]
            steps.append((kind, cd, p[0], state[0], w))
            state = p
        steps.reverse()
        legs = []
        for kind, cd, a, b, w in steps:
            if kind == "ride":
                if legs and legs[-1][0] == "ride" and legs[-1][1] == cd:
                    k, c, frm, _, mins, n = legs[-1]
                    legs[-1] = (k, c, frm, b, mins + w, n + 1)
                else:
                    legs.append(("ride", cd, a, b, w, 1))
            elif kind == "walk":
                if legs and legs[-1][0] == "walk":
                    legs[-1] = ("walk", None, legs[-1][2], b, legs[-1][4] + w)
                else:
                    legs.append(("walk", None, a, b, w))
            elif kind == "board":
                legs.append(("wait", cd, a, b, w))
        if legs and legs[-1][0] == "walk":
            legs[-1] = ("walk", None, legs[-1][2], None, legs[-1][4] + walk_min(last_walk_m))
        else:
            legs.append(("walk", None, node, None, walk_min(last_walk_m)))
        return legs

    def shown_minutes(self, total, legs):
        """Real minutes: the total without the transfer penalties."""
        return total - TRANSFER_PENALTY_MIN * sum(1 for l in legs if l[0] == "wait")

    def describe(self, total, legs):
        name = lambda n: self.stops[n[1]][0] if n and n[0] == "S" else (
            self.stops[self._sid(n)][0] if n and n[0] == "R" else "")
        if all(l[0] == "walk" for l in legs) and total > MAX_WALK_ONLY_MIN:
            return (f"No bus route found within {ACCESS_MAX_M} m of both ends; "
                    f"walking would take about {total:.0f} min")
        lines = []
        for leg in legs:
            kind = leg[0]
            if kind == "walk":
                lines.append(f"walk {leg[4]:.0f} min" + (f" to {name(leg[3])}" if leg[3] else ""))
            elif kind == "wait":
                no, interval = self.route_info[leg[1]]
                what = "subway" if leg[1].startswith("M1") else "bus"
                lines.append(f"wait for {what} {no} (every {interval} min): ~{leg[4] - TRANSFER_PENALTY_MIN:.0f} min")
            elif kind == "ride":
                no = self.route_info[leg[1]][0]
                what = "subway" if leg[1].startswith("M1") else "bus"
                lines.append(f"{what} {no}: {name(leg[2])} → {name(leg[3])}, {leg[5]} stops, ~{leg[4]:.0f} min")
        return f"Estimated {self.shown_minutes(total, legs):.0f} min (estimate: headways and average speeds, not a timetable)\n  " \
            + "\n  ".join(lines)

    def _sid(self, rnode):
        _, cd, seq = rnode
        for nxt, _, kind, _ in self.edges[rnode]:
            if kind == "alight":
                return nxt[1]


def taxi_fare(road_m, slow_s):
    """Daytime meter fare in won: base fare, then distance steps, plus time steps when slow."""
    steps = math.ceil(max(road_m - TAXI_BASE_M, 0) / TAXI_STEP_M) + int(slow_s // TAXI_STEP_S)
    return TAXI_BASE_WON + steps * TAXI_STEP_WON


def taxi_estimate(start, end):
    """Rough car distance, time and fare; no road network, so straight line x ROAD_FACTOR."""
    road_m = metres(*start, *end) * ROAD_FACTOR
    minutes = road_m / 1000 / CAR_KMH * 60
    fare = taxi_fare(road_m * (1 - SLOW_SHARE), minutes * 60 * SLOW_SHARE)
    low, high = (round(fare * f, -2) for f in (0.9, 1.15))
    return {"km": road_m / 1000, "minutes": minutes, "fare_low": max(int(low), TAXI_BASE_WON), "fare_high": int(high)}


def describe_taxi(t):
    return (f"Taxi or car: about {t['km']:.1f} km, ~{t['minutes']:.0f} min, "
            f"about {t['fare_low']:,}~{t['fare_high']:,} won by taxi "
            f"(estimate: daytime fare, no live traffic; night surcharge not included)")


def resolve(conn, text):
    """'36.35,127.38', a subway station ('대전역'), a place title, or an exact bus stop name."""
    try:
        lat, lon = (float(x) for x in text.split(","))
        return lat, lon, text
    except ValueError:
        row = None
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name='subway_stations'").fetchone():
            row = conn.execute("SELECT lat, lon, name || '역' FROM subway_stations "
                               "WHERE name || '역' = ? AND lat IS NOT NULL", (text,)).fetchone()
        # Restaurants (type 39) come last: their names often contain a district or a sight.
        by_title = ("SELECT lat, lon, title FROM places WHERE REPLACE(title, ' ', '') LIKE ? "
                    "AND lat IS NOT NULL AND (contenttypeid = 39) = ? ORDER BY LENGTH(title) LIMIT 1")
        like = f"%{text.replace(' ', '')}%"
        row = row or conn.execute(by_title, (like, False)).fetchone()
        row = row or conn.execute("SELECT lat, lon, name FROM bus_route_stops WHERE name = ? LIMIT 1",
                                  (text,)).fetchone()
        row = row or conn.execute(by_title, (like, True)).fetchone()
        if not row:
            raise ValueError(f"No place, station or bus stop matches '{text}'")
        return row


def main():
    sys.stdout.reconfigure(errors="replace")  # Windows pipes use cp949, which lacks some characters
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", default="data/places.db")
    ap.add_argument("--from", dest="src")
    ap.add_argument("--to", dest="dst")
    ap.add_argument("--day", choices=["weekday", "sat", "sun"], default="weekday")
    ap.add_argument("--stats", action="store_true")
    ap.add_argument("--compare", action="store_true",
                    help="also show the best route that rides the subway, and both choice scores")
    args = ap.parse_args()
    conn = sqlite3.connect(args.db)
    r = Router(conn, args.day)
    if args.stats:
        v = sorted(r.speeds.values())
        q = statistics.quantiles(v, n=10)
        print(f"Routes: {len(v)}; implied speed km/h: min {v[0]:.1f}, p10 {q[0]:.1f}, "
              f"median {statistics.median(v):.1f}, p90 {q[-1]:.1f}, max {v[-1]:.1f}")
        print(f"Stops: {len(r.stops)}; graph nodes: {len(r.edges)}; "
              f"edges: {sum(len(e) for e in r.edges.values())}")
        return
    try:
        a, b = resolve(conn, args.src), resolve(conn, args.dst)
    except ValueError as e:
        sys.exit(str(e))
    total, legs = r.route(a[:2], b[:2])
    print(f"{a[2]} → {b[2]}")
    print(r.describe(total, legs))
    if args.compare:
        chosen = r.last_cost
        s_total, s_legs = r.route(a[:2], b[:2], need_subway=True)
        print(f"\n[compare] choice score of the route above: {chosen:.1f} "
              f"(walking x{WALK_WEIGHT}, +{TRANSFER_PENALTY_MIN} per boarding)")
        print(f"[compare] best route using the subway, score {r.last_cost:.1f}:")
        print(r.describe(s_total, s_legs) if s_legs else "none")
    print(describe_taxi(taxi_estimate(a[:2], b[:2])))


if __name__ == "__main__":
    main()
