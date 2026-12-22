"""Checks for the local assistant without a model: dates, clean-up, answers.
Run:  python -m unittest (in app/)"""
import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import local_agent as la  # noqa: E402
from test_agent import TODAY, assistant  # noqa: E402


class Fixed(la.LocalAssistant):
    """The model's form is given instead of asked for."""
    def answer(self, question, **form):
        self._model = lambda q: form
        return self.ask(question)


class TestLocal(unittest.TestCase):
    def setUp(self):
        self.a = Fixed(assistant()[0].conn, today=TODAY)

    def test_dates(self):  # TODAY is Tuesday 2026-12-22
        for text, want in (("내일모레", "2026-12-24"), ("이번 주 금요일에", "2026-12-25"), ("화요일", "2026-12-22"),
                           ("월요일에 쉬나", "2026-12-28"), ("다음 주 수요일", "2026-12-30"), ("주말에", "2026-12-26"),
                           ("3일 뒤", "2026-12-25"), ("1월 2일", "2027-01-02"), ("25일에", "2026-12-25"),
                           ("크리스마스 이브", "2026-12-24"), ("1박 2일 코스", None), ("어떻게 가?", None)):
            got = la.find_date(text, TODAY)
            self.assertEqual(got and got.isoformat(), want, text)

    def test_impossible_date_is_answered(self):
        self.assertIn("달력에 없어요", self.a.answer("2월 30일에 여는 미술관", intent="place", query="미술관"))

    def test_only_what_was_said_is_kept(self):
        q = "내일 10시에 A에서 출발해서 시골길 들르는 코스"
        form = la.tidy({"intent": "plan", "origin": "A", "must_visit": ["시골길", "한빛탑", "A"],
                        "start_time": "10:00", "end_time": "23:59"}, q)
        self.assertEqual(form, {"intent": "plan", "origin": "A", "must_visit": ["시골길"], "start_time": "10:00"})
        form = la.tidy({"intent": "plan", "origin": "부모님", "must_visit": ["대전"], "start_time": "09:00"},
                       "부모님이랑 대전 여행 추천 좀")
        self.assertEqual(form, {"intent": "plan", "must_visit": []})

    def test_route_answer(self):
        text = self.a.answer("시립미술관에서 시골길까지", intent="route", origin="시립미술관", destination="시골길")
        self.assertIn("대전 시립미술관에서 시골길까지 대중교통으로 약 17분", text)
        self.assertIn("A에서 1번 버스를 타고 C에서 내리세요", text)
        self.assertIn("원 정도예요", text)

    def test_unknown_place(self):
        self.assertIn("화성을 찾지 못했어요", self.a.answer(
            "화성에서 시골길까지", intent="route", origin="화성", destination="시골길"))
        self.assertIn("성심당은 없어요", self.a.answer("성심당 영업시간", intent="place", query="성심당"))

    def test_place_answer(self):
        ask = lambda q: self.a.answer(q, intent="place", query="시립미술관")
        self.assertIn("오전 9시부터 오후 6시까지 열어요", ask("시립미술관 언제 열어"))
        self.assertIn("12월 28일 월요일에 쉬어요", ask("시립미술관 월요일에 열어?"))
        self.assertIn("공휴일이라", ask("시립미술관 크리스마스에 열어?"))

    def test_plan_answer(self):
        text = self.a.answer("내일 A에서 출발해서 시립미술관 가는 코스", intent="plan", origin="A", must_visit=["시립미술관"])
        self.assertIn("12월 23일 수요일, A에서 오전 10시에 출발", text)
        self.assertIn("대전 시립미술관을 둘러보세요", text)
        self.assertIn("돌아와요", text)
        self.assertIn("출발 시각, 도착 시각은 말씀하지 않으셔서", text)

    def test_plan_for_today_does_not_start_in_the_past(self):
        at = lambda h, m: datetime.datetime.combine(TODAY, datetime.time(h, m))
        self.assertEqual([la.default_start(TODAY, at(*t)) for t in ((8, 0), (14, 0), (14, 1))], [600, 840, 870])
        self.assertEqual(la.default_start(TODAY + datetime.timedelta(days=1), at(14, 1)), 600)
        self.a.fixed = at(18, 10)
        self.assertIn("시간이 없어요", self.a.answer("A에서 코스 짜줘", intent="plan", origin="A", must_visit=[]))

    def test_particles(self):
        self.assertEqual([la.josa(w, "로") for w in ("대전역", "서울", "정부청사")], ["대전역으로", "서울로", "정부청사로"])


if __name__ == "__main__":
    unittest.main()
