"""Copy Daejeon places from TourAPI (KorService2) into a local SQLite file.

The assistant searches this file instead of calling the API, because the API allows
1,000 calls a day and because the LLM must only mention places that really exist.

Usage (from the repository root):
    python sync/tourapi_sync.py --list-regions        # check Daejeon's region code first
    python sync/tourapi_sync.py                       # attractions (12), cultural sites (14), food (39)
    python sync/tourapi_sync.py --types 12 --region 30 --db data/places.db

The service key is read from DATA_GO_KR_KEY in the git-ignored .env file. Use the
portal's "Decoding" key: requests encodes it once, so the "Encoding" key would be
encoded twice and rejected.
"""
import argparse
import json
import os
import re
import sqlite3
import sys
import time
from datetime import datetime, timezone

import requests
from dotenv import load_dotenv

BASE_URL = "https://apis.data.go.kr/B551011/KorService2"
COMMON_PARAMS = {"MobileOS": "ETC", "MobileApp": "DaejeonVoiceTravel", "_type": "json"}
PAGE_SIZE = 100
PAUSE_S = 0.1  # between calls, to be polite to the API
# Rough box around Daejeon, used only to flag suspicious coordinates.
DAEJEON_LAT = (36.18, 36.50)
DAEJEON_LON = (127.24, 127.56)

SCHEMA = """
CREATE TABLE IF NOT EXISTS places (
    contentid      TEXT PRIMARY KEY,
    contenttypeid  INTEGER NOT NULL,
    title          TEXT NOT NULL,
    addr1          TEXT,
    addr2          TEXT,
    lat            REAL,
    lon            REAL,
    tel            TEXT,
    firstimage     TEXT,
    cpyrhtDivCd    TEXT,
    lDongRegnCd    TEXT,
    lDongSignguCd  TEXT,
    modifiedtime   TEXT,
    fetched_at     TEXT NOT NULL
)
"""
COLUMNS = ["contentid", "contenttypeid", "title", "addr1", "addr2", "lat", "lon", "tel",
           "firstimage", "cpyrhtDivCd", "lDongRegnCd", "lDongSignguCd", "modifiedtime",
           "fetched_at"]


class ApiError(Exception):
    pass


def load_key():
    load_dotenv()
    key = os.environ.get("DATA_GO_KR_KEY", "").strip()
    if not key:
        sys.exit("DATA_GO_KR_KEY is missing. Put it in .env (Decoding key).")
    return key


def redact(text, key):
    """Hide the key in any text we print; request errors often contain the full URL."""
    return text.replace(key, "***") if key else text


def as_list(items):
    """data.go.kr returns items as "" (none), {"item": {...}} (one) or {"item": [...]} (many)."""
    if not items:
        return []
    item = items.get("item", [])
    return item if isinstance(item, list) else [item]


def parse_response(text):
    """Return the response body, or raise ApiError for the API's error formats."""
    if text.lstrip().startswith("<"):
        # Gateway errors can come back as XML even when JSON was asked for.
        found = re.search(r"<errMsg>(.*?)</errMsg>", text) \
            or re.search(r"<returnAuthMsg>(.*?)</returnAuthMsg>", text) \
            or re.search(r"<resultMsg>(.*?)</resultMsg>", text)
        raise ApiError(found.group(1) if found else "unexpected XML response")
    try:
        data = json.loads(text)
    except ValueError:
        raise ApiError("response is neither JSON nor XML")
    gateway = data.get("OpenAPI_ServiceResponse", {}).get("cmmMsgHeader")
    if gateway:  # seen live: HTTP 403 with this body for an unregistered key
        raise ApiError(f"{gateway.get('errMsg')} ({gateway.get('returnAuthMsg')})")
    header = data.get("response", {}).get("header", {})
    if header.get("resultCode") not in ("0000", "00"):  # TourAPI says 0000, the subway API 00
        raise ApiError(f"{header.get('resultCode')}: {header.get('resultMsg')}")
    return data["response"]["body"]


def call(session, key, operation, params, retries=3):
    for attempt in range(retries):
        try:
            r = session.get(f"{BASE_URL}/{operation}",
                            params={"serviceKey": key, **COMMON_PARAMS, **params}, timeout=15)
            if r.status_code >= 500:
                raise requests.HTTPError(f"HTTP {r.status_code}")  # retried
            return parse_response(r.text)  # 4xx bodies carry the reason; not retried
        except requests.RequestException as e:
            if attempt == retries - 1:
                raise ApiError(redact(str(e), key)) from None
            time.sleep(2 ** attempt)


def to_row(item, fetched_at):
    def num(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None
    row = {c: (item.get(c) or None) for c in COLUMNS}
    row["contenttypeid"] = int(item["contenttypeid"])
    row["lat"] = num(item.get("mapy"))  # mapy is latitude
    row["lon"] = num(item.get("mapx"))  # mapx is longitude
    row["fetched_at"] = fetched_at
    return row


def fetch_all(session, key, region, content_type):
    items, page = [], 1
    while True:
        body = call(session, key, "areaBasedList2", {
            "lDongRegnCd": region, "contentTypeId": content_type,
            "numOfRows": PAGE_SIZE, "pageNo": page, "arrange": "C"})
        items += as_list(body.get("items"))
        total = int(body.get("totalCount") or 0)
        if page * PAGE_SIZE >= total:
            return items, total
        page += 1
        time.sleep(PAUSE_S)


def save(conn, rows):
    cols = ", ".join(COLUMNS)
    marks = ", ".join(f":{c}" for c in COLUMNS)
    updates = ", ".join(f"{c}=excluded.{c}" for c in COLUMNS if c != "contentid")
    conn.executemany(f"INSERT INTO places ({cols}) VALUES ({marks}) "
                     f"ON CONFLICT(contentid) DO UPDATE SET {updates}", rows)
    conn.commit()


def report(conn):
    print("\nStored places by type:")
    for t, n in conn.execute("SELECT contenttypeid, COUNT(*) FROM places GROUP BY 1 ORDER BY 1"):
        print(f"  type {t}: {n}")
    missing = conn.execute("SELECT COUNT(*) FROM places WHERE lat IS NULL OR lon IS NULL").fetchone()[0]
    outside = conn.execute(
        "SELECT title, lat, lon FROM places WHERE lat IS NOT NULL AND NOT "
        "(lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?)", (*DAEJEON_LAT, *DAEJEON_LON)).fetchall()
    print(f"Missing coordinates: {missing}")
    print(f"Outside the Daejeon box: {len(outside)}")
    for title, lat, lon in outside[:10]:
        print(f"  {title}: {lat}, {lon}")
    print("\n10 random places to check on a map:")
    for title, lat, lon in conn.execute("SELECT title, lat, lon FROM places ORDER BY RANDOM() LIMIT 10"):
        print(f"  {title}: {lat}, {lon}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    # 30 = Daejeon, confirmed with --list-regions on 2026-12-21.
    ap.add_argument("--region", default="30", help="legal-dong province code (lDongRegnCd)")
    ap.add_argument("--types", type=int, nargs="+", default=[12, 14, 39],
                    help="contentTypeId: 12 attraction, 14 cultural site, 15 festival, 39 food")
    ap.add_argument("--db", default="data/places.db")
    ap.add_argument("--list-regions", action="store_true", help="print province codes and exit")
    args = ap.parse_args()

    key = load_key()
    session = requests.Session()
    try:
        if args.list_regions:
            body = call(session, key, "ldongCode2", {"numOfRows": 50})
            for it in as_list(body.get("items")):
                print(it.get("code") or it.get("lDongRegnCd"), it.get("name") or it.get("lDongRegnNm"))
            return

        os.makedirs(os.path.dirname(args.db) or ".", exist_ok=True)
        conn = sqlite3.connect(args.db)
        conn.execute(SCHEMA)
        fetched_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        for t in args.types:
            items, total = fetch_all(session, key, args.region, t)
            save(conn, [to_row(it, fetched_at) for it in items])
            print(f"type {t}: received {len(items)} of {total}")
        report(conn)
        conn.close()
    except ApiError as e:
        sys.exit(f"API error: {e}")


if __name__ == "__main__":
    main()
