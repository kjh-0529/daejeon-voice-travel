"""Offline tests for subway_sync.time_dist retries. Run: python -m unittest (in sync/)."""
import unittest
from unittest import mock

import subway_sync as m

TIMEOUT = ('{"OpenAPI_ServiceResponse":{"cmmMsgHeader":{"errMsg":"SERVICETIMEOUT_ERROR",'
           '"returnAuthMsg":"서비스 연결실패 에러","returnReasonCode":"05"}}}')  # seen live 2026-12-21
BAD_KEY = ('{"OpenAPI_ServiceResponse":{"cmmMsgHeader":{"errMsg":"SERVICE_KEY_IS_NOT_REGISTERED_ERROR",'
           '"returnAuthMsg":"등록되지 않은 서비스키"}}}')
OK = ('{"response":{"header":{"resultCode":"00","resultMsg":"NORMAL SERVICE."},'
      '"body":{"item":{"distfloat":1.1,"fee":1400,"min":2,"sec":5}}}}')


class FakeSession:
    def __init__(self, bodies):
        self.bodies, self.calls = list(bodies), 0

    def get(self, *a, **k):
        self.calls += 1
        return mock.Mock(text=self.bodies.pop(0))


@mock.patch.object(m.time, "sleep", lambda s: None)
@mock.patch("builtins.print", lambda *a, **k: None)
class TimeDist(unittest.TestCase):
    def test_timeout_is_retried(self):
        s = FakeSession([TIMEOUT, TIMEOUT, OK])
        self.assertEqual(m.time_dist(s, "k", 101, 102), (125, 1.1))
        self.assertEqual(s.calls, 3)

    def test_gives_up_naming_the_pair(self):
        s = FakeSession([TIMEOUT] * 5)
        with self.assertRaisesRegex(m.ApiError, "101→102: SERVICETIMEOUT_ERROR"):
            m.time_dist(s, "k", 101, 102)
        self.assertEqual(s.calls, 5)

    def test_bad_key_is_not_retried(self):
        s = FakeSession([BAD_KEY])
        with self.assertRaisesRegex(m.ApiError, "NOT_REGISTERED"):
            m.time_dist(s, "k", 101, 102)
        self.assertEqual(s.calls, 1)

    def test_documented_shape_with_strings(self):
        doc = ('{"response":{"header":{"resultCode":"00","resultMsg":"NORMAL SERVICE."},"body":{"items":'
               '{"item":{"distfloat":"8.5","fee":"1400","min":"16","sec":"40"}}}}}')
        self.assertEqual(m.time_dist(FakeSession([doc]), "k", 101, 122), (1000, 8.5))

    def test_empty_result_says_so(self):
        empty = '{"response":{"header":{"resultCode":"00","resultMsg":"NORMAL SERVICE."},"body":{"items":""}}}'
        with self.assertRaisesRegex(m.ApiError, "no result"):
            m.time_dist(FakeSession([empty]), "k", 101, 999)


class Positions(unittest.TestCase):
    def setUp(self):
        import sqlite3
        self.conn = sqlite3.connect(":memory:")
        self.conn.execute("CREATE TABLE bus_route_stops (stop_id, name, lat, lon)")
        self.conn.executemany("INSERT INTO bus_route_stops VALUES (?,?,?,?)", [
            ("1", "대전역/중앙시장", 36.0, 127.0), ("2", "서대전역", 37.0, 128.0),
            ("3", "오룡역4번출구", 36.2, 127.2), ("4", "서대전네거리", 36.4, 127.4)])

    def test_exact_name_does_not_pick_up_longer_names(self):
        lat, lon, n, how, names = m.station_position(self.conn, "대전")
        self.assertEqual((lat, n, how, names), (36.0, 1, "exact", ["대전역/중앙시장"]))

    def test_fallback_passes(self):
        self.assertEqual(m.station_position(self.conn, "오룡")[2:4], (1, "contains"))
        self.assertEqual(m.station_position(self.conn, "서대전네거리")[2:4], (1, "no 역"))
        self.assertEqual(m.station_position(self.conn, "용문")[2], 0)

    def test_interpolate_by_track_km(self):
        st = [(1, "a", 36.0, 127.0, 1), (2, "b", None, None, 0), (3, "c", 36.3, 127.3, 1)]
        links = [(1, 2, 60, 1.0), (2, 3, 60, 2.0)]  # b is a third of the way along
        b = m.interpolate(st, links)[1]
        self.assertAlmostEqual(b[2], 36.1)
        self.assertAlmostEqual(b[3], 127.1)


if __name__ == "__main__":
    unittest.main()
