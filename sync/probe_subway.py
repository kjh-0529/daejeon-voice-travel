"""Find the request parameters of the Daejeon subway travel-time API by trying likely names.

getTimeDist01 answers every call without parameters with one default pair
(8.5 km, 16 min 40 s). A candidate that changes the answer is the right one.
Line 1 runs from 판암 (101) to 반석 (122), about 22 km, so end to end should give
roughly 20 km and 35-45 minutes. Uses at most ~20 calls of the daily 1,000.

Usage (from the repository root):  python sync/probe_subway.py
"""
import os
import sys

import requests

sys.path.insert(0, os.path.dirname(__file__))
from tourapi_sync import load_key, redact  # noqa: E402

URL = "https://apis.data.go.kr/B554695/TimeDistSVC/getTimeDist01"
NAME_PAIRS = [("startStation", "endStation"), ("startStationCode", "endStationCode"),
              ("startStnCd", "endStnCd"), ("stStationCd", "edStationCd"),
              ("dptreStnCd", "arvlStnCd"), ("depStation", "arrStation"),
              ("fromStation", "toStation"), ("startStnNm", "endStnNm"),
              ("stinCd", "arvStinCd"), ("startStationNm", "endStationNm")]
VALUES = [("101", "122"), ("판암", "반석")]


def ask(key, params):
    r = requests.get(URL, params={"serviceKey": key, "_type": "json", **params}, timeout=20)
    return r.status_code, redact(r.text, key)[:300]


def main():
    key = load_key()
    status, default = ask(key, {})
    print(f"default (no parameters): HTTP {status} {default}\n")
    for a, b in NAME_PAIRS:
        for va, vb in VALUES:
            status, text = ask(key, {a: va, b: vb})
            changed = text != default
            print(f"{'*** CHANGED ***' if changed else 'same          '} {a}={va}, {b}={vb}: HTTP {status} {text[:160]}")
            if changed and status == 200 and '"item"' in text:
                print("\nFound it. Paste this output.")
                return
    print("\nNo candidate changed the answer. Please paste the request-parameter table from "
          "the API page (상세기능 → 요청변수), or attach its 활용가이드 file.")


if __name__ == "__main__":
    main()
