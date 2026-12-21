"""Offline checks for transit_sync.py, using fragments of real responses (2026-12-21).
Run from the repository root:  python -m unittest sync/test_transit_sync.py
"""
import os
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import transit_sync as t  # noqa: E402
from tourapi_sync import ApiError  # noqa: E402

ROUTES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?><ServiceResult><msgHeader>
<currentPage>1</currentPage><headerCd>0</headerCd><headerMsg>OK</headerMsg><itemCnt>141</itemCnt>
<itemPageCnt>2</itemPageCnt></msgHeader><msgBody><itemList><ALLO_INTERVAL>30</ALLO_INTERVAL>
<ALLO_INTERVAL_SAT>30</ALLO_INTERVAL_SAT><ALLO_INTERVAL_SUN>30</ALLO_INTERVAL_SUN>
<BUSSTOP_CNT>2</BUSSTOP_CNT><ORIGIN_END>2230</ORIGIN_END><ORIGIN_START>0600</ORIGIN_START>
<ROUTE_CD>30300001</ROUTE_CD><ROUTE_NO>1</ROUTE_NO><ROUTE_TP>5  </ROUTE_TP>
<RUN_DIST_HALF>23.4225</RUN_DIST_HALF><RUN_TM>70    </RUN_TM></itemList></msgBody></ServiceResult>"""

STOPS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?><ServiceResult><msgHeader>
<currentPage>1</currentPage><headerCd>0</headerCd><headerMsg>OK</headerMsg><itemCnt>2</itemCnt>
<itemPageCnt>127</itemPageCnt></msgHeader><msgBody><itemList><BUSSTOP_NM>충대농대종점</BUSSTOP_NM>
<BUSSTOP_SEQ>1</BUSSTOP_SEQ><BUS_NODE_ID>8002736</BUS_NODE_ID><BUS_STOP_ID>42740</BUS_STOP_ID>
<GPS_LATI>36.365704</GPS_LATI><GPS_LONG>127.352036</GPS_LONG><ROAD_NM> </ROAD_NM>
<ROUTE_CD>30300001</ROUTE_CD><TOTAL_DIST>99</TOTAL_DIST></itemList><itemList>
<BUSSTOP_NM>한빛아파트</BUSSTOP_NM><BUSSTOP_SEQ>2</BUSSTOP_SEQ><BUSSTOP_TP> </BUSSTOP_TP>
<BUS_NODE_ID>8002941</BUS_NODE_ID><BUS_STOP_ID>42720</BUS_STOP_ID><GPS_LATI>36.36286</GPS_LATI>
<GPS_LONG>127.353004</GPS_LONG><ROUTE_CD>30300001</ROUTE_CD><TOTAL_DIST>434</TOTAL_DIST>
</itemList></msgBody></ServiceResult>"""


class TestTransit(unittest.TestCase):
    def test_parse_routes_strips_padding(self):
        rows, pages = t.parse_page(ROUTES)
        self.assertEqual(pages, 2)
        row = t.route_row(rows[0])
        self.assertEqual(row[:4], ("30300001", "1", "5", 30))
        self.assertEqual(row[8], 70)  # "70    " -> 70

    def test_parse_stops(self):
        rows, pages = t.parse_page(STOPS)
        self.assertEqual(pages, 127)
        s = t.stop_row(rows[1])
        self.assertEqual(s[:3], ("30300001", 2, "42720"))
        self.assertEqual((s[5], s[6], s[7]), (36.36286, 127.353004, 434))

    def test_error_header(self):
        bad = ROUTES.replace("<headerCd>0</headerCd>", "<headerCd>4</headerCd>")
        with self.assertRaisesRegex(ApiError, "headerCd 4"):
            t.parse_page(bad)
        with self.assertRaises(ApiError):
            t.parse_page('{"not": "xml"}')

    def test_tables_accept_rows(self):
        conn = sqlite3.connect(":memory:")
        conn.executescript(t.SCHEMA)
        conn.executemany("INSERT INTO bus_routes VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                         [t.route_row(r) for r in t.parse_page(ROUTES)[0]])
        conn.executemany("INSERT INTO bus_route_stops VALUES (?,?,?,?,?,?,?,?)",
                         [t.stop_row(r) for r in t.parse_page(STOPS)[0]])
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM bus_route_stops").fetchone()[0], 2)


if __name__ == "__main__":
    unittest.main()
