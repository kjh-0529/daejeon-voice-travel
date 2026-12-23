"""Offline checks for tourapi_sync.py; no key or network needed.
Run from the repository root:  python -m unittest sync/test_tourapi_sync.py
"""
import json
import os
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import tourapi_sync as ts  # noqa: E402


def ok_body(items, total):
    return json.dumps({"response": {"header": {"resultCode": "0000", "resultMsg": "OK"},
                                    "body": {"items": items, "totalCount": total}}})


PLACE = {"contentid": "126", "contenttypeid": "12", "title": "Hanbat Arboretum",
         "addr1": "Daejeon", "mapx": "127.3889", "mapy": "36.3671", "tel": "",
         "cpyrhtDivCd": "Type3"}


class TestSync(unittest.TestCase):
    def test_as_list_handles_none_one_many(self):
        self.assertEqual(ts.as_list(""), [])
        self.assertEqual(ts.as_list({"item": PLACE}), [PLACE])
        self.assertEqual(ts.as_list({"item": [PLACE, PLACE]}), [PLACE, PLACE])

    def test_parse_ok_and_errors(self):
        body = ts.parse_response(ok_body({"item": PLACE}, 1))
        self.assertEqual(body["totalCount"], 1)
        xml = ("<OpenAPI_ServiceResponse><cmmMsgHeader><returnAuthMsg>"
               "SERVICE_KEY_IS_NOT_REGISTERED_ERROR</returnAuthMsg></cmmMsgHeader>"
               "</OpenAPI_ServiceResponse>")
        with self.assertRaisesRegex(ts.ApiError, "NOT_REGISTERED"):
            ts.parse_response(xml)
        live_403 = json.dumps({"OpenAPI_ServiceResponse": {"cmmMsgHeader": {
            "errMsg": "SERVICE_KEY_IS_NOT_REGISTERED_ERROR", "returnReasonCode": "30"}}})
        with self.assertRaisesRegex(ts.ApiError, "NOT_REGISTERED"):
            ts.parse_response(live_403)
        subway_ok = json.dumps({"response": {"header": {"resultCode": "00", "resultMsg": "NORMAL SERVICE."},
                                             "body": {"item": {"min": 16, "sec": 40}}}})
        self.assertEqual(ts.parse_response(subway_ok)["item"]["min"], 16)  # seen live
        bad = json.dumps({"response": {"header": {"resultCode": "22", "resultMsg": "LIMITED"}}})
        with self.assertRaisesRegex(ts.ApiError, "LIMITED"):
            ts.parse_response(bad)

    def test_to_row_maps_coordinates_and_blanks(self):
        row = ts.to_row(PLACE, "now")
        self.assertEqual((row["lat"], row["lon"]), (36.3671, 127.3889))
        self.assertIsNone(row["tel"])  # "" becomes NULL
        self.assertEqual(row["contenttypeid"], 12)

    def test_redact_hides_key(self):
        self.assertNotIn("SECRET", ts.redact("https://x?serviceKey=SECRET&a=1", "SECRET"))

    def test_save_is_idempotent(self):
        conn = sqlite3.connect(":memory:")
        conn.execute(ts.SCHEMA)
        ts.save(conn, [ts.to_row(PLACE, "t1")])
        ts.save(conn, [ts.to_row({**PLACE, "title": "New name"}, "t2")])
        self.assertEqual(conn.execute("SELECT COUNT(*), title FROM places").fetchone(), (1, "New name"))


class TestMenu(unittest.TestCase):
    def test_menu_is_added_to_a_file_made_before_restaurants(self):
        import tourapi_hours
        conn = sqlite3.connect(":memory:")
        conn.execute(tourapi_hours.SCHEMA.replace("fetched_at       TEXT NOT NULL,", "fetched_at TEXT NOT NULL")
                     .replace("menu             TEXT    -- restaurants only", ""))
        for _ in range(2):
            tourapi_hours.prepare(conn)
        tourapi_hours.save(conn, "1", "11:00~21:00", "연중무휴", "now", "칼국수")
        self.assertEqual(conn.execute("SELECT open_time, menu FROM place_hours").fetchone(), ("11:00", "칼국수"))


if __name__ == "__main__":
    unittest.main()
