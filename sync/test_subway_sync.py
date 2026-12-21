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


if __name__ == "__main__":
    unittest.main()
