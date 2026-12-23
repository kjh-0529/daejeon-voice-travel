"""Checks for the local assistant without a model: dates, clean-up, answers.
Run:  python -m unittest (in app/)"""
import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import local_agent as la  # noqa: E402
from test_agent import TODAY, assistant  # noqa: E402
from test_router import STOPS  # noqa: E402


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
        self.assertIn("달력에서 찾기 어려워요", self.a.answer("2월 30일에 여는 미술관", intent="place", query="미술관"))

    def test_only_what_was_said_is_kept(self):
        q = "내일 10시에 A에서 출발해서 시골길 들르는 코스"
        form = la.tidy({"intent": "plan", "origin": "A", "must_visit": ["시골길", "한빛탑", "A"],
                        "start_time": "10:00", "end_time": "23:59"}, q)
        self.assertEqual(form, {"intent": "plan", "origin": "A", "must_visit": ["시골길"], "start_time": "10:00"})
        form = la.tidy({"intent": "plan", "origin": "부모님", "must_visit": ["대전"], "start_time": "09:00"},
                       "부모님이랑 대전 여행 추천 좀")
        self.assertEqual(form, {"intent": "plan", "must_visit": []})

    def test_words_around_a_place_or_dish_are_dropped(self):
        tidy = lambda q, **form: la.tidy(form, q)
        self.assertEqual(tidy("대전역 근처에서 코스", intent="plan", must_visit=["대전역 근처"]),
                         {"intent": "plan", "origin": "대전역", "must_visit": []})
        for said, want in (("국밥집", "국밥"), ("맛집", ""), ("맛있는 데", ""), ("카페", "카페"), ("칼국수", "칼국수")):
            self.assertEqual(tidy(f"A 옆 {said}", intent="food", near="A 옆", menu=said),
                             {"intent": "food", "near": "A", "menu": want})

    def test_district_is_an_area(self):
        self.assertEqual(la.tidy({"intent": "food", "near": "유성구", "area": "유성구", "menu": "맛집"}, "유성구 맛집"),
                         {"intent": "food", "menu": "", "area": "유성구"})

    def test_one_sentence_per_line_and_thanks(self):
        for line in self.a.answer("날씨", intent="other").split("\n"):
            self.assertRegex(line, r"^[^.?!]+[.?!]$")
        self.assertIn("즐거운 대전 여행", self.a.answer("고마워", intent="other"))

    def test_a_day_is_no_place_to_visit(self):
        q = "크리스마스에 대전역에서 출발해서 한밭수목원 들르는 하루 코스 짜줘"
        form = {"intent": "plan", "origin": "대전역", "must_visit": ["크리스마스", "한밭수목원"]}
        self.assertEqual(la.tidy(form, q)["must_visit"], ["한밭수목원"])

    def test_one_restaurant_is_a_place(self):
        self.assertEqual(la.tidy({"intent": "food", "near": "가마솥국밥", "menu": "가마솥국밥"}, "가마솥국밥 몇 시까지 해?"),
                         {"intent": "place", "query": "가마솥국밥"})

    def test_route_answer(self):
        text = self.a.answer("시립미술관에서 시골길까지", intent="route", origin="시립미술관", destination="시골길")
        self.assertIn("대전 시립미술관에서 시골길까지 대중교통으로 약 17분", text)
        self.assertIn("A에서 1번 버스를 타시고 C에서 내리세요", text)
        self.assertIn("원 정도예요", text)

    def test_unknown_place(self):
        self.assertIn("화성을 찾지 못했어요", self.a.answer(
            "화성에서 시골길까지", intent="route", origin="화성", destination="시골길"))
        self.assertIn("성심당은 아직 안내해 드리기 어려워요", self.a.answer("성심당 영업시간", intent="place", query="성심당"))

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
        self.assertIn("출발 시각, 도착 시각은 따로 말씀하지 않으셔서", text)

    def test_plan_for_today_does_not_start_in_the_past(self):
        at = lambda h, m: datetime.datetime.combine(TODAY, datetime.time(h, m))
        self.assertEqual([la.default_start(TODAY, at(*t)) for t in ((8, 0), (14, 0), (14, 1))], [600, 840, 870])
        self.assertEqual(la.default_start(TODAY + datetime.timedelta(days=1), at(14, 1)), 600)
        self.a.fixed = at(18, 10)
        self.assertIn("시간이 조금 부족해요", self.a.answer("A에서 코스 짜줘", intent="plan", origin="A", must_visit=[]))

    def add_food(self, cid, title, stop, hours=("11:00", "21:00"), closed="", menu=None):
        self.a.conn.execute("INSERT INTO places (contentid, contenttypeid, title, addr1, lat, lon, fetched_at) "
                            "VALUES (?,39,?,'대전광역시 중구',?,?,'')", (cid, title, *STOPS[stop]))
        self.a.conn.execute("INSERT INTO place_hours VALUES (?,'','',?,?,?,?,'',?)",
                            (cid, *hours, closed, "ok" if hours[0] else "unparsed", menu))

    def test_food(self):
        self.add_food("91", "시립미술관 국수", "A", menu="칼국수, 수육")
        self.add_food("92", "쉬는집", "A", closed="tue")
        self.add_food("93", "밤집", "A", hours=("17:00", "23:00"))
        self.add_food("94", "먼집", "D")
        ask = lambda q, **form: self.a.answer(q, intent="food", **form)
        text = ask("시립미술관 근처 점심 맛집", near="시립미술관")
        self.assertIn("대전 시립미술관에서 걸어갈 만한 거리에서", text)  # the sight, not the noodle shop
        self.assertIn("시립미술관 국수(걸어서 1분, 대표 메뉴 칼국수).\n", text)
        for other in ("쉬는집", "밤집", "먼집"):
            self.assertNotIn(other, text)
        self.assertIn("밤집", ask("시립미술관 근처 저녁 먹을 곳", near="시립미술관"))
        self.assertIn("먼집", ask("중구 맛집", area="중구"))
        self.assertIn("칼국수를 파는 음식점 1곳을", ask("A 근처 칼국수", near="A", menu="칼국수"))
        self.assertIn("찾지 못했어요", ask("A 근처 초밥", near="A", menu="초밥"))
        self.assertIn("밤집은 12월 22일 화요일에 오후 5시부터", self.a.answer("밤집 영업시간", intent="place", query="밤집"))

    def test_kitchen_break_is_said_and_late_question_skips_closed(self):
        self.add_food("91", "국수집", "A", hours=(None, None))
        self.a.conn.execute("UPDATE place_hours SET usetime_raw='- 11:00~22:00<br>- 준비시간 15:00~17:00', "
                            "restdate_raw='매주 월요일' WHERE contentid='91'")
        self.assertIn("오전 11시부터 오후 10시까지 열어요.\n오후 3시부터 오후 5시까지는 준비시간이에요.",
                      self.a.answer("국수집 몇 시까지 해", intent="place", query="국수집"))
        ask = lambda: self.a.answer("A 근처 맛집", intent="food", near="A", menu="")
        self.assertIn("국수집", ask())
        self.a.fixed = datetime.datetime.combine(TODAY, datetime.time(21, 30))
        self.assertNotIn("국수집", ask())

    def test_plan_names_restaurants_for_lunch_but_never_as_a_sight(self):
        self.add_food("91", "국수집", "A")
        text = self.a.answer("내일 A에서 출발해서 시립미술관 가는 코스", intent="plan", origin="A", must_visit=["시립미술관"],
                             start_time="10:00")
        self.assertNotIn("국수집을 둘러", text)
        text = self.a.answer("11시 30분에 A에서 출발해서 시립미술관 맛집 코스", intent="plan", origin="A",
                             must_visit=["시립미술관", "맛집"], start_time="11:30")
        self.assertIn("가까운 음식점으로 국수집(걸어서 1분)을 추천해 드려요", text)

    def test_themed_route(self):
        never = lambda q: self.fail("the model is not needed when only a theme is named")
        self.a._model, self.a.themes = never, {
            "빵투어": {"said": ["빵투어", "빵지순례"], "names": ["성심당", "없는집"], "words": ["베이커리"]},
            "명소 돌아보기": {"said": ["명소돌아보기"], "names": ["시립미술관"], "words": []}}
        for cid, title, stop in (("91", "성심당 부띠끄", "A"), ("92", "성심당", "A"), ("93", "A 베이커리", "A"), ("94", "국수집", "A")):
            self.add_food(cid, title, stop, hours=("08:00", "22:00"))
        self.a.conn.execute("INSERT INTO places (contentid, contenttypeid, title, addr1, lat, lon, fetched_at) "
                            "VALUES ('95',12,'대전역','대전광역시 동구',?,?,'')", STOPS["A"])
        text = self.a.ask("내일 빵 투어 추천해 줘")
        self.assertTrue(text.startswith("대쩌니 추천 루트, 빵투어!\n12월 23일 수요일, 대전역에서"), text)
        self.assertIn("까지 성심당을 둘러보세요", text)
        self.assertIn("A 베이커리를 둘러보세요", text)
        for other in ("부띠끄", "시립미술관을 둘러", "국수집을 둘러"):
            self.assertNotIn(other, text)
        self.assertIn("시립미술관을 둘러보세요", self.a.ask("명소 돌아보기"))
        self.assertIn("빵투어, 명소 돌아보기, 이렇게 2가지", self.a.ask("추천 루트 뭐 있어?"))
        self.assertRegex(self.a.describe_themes(), r"(?s)\[빵투어\] 2 usable.*not in the data: 없는집")
        self.a.fixed = datetime.datetime.combine(TODAY, datetime.time(17, 0))
        self.assertIn("12월 23일", self.a.ask("빵투어"))  # today is too short, so tomorrow
        text = self.a.answer("내일 11시에 A에서 출발하는 빵투어", intent="plan", origin="A", must_visit=["빵투어"], start_time="11:00")
        self.assertIn("A에서 오전 11시에 출발하는", text)

    def test_shop_is_not_taken_for_a_sight(self):
        self.add_food("91", "매봉식당 시립미술관본점", "A", hours=("08:00", "22:00"))
        self.add_food("92", "식당 계족산본점", "A", hours=("08:00", "22:00"))
        for names in (["시립미술관"], []):  # by name, and through featured.txt
            self.a.themes = {"명소": {"said": ["명소"], "names": names, "words": []}}
            text = self.a.describe_themes()
            self.assertIn("대전 시립미술관", text)
            self.assertNotIn("식당", text)

    def test_overlapping_breaks_are_one(self):
        self.assertEqual(la.itinerary.merged([(960, 1020), (900, 1020), (1080, 1100)]), [(900, 1020), (1080, 1100)])

    def test_theme_file(self):
        themes = la.itinerary.load_themes()
        self.assertIn("성심당", themes["빵투어"]["names"])
        self.assertEqual(themes["관광명소 돌아보기"]["names"], [])  # featured.txt is used
        self.assertIsNone(la.find_theme("대전역에서 출발하는 하루 코스 추천해 줘", themes))
        self.assertIsNone(la.find_theme("한밭수목원 근처 빵집 추천해 줘", themes))

    def test_particles(self):
        self.assertEqual(la.josa("3번 버스, 지하철 1호선", "로"), "3번 버스, 지하철 1호선으로")
        self.assertEqual([la.josa(w, "로") for w in ("대전역", "서울", "정부청사")], ["대전역으로", "서울로", "정부청사로"])


if __name__ == "__main__":
    unittest.main()
