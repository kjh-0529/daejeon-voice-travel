"""Copy Daejeon bus routes and their stop sequences into data/places.db.

Two Daejeon BIS operations, XML only (msgHeader / msgBody / itemList), 100 rows a page:
  getRouteInfoAll       141 routes: headway, first and last bus, run time
  getStaionByRouteAll   ~12,600 rows: each route's stops in order, with coordinates
                        and TOTAL_DIST (metres from the route's first stop)
About 130 calls in all. Usage (from the repository root):
    python sync/transit_sync.py
"""
import argparse
import os
import sqlite3
import sys
import time
import xml.etree.ElementTree as ET

import requests

sys.path.insert(0, os.path.dirname(__file__))
from tourapi_sync import ApiError, load_key, redact  # noqa: E402

BASE = "https://apis.data.go.kr/6300000/busRouteInfo"
PAUSE_S = 0.1

SCHEMA = """
CREATE TABLE IF NOT EXISTS bus_routes (
    route_cd       TEXT PRIMARY KEY,
    route_no       TEXT NOT NULL,
    route_tp       TEXT,
    interval_min   INTEGER,  -- weekday headway
    interval_sat   INTEGER,
    interval_sun   INTEGER,
    first_bus      TEXT,     -- HHMM from the origin, weekday
    last_bus       TEXT,
    run_tm_min     INTEGER,
    run_dist_half  REAL,
    stop_cnt       INTEGER
);
CREATE TABLE IF NOT EXISTS bus_route_stops (
    route_cd    TEXT NOT NULL,
    seq         INTEGER NOT NULL,
    stop_id     TEXT NOT NULL,   -- BUS_STOP_ID (the number on the stop sign)
    node_id     TEXT,            -- BUS_NODE_ID (used by the arrival API)
    name        TEXT,
    lat         REAL,
    lon         REAL,
    total_dist  INTEGER,         -- metres from the first stop of the route
    PRIMARY KEY (route_cd, seq)
);
"""


def parse_page(xml_text):
    """Return (rows, page_count) from one BIS XML page; raise ApiError on an error header."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        raise ApiError("response is not XML: " + xml_text[:120])
    code = (root.findtext("msgHeader/headerCd") or "").strip()
    if code != "0":
        # "4" (no data) on a page past the end is treated as empty by the caller.
        raise ApiError(f"headerCd {code}: {(root.findtext('msgHeader/headerMsg') or '').strip()}")
    rows = [{c.tag: (c.text or "").strip() for c in item} for item in root.iter("itemList")]
    return rows, int(root.findtext("msgHeader/itemPageCnt") or 1)


def fetch_all(session, key, operation):
    rows, page, pages = [], 1, 1
    while page <= pages:
        for attempt in range(3):
            try:
                r = session.get(f"{BASE}/{operation}",
                                params={"serviceKey": key, "reqPage": page}, timeout=20)
                if r.status_code >= 500:
                    raise requests.HTTPError(f"HTTP {r.status_code}")
                break
            except requests.RequestException as e:
                if attempt == 2:
                    raise ApiError(redact(str(e), key)) from None
                time.sleep(2 ** attempt)
        got, pages = parse_page(r.text)
        rows += got
        print(f"  {operation} page {page}/{pages}", end="\r")
        page += 1
        time.sleep(PAUSE_S)
    print()
    return rows


def _int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def _float(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def route_row(it):
    return (it["ROUTE_CD"], it["ROUTE_NO"], it.get("ROUTE_TP") or None,
            _int(it.get("ALLO_INTERVAL")), _int(it.get("ALLO_INTERVAL_SAT")),
            _int(it.get("ALLO_INTERVAL_SUN")), it.get("ORIGIN_START") or None,
            it.get("ORIGIN_END") or None, _int(it.get("RUN_TM")),
            _float(it.get("RUN_DIST_HALF")), _int(it.get("BUSSTOP_CNT")))


def stop_row(it):
    return (it["ROUTE_CD"], _int(it["BUSSTOP_SEQ"]), it["BUS_STOP_ID"], it.get("BUS_NODE_ID") or None,
            it.get("BUSSTOP_NM") or None, _float(it.get("GPS_LATI")), _float(it.get("GPS_LONG")),
            _int(it.get("TOTAL_DIST")))


def report(conn):
    q = lambda sql: conn.execute(sql).fetchone()[0]
    print(f"Routes: {q('SELECT COUNT(*) FROM bus_routes')}")
    print(f"Route-stop rows: {q('SELECT COUNT(*) FROM bus_route_stops')}, "
          f"distinct stops: {q('SELECT COUNT(DISTINCT stop_id) FROM bus_route_stops')}")
    bad = conn.execute(
        "SELECT r.route_no, r.stop_cnt, COUNT(s.seq) FROM bus_routes r "
        "LEFT JOIN bus_route_stops s USING (route_cd) GROUP BY r.route_cd "
        "HAVING r.stop_cnt != COUNT(s.seq)").fetchall()
    print(f"Routes whose stop count differs from BUSSTOP_CNT: {len(bad)}")
    for no, want, got in bad[:10]:
        print(f"  route {no}: expected {want}, stored {got}")
    nodist = q("SELECT COUNT(*) FROM bus_route_stops WHERE total_dist IS NULL OR lat IS NULL")
    print(f"Rows missing distance or coordinates: {nodist}")
    print("Three routes to compare with the official route map:")
    for (cd, no) in conn.execute("SELECT route_cd, route_no FROM bus_routes ORDER BY RANDOM() LIMIT 3"):
        names = [n for (n,) in conn.execute(
            "SELECT name FROM bus_route_stops WHERE route_cd=? ORDER BY seq", (cd,))]
        print(f"  {no}: {' → '.join(names[:6])} ... ({len(names)} stops)")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", default="data/places.db")
    args = ap.parse_args()
    os.makedirs(os.path.dirname(args.db) or ".", exist_ok=True)
    key = load_key()
    session = requests.Session()
    conn = sqlite3.connect(args.db)
    conn.executescript(SCHEMA)
    try:
        routes = fetch_all(session, key, "getRouteInfoAll")
        stops = fetch_all(session, key, "getStaionByRouteAll")  # sic: the API's own spelling
    except ApiError as e:
        sys.exit(f"API error: {e}")
    # Replace the whole snapshot so routes that were removed do not linger.
    with conn:
        conn.execute("DELETE FROM bus_route_stops")
        conn.execute("DELETE FROM bus_routes")
        conn.executemany("INSERT INTO bus_routes VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                         [route_row(r) for r in routes])
        conn.executemany("INSERT OR REPLACE INTO bus_route_stops VALUES (?,?,?,?,?,?,?,?)",
                         [stop_row(s) for s in stops])
    report(conn)
    conn.close()


if __name__ == "__main__":
    main()
