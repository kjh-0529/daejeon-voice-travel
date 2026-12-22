"""Assistant checks with a scripted stand-in for Claude: no key, no network.
Run:  python -m unittest (in app/)"""
import datetime
import os
import sys
import unittest
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.dirname(__file__))
import agent  # noqa: E402
import tourapi_hours  # noqa: E402
import tourapi_sync  # noqa: E402
from test_router import STOPS, network  # noqa: E402

TODAY = datetime.date(2026, 12, 22)


def text(t, stop="end_turn"):
    return NS(content=[NS(type="text", text=t)], stop_reason=stop, usage=USAGE)


def calls(*uses):
    return NS(content=[NS(type="tool_use", id=str(i), name=n, input=a) for i, (n, a) in enumerate(uses)],
              stop_reason="tool_use", usage=USAGE)


USAGE = NS(input_tokens=100, output_tokens=10, cache_read_input_tokens=None, cache_creation_input_tokens=None)


class FakeClaude:
    def __init__(self, *script):
        self.script, self.sent = list(script), []
        self.beta = NS(messages=NS(create=self.create))

    def create(self, **kw):
        self.sent.append(list(kw["messages"]))
        self.last = kw
        r = self.script.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def assistant(*script):
    conn = network()
    conn.executescript(tourapi_sync.SCHEMA)
    conn.executescript(tourapi_hours.SCHEMA)
    for cid, title, stop in (("1", "대전 시립미술관", "A"), ("2", "시골길", "C")):
        conn.execute("INSERT INTO places (contentid, contenttypeid, title, addr1, lat, lon, fetched_at) "
                     "VALUES (?,14,?,'대전광역시 서구',?,?,'')", (cid, title, *STOPS[stop]))
        conn.execute("INSERT INTO place_hours VALUES (?,'','','09:00','18:00','mon','ok','',NULL)", (cid,))
    fake = FakeClaude(*script)
    return agent.Assistant(conn, fake, today=TODAY), fake


ROUTE = ("get_route", {"origin": "시립미술관", "destination": "시골길", "date": "2026-12-22"})


class TestAssistant(unittest.TestCase):
    def test_tools_run_and_answer_is_kept(self):
        a, fake = assistant(calls(ROUTE), text("1번 버스로 약 17분 걸려요."))
        self.assertEqual(a.ask("미술관에서 시골길까지?"), "1번 버스로 약 17분 걸려요.")
        result = fake.sent[1][-1]["content"][0]
        self.assertIn("대전 시립미술관 → 시골길", result["content"])
        self.assertIn("Taxi", result["content"])
        self.assertEqual(len(a.messages), 4)
        self.assertIn("2 model calls", a.describe_stats())

    def test_invented_number_is_rewritten_then_named(self):
        a, fake = assistant(calls(ROUTE), text("999번 버스를 타세요."), text("1번 버스를 타세요."))
        self.assertEqual(a.ask("길 알려줘"), "1번 버스를 타세요.")
        self.assertIn("999", fake.sent[2][-1]["content"])
        a, _ = assistant(text("999번 버스를 타세요."), text("그래도 999번이에요."))
        self.assertIn("확인되지 않은 숫자: 999", a.ask("길 알려줘"))

    def test_tomorrows_date_is_known(self):
        a, _ = assistant(text("내일은 12월 23일이에요."))
        self.assertEqual(a.ask("내일 어디 갈까?"), "내일은 12월 23일이에요.")

    def test_wrong_arguments_go_back_as_errors(self):
        a, fake = assistant(calls(("get_route", {**ROUTE[1], "origin": "화성"}), ("plan_day", {"date": "내일"}),
                                  ("fly", {})), text("찾지 못했어요."))
        a.ask("화성에서 갈래")
        self.assertTrue(all(r["is_error"] for r in fake.sent[1][-1]["content"]))
        self.assertEqual(len(fake.sent[1][-1]["content"]), 3)

    def test_failed_turn_leaves_a_clean_conversation(self):
        a, _ = assistant(calls(ROUTE), text("...", stop="refusal"), text("안녕하세요."))
        with self.assertRaises(RuntimeError):
            a.ask("길 알려줘")
        self.assertEqual((a.messages, a.known), ([], set()))
        self.assertEqual(a.ask("안녕"), "안녕하세요.")

    def test_search_and_plan(self):
        a, _ = assistant()
        found = a.search_places("시립미술관", "2026-12-21")  # a Monday
        self.assertIn('"closed_that_day": true', found)
        self.assertIn("대전 시립미술관", a.search_places("", "2026-12-22"))  # featured
        self.assertNotIn("시골길", a.search_places("", "2026-12-22"))
        plan = a.plan_day("A", "2026-12-22", must_visit=["시립미술관"])
        self.assertIn("Back at the start", plan)
        with self.assertRaises(ValueError):
            a.plan_day("A", "2026-12-22", "18:00", "10:00")

    def test_haiku_is_sent_without_fallbacks(self):
        a, fake = assistant(text("안녕하세요."), text("안녕하세요."))
        a.ask("안녕")
        self.assertEqual(fake.last["fallbacks"], "default")
        a.model = "claude-haiku-5-5"
        a.ask("안녕")
        self.assertNotIn("fallbacks", fake.last)

    def test_number_check(self):
        known = agent.known_numbers("13:05~14:00 bus 605, about 4,800~5,500 won, 9.6 km")
        ok = "605번을 타고 오후 1시 5분에 도착, 4,800원, 9.6 km예요. 모두 3곳이에요."
        self.assertEqual(agent.unsupported(ok, known), [])
        self.assertEqual(agent.unsupported("5,000원쯤이고 3분 걸려요.", known), ["3", "5000"])


if __name__ == "__main__":
    unittest.main()
