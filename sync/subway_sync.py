"""Daejeon subway Line 1: station positions and travel times between neighbours.

Times come from TimeDistSVC/getTimeDist01 (parameters strstnno / endstnno, confirmed
from the API page on 2026-12-21): 21 calls for neighbouring pairs plus one end-to-end
call as a check. Station positions are not fetched: each station takes the average
position of the bus stops named after it ("정부청사역", "대전역/중앙시장" ...), which
are at its exits. Run after transit_sync.py.

Usage (from the repository root):  python sync/subway_sync.py
"""
import argparse
import math
import os
import sqlite3
import sys
import time

import requests

sys.path.insert(0, os.path.dirname(__file__))
from tourapi_sync import ApiError, load_key, parse_response, redact  # noqa: E402

URL = "https://apis.data.go.kr/B554695/TimeDistSVC/getTimeDist01"
LINE1 = ["판암", "신흥", "대동", "대전", "중앙로", "중구청", "서대전네거리", "오룡", "용문", "탄방",
         "시청", "정부청사", "갈마", "월평", "갑천", "유성온천", "구암", "현충원", "월드컵경기장",
         "노은", "지족", "반석"]
STATIONS = [(101 + i, name) for i, name in enumerate(LINE1)]

SCHEMA = """
CREATE TABLE IF NOT EXISTS subway_stations (
    no INTEGER PRIMARY KEY, name TEXT NOT NULL, lat REAL, lon REAL, bus_stops_used INTEGER
);
CREATE TABLE IF NOT EXISTS subway_links (
    from_no INTEGER, to_no INTEGER, seconds INTEGER, km REAL, PRIMARY KEY (from_no, to_no)
);
"""


def time_dist(session, key, a, b, retries=4):
    """(seconds, km) from station a to b. The gateway sometimes answers SERVICETIMEOUT_ERROR
    when its backend is slow, so that and network errors are retried with a growing pause."""
    for attempt in range(retries + 1):
        try:
            r = session.get(URL, timeout=20, params={
                "serviceKey": key, "_type": "json", "strstnno": a, "endstnno": b})
            body = parse_response(r.text)
            break
        except (ApiError, requests.RequestException) as e:
            msg = redact(str(e), key)
            transient = "TIMEOUT" in msg.upper() or isinstance(e, requests.RequestException)
            if not transient or attempt == retries:
                raise ApiError(f"{a}→{b}: {msg}")
            print(f"  {a}→{b}: {msg.split(' (')[0]}, retry {attempt + 1}/{retries} in {2 ** (attempt + 1)} s")
            time.sleep(2 ** (attempt + 1))
    # Live answers put the result at body.item; the API page documents body.items.item.
    item = body.get("item") or (body.get("items") or {}).get("item")
    if isinstance(item, list):
        item = item[0] if item else None
    if not item:
        raise ApiError(f"{a}→{b}: no result (are the station codes right?)")
    # The API page types every field as a string, so read them through float.
    return int(float(item["min"])) * 60 + int(float(item["sec"])), float(item["distfloat"])


PASSES = [  # tried in order; the first that finds bus stops wins
    ("exact", "name = ? OR name LIKE ? OR name LIKE ?", lambda n: (f"{n}역", f"{n}역/%", f"{n}역(%")),
    ("contains", "name LIKE ?", lambda n: (f"%{n}역%",)),  # e.g. '오룡역4번출구'
    ("no 역", "name = ? OR name LIKE ? OR name LIKE ?", lambda n: (n, f"{n}/%", f"{n}(%")),
]


def station_position(conn, name):
    """Average of the bus stops named after a station: (lat, lon, count, pass name, stop names)."""
    for label, where, args in PASSES:
        rows = conn.execute(f"SELECT DISTINCT stop_id, name, lat, lon FROM bus_route_stops WHERE {where}",
                            args(name)).fetchall()
        if rows:
            return (sum(r[2] for r in rows) / len(rows), sum(r[3] for r in rows) / len(rows),
                    len(rows), label, sorted({r[1] for r in rows}))
    return None, None, 0, None, []


def interpolate(stations, links):
    """Place stations with no bus stop between their nearest placed neighbours, by track km.
    shortcut: a straight line between neighbours, off by up to a few hundred metres on curves."""
    km_at = [0.0]
    for _, _, _, km in links:
        km_at.append(km_at[-1] + km)
    placed = [i for i, st in enumerate(stations) if st[2] is not None]
    out = list(stations)
    for i, st in enumerate(stations):
        if st[2] is not None:
            continue
        lo = max((j for j in placed if j < i), default=None)
        hi = min((j for j in placed if j > i), default=None)
        if lo is None or hi is None:
            continue  # an end of the line: leave it unplaced
        t = (km_at[i] - km_at[lo]) / (km_at[hi] - km_at[lo])
        (la1, lo1), (la2, lo2) = stations[lo][2:4], stations[hi][2:4]
        out[i] = (st[0], st[1], la1 + t * (la2 - la1), lo1 + t * (lo2 - lo1), 0)
    return out


def metres(lat1, lon1, lat2, lon2):
    return math.hypot((lat2 - lat1) * 111_000, (lon2 - lon1) * 111_000 * math.cos(math.radians(lat1)))


def main():
    sys.stdout.reconfigure(errors="replace")  # Windows pipes use cp949, which lacks some characters
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", default="data/places.db")
    ap.add_argument("--pair", nargs=2, type=int, metavar=("FROM", "TO"),
                    help="only ask for one pair (e.g. 101 102) and print it; nothing is saved")
    args = ap.parse_args()
    if args.pair:
        try:
            s, km = time_dist(requests.Session(), load_key(), *args.pair)
        except ApiError as e:
            sys.exit(f"API error: {e}")
        sys.exit(print(f"{args.pair[0]} → {args.pair[1]}: {s // 60} min {s % 60} s, {km} km"))
    conn = sqlite3.connect(args.db)
    conn.executescript(SCHEMA)
    key = load_key()
    session = requests.Session()
    links = []
    try:
        for (a, na), (b, nb) in zip(STATIONS, STATIONS[1:]):
            s, km = time_dist(session, key, a, b)
            links.append((a, b, s, km))
            print(f"  {na} → {nb}: {s // 60} min {s % 60} s, {km} km")
            time.sleep(0.5)
        whole_s, whole_km = time_dist(session, key, 101, 122)
    except ApiError as e:
        sys.exit(f"API error: {e}")
    stations, found = [], {}
    for no, name in STATIONS:
        lat, lon, n, label, names = station_position(conn, name)
        stations.append((no, name, lat, lon, n))
        found[no] = (label, names)
    stations = interpolate(stations, links)
    with conn:
        conn.execute("DELETE FROM subway_links")
        conn.execute("DELETE FROM subway_stations")
        conn.executemany("INSERT INTO subway_links VALUES (?,?,?,?)",
                         links + [(b, a, s, km) for a, b, s, km in links])
        conn.executemany("INSERT INTO subway_stations VALUES (?,?,?,?,?)", stations)

    total_s = sum(l[2] for l in links)
    print(f"\nSum of neighbours: {total_s // 60} min, {sum(l[3] for l in links):.1f} km; "
          f"end to end from the API: {whole_s // 60} min, {whole_km} km "
          f"(should be close; a big gap means the codes are wrong)")
    missing = [n for _, n, lat, _, _ in stations if lat is None]
    print(f"Stations with no position at all: {missing or 'none'}")
    for no, name, lat, lon, n in stations:
        label, names = found[no]
        how = f"{n} bus stops, {label}: {', '.join(names[:4])}" if n else "between its neighbours"
        print(f"  {no} {name}: {lat and round(lat, 5)}, {lon and round(lon, 5)} ({how})")
    # Check: two neighbouring stations can't be much further apart than the track between them.
    odd = [(a[1], b[1], round(metres(*a[2:4], *b[2:4]) / 1000, 2), km)
           for a, b, (_, _, _, km) in zip(stations, stations[1:], links)
           if a[2] is not None and b[2] is not None and metres(*a[2:4], *b[2:4]) > km * 1000 * 1.3 + 300]
    print(f"Neighbours further apart than their track allows: {odd or 'none'}")
    conn.close()


if __name__ == "__main__":
    main()
