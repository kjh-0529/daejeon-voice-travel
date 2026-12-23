"""Fetch opening hours, and restaurants' main dish, for data/places.db (TourAPI detailIntro2).

One call per place, so only places without hours are fetched unless --refresh is
given (184 sights plus the restaurants; the daily limit is 1,000 calls). Raw text is kept next
to the parsed values, and a sample of 20 is printed for a person to check.

Usage (from the repository root, after tourapi_sync.py):
    python sync/tourapi_hours.py
    python sync/tourapi_hours.py --refresh --sample 30
"""
import argparse
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone

import requests

sys.path.insert(0, os.path.dirname(__file__))
from hours import clean, parse_hours  # noqa: E402
from tourapi_sync import PAUSE_S, ApiError, as_list, call, load_key  # noqa: E402

# Field names differ by content type.
FIELDS = {12: ("usetime", "restdate"), 14: ("usetimeculture", "restdateculture"),
          28: ("usetimeleports", "restdateleports"), 38: ("opentime", "restdateshopping"),
          39: ("opentimefood", "restdatefood")}

SCHEMA = """
CREATE TABLE IF NOT EXISTS place_hours (
    contentid        TEXT PRIMARY KEY REFERENCES places(contentid),
    usetime_raw      TEXT,
    restdate_raw     TEXT,
    open_time        TEXT,
    close_time       TEXT,
    closed_weekdays  TEXT,   -- "mon,tue"; "" = no weekly closure; NULL = unknown
    parse_status     TEXT NOT NULL,   -- ok | partial | unparsed
    fetched_at       TEXT NOT NULL,
    menu             TEXT    -- restaurants only
)
"""


def prepare(conn):
    conn.execute(SCHEMA)
    if not conn.execute("SELECT 1 FROM pragma_table_info('place_hours') WHERE name = 'menu'").fetchone():
        conn.execute("ALTER TABLE place_hours ADD COLUMN menu TEXT")  # a file made before restaurants


def todo(conn, refresh):
    sql = "SELECT contentid, contenttypeid FROM places"
    if not refresh:
        sql += " WHERE contentid NOT IN (SELECT contentid FROM place_hours)"
    return conn.execute(sql).fetchall()


def fetch_one(session, key, contentid, ctype):
    body = call(session, key, "detailIntro2", {"contentId": contentid, "contentTypeId": ctype})
    items = as_list(body.get("items"))
    if not items:
        return None, None, None
    use_f, rest_f = FIELDS.get(ctype, ("usetime", "restdate"))
    menu = clean(items[0].get("firstmenu")) or clean(items[0].get("treatmenu"))
    return clean(items[0].get(use_f)), clean(items[0].get(rest_f)), menu


def save(conn, contentid, use, rest, fetched_at, menu=None):
    row = {"contentid": contentid, "usetime_raw": use or None, "restdate_raw": rest or None,
           "fetched_at": fetched_at, "menu": menu or None, **parse_hours(use, rest)}
    cols = ", ".join(row)
    conn.execute(f"INSERT OR REPLACE INTO place_hours ({cols}) VALUES ({', '.join('?' * len(row))})",
                 list(row.values()))


def reparse(conn):
    """Apply the current parser to stored raw text, so parser fixes need no new API calls."""
    rows = conn.execute("SELECT contentid, usetime_raw, restdate_raw FROM place_hours").fetchall()
    for cid, use, rest in rows:
        p = parse_hours(use, rest)
        conn.execute("UPDATE place_hours SET open_time=?, close_time=?, closed_weekdays=?, "
                     "parse_status=? WHERE contentid=?", (*p.values(), cid))
    conn.commit()


def report(conn, sample, status=None):
    print("\nParse status:")
    for s, n in conn.execute("SELECT parse_status, COUNT(*) FROM place_hours GROUP BY 1 ORDER BY 1"):
        print(f"  {s}: {n}")
    print(f"\n{sample} random places (raw text → parsed) to check by hand:")
    rows = conn.execute(
        "SELECT p.title, h.usetime_raw, h.restdate_raw, h.open_time, h.close_time, "
        "h.closed_weekdays, h.parse_status FROM place_hours h JOIN places p USING (contentid) "
        "WHERE ? IS NULL OR h.parse_status = ? ORDER BY RANDOM() LIMIT ?", (status, status, sample))
    for title, use, rest, o, c, closed, status in rows:
        one = lambda s: (s or "-").replace("\n", " / ")[:80]
        print(f"- {title} [{status}]\n    hours : {one(use)}\n    → {o}~{c}"
              f"\n    closed: {one(rest)}\n    → {closed if closed is not None else '?'}")


def main():
    sys.stdout.reconfigure(errors="replace")  # Windows pipes use cp949, which lacks some characters
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", default="data/places.db")
    ap.add_argument("--refresh", action="store_true", help="fetch every place again")
    ap.add_argument("--sample", type=int, default=20)
    ap.add_argument("--status", choices=["ok", "partial", "unparsed"], help="sample only this status")
    ap.add_argument("--report-only", action="store_true", help="re-parse stored text and report; no API calls")
    args = ap.parse_args()
    if not os.path.exists(args.db):
        sys.exit(f"{args.db} not found; run sync/tourapi_sync.py first.")

    conn = sqlite3.connect(args.db)
    prepare(conn)
    if args.report_only:
        reparse(conn)
        report(conn, args.sample, args.status)
        return
    key = load_key()
    session = requests.Session()
    fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    places = todo(conn, args.refresh)
    print(f"Fetching hours for {len(places)} places")
    try:
        for i, (cid, ctype) in enumerate(places, 1):
            use, rest, menu = fetch_one(session, key, cid, ctype)
            save(conn, cid, use, rest, fetched_at, menu)
            if i % 20 == 0:
                conn.commit()  # keep progress if the daily limit stops us midway
                print(f"  {i}/{len(places)}")
            time.sleep(PAUSE_S)
    except ApiError as e:
        conn.commit()
        print(f"API error, stopped; finished places are saved. Run again to continue: {e}")
    conn.commit()
    report(conn, args.sample, args.status)
    conn.close()


if __name__ == "__main__":
    main()
