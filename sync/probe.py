"""Call each Day 4 transit API once and show what really comes back, key masked.

The saved Swagger specs list response fields but not request parameters, so the
parameters below are best guesses to confirm before writing the real sync code.
Full responses are saved to data/samples/ (git-ignored).

Usage (from the repository root):  python sync/probe.py
"""
import os
import sys

import requests

sys.path.insert(0, os.path.dirname(__file__))
from tourapi_sync import load_key, redact  # noqa: E402

BASE = "https://apis.data.go.kr"
PROBES = [
    ("bus_routes", "6300000/busRouteInfo/getRouteInfoAll", {"reqPage": 1}),
    ("bus_route_stops", "6300000/busRouteInfo/getStaionByRouteAll", {"reqPage": 1}),
    ("subway_timedist", "B554695/TimeDistSVC/getTimeDist01",
     {"pageNo": 1, "numOfRows": 10, "_type": "json"}),
]


def main():
    key = load_key()
    os.makedirs("data/samples", exist_ok=True)
    for name, path, params in PROBES:
        try:
            r = requests.get(f"{BASE}/{path}", params={"serviceKey": key, **params}, timeout=20)
            text = redact(r.text, key)
            print(f"== {name}: HTTP {r.status_code}, {r.headers.get('Content-Type')}, {len(r.text)} chars")
        except requests.RequestException as e:
            print(f"== {name}: {redact(str(e), key)}")
            continue
        with open(f"data/samples/{name}.txt", "w", encoding="utf-8") as f:
            f.write(text)
        print(text[:1200], "\n")


if __name__ == "__main__":
    main()
