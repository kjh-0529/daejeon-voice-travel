"""Offline checks for hours.py, with texts in the styles TourAPI uses.
Run from the repository root:  python -m unittest sync/test_hours.py
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
from hours import clean, parse_hours, parse_restdate, parse_usetime, safe_hours, split_breaks, weekdays_only  # noqa: E402


class TestHours(unittest.TestCase):
    def test_clean_strips_html(self):
        self.assertEqual(clean("09:00~18:00<br>입장마감&nbsp;17:00"), "09:00~18:00\n입장마감\xa017:00")

    def test_usetime(self):
        self.assertEqual(parse_usetime("09:00~18:00 (입장마감 17:00)"), ("09:00", "18:00", True))
        self.assertEqual(parse_usetime("10시 ~ 17시"), ("10:00", "17:00", True))
        self.assertEqual(parse_usetime("9:30-18:00"), ("09:30", "18:00", True))
        # Seasons differ: keep the first range but ask a person to check.
        self.assertEqual(parse_usetime("하절기 09:00~18:00<br>동절기 09:00~17:00"),
                         ("09:00", "18:00", False))
        self.assertEqual(parse_usetime("상시 개방"), ("00:00", "24:00", True))
        self.assertEqual(parse_usetime("홈페이지 참조"), (None, None, False))
        self.assertEqual(parse_usetime(""), (None, None, False))

    def test_restdate(self):
        self.assertEqual(parse_restdate("매주 월요일"), ("mon", True))
        self.assertEqual(parse_restdate("월·화요일"), ("mon,tue", True))
        self.assertEqual(parse_restdate("연중무휴"), ("", True))
        # Ranges cover the days in between (seen live: "매주 토요일~일요일").
        self.assertEqual(parse_restdate("매주 토요일~일요일"), ("sat,sun", True))
        self.assertEqual(parse_restdate("월요일~수요일"), ("mon,tue,wed", True))
        self.assertEqual(parse_restdate("월~금요일"), ("mon,tue,wed,thu,fri", True))
        # A date like 1월 1일 is not a weekday.
        self.assertEqual(parse_restdate("1월 1일"), (None, False))
        # Holiday rules are kept but flagged.
        self.assertEqual(parse_restdate("매주 월요일, 1월 1일, 설·추석 당일"), ("mon", False))
        self.assertEqual(parse_restdate("매주 월요일(공휴일인 경우 그 다음날)"), ("mon", False))
        self.assertEqual(parse_restdate(None), (None, False))

    def test_status(self):
        self.assertEqual(parse_hours("09:00~18:00", "매주 월요일")["parse_status"], "ok")
        self.assertEqual(parse_hours("09:00~18:00", "설·추석 당일")["parse_status"], "partial")
        self.assertEqual(parse_hours("문의", "")["parse_status"], "unparsed")

    def test_safe_hours(self):
        # Seen live: the city museum of art.
        self.assertEqual(safe_hours(
            "- 3월~10월 10:00~19:00<br>- 11월~2월 10:00~18:00<br>※ 매월 마지막 주 수요일은 운영시간 상이하므로 홈페이지 참고",
            "1월 1일 / 설·추석 당일 / 매주 월요일 (단, 월요일이 공휴일인 경우 그 다음날 휴관)"),
            ("10:00", "18:00", "mon"))
        self.assertEqual(safe_hours("09:00~18:00", "설·추석 당일"), ("09:00", "18:00", ""))
        self.assertEqual(safe_hours("상시 개방", "설날, 추석"), ("00:00", "24:00", ""))
        self.assertEqual(safe_hours("10:00~18:00", "둘째, 넷째 월요일"), ("10:00", "18:00", "mon"))
        self.assertEqual(safe_hours("10:00~18:00 / 화요일 휴관", "명절 당일"), ("10:00", "18:00", "tue"))
        self.assertEqual(safe_hours("평일 09:00~18:00", "공휴일"), ("09:00", "18:00", "sat,sun"))
        self.assertEqual(safe_hours("평일 09:00~18:00, 주말 10:00~17:00", "공휴일"), ("10:00", "17:00", ""))

        # Seen live on 2026-12-22.
        self.assertEqual(safe_hours("10:00~17:00", "주말 / 공휴일"), ("10:00", "17:00", "sat,sun"))
        self.assertEqual(safe_hours("10:00~17:00", "매주 월요일 / 1월 1일 / 설날·추석 연휴 / 정부지정 임시공휴일"),
                         ("10:00", "17:00", "mon"))
        self.assertEqual(safe_hours("10:00~17:00 (입장 마감 16:30)", "매주 월요일 / 1월 1일 / 설날·추석 / "
                                    "근로자의 날 / 창립기념일 (5월 10일)"), ("10:00", "17:00", "mon"))

    def test_safe_hours_gives_up(self):
        for use, rest in [("09:00~18:00", ""), ("문의", "매주 월요일"), ("09:00~18:00", "홈페이지 참조"),
                          ("09:00~18:00", "매주 월요일, 12월~2월 휴장"), ("09:00~18:00", "매월 1일"),
                          ("09:00~18:00 / 동절기 휴장", "설날"), ("오후 1:00~5:00", "매주 월요일, 추석"),
                          ("09:00~12:00, 13:00~18:00", "추석"), ("18:00~02:00", "추석"),
                          ("주말 10:00~17:00", "추석"),
                          ("11:00~22:00 (15:00~17:00 준비시간)", "추석"),
                          ("점심 11:00~14:00 / 저녁 17:00~21:00", "추석")]:
            self.assertIsNone(safe_hours(use, rest), (use, rest))

    def test_breaks(self):  # all seen live
        for use, want, breaks in [
                ("- 11:00~22:00<br>- 준비시간 15:00~17:00", ("11:00", "22:00", "mon"), [("15:00", "17:00")]),
                ("- 11:00~22:00<br>- 평일 준비 시간 14:30~17:00", ("11:00", "22:00", "mon"), [("14:30", "17:00")]),
                ("[평일]<br>- 11:30~21:00<br>- 준비시간 15:00~17:00<br>- 점심 마지막 주문 14:00<br>- 저녁 마지막 주문 20:00"
                 "<br>[주말]<br>- 11:30~20:00", ("11:30", "20:00", "mon"), [("15:00", "17:00")]),
                ("09:30~16:40 (휴게시간 11:20~13:20)", ("09:30", "16:40", "mon"), [("11:20", "13:20")]),
                ("11:30~21:20 (마지막 주문 20:20)", ("11:30", "21:20", "mon"), [])]:
            self.assertEqual(safe_hours(use, "매주 월요일"), want, use)
            self.assertEqual(split_breaks(use)[1], breaks, use)

    def test_weekdays_only(self):
        self.assertTrue(weekdays_only("월~금 09:00~18:00"))
        self.assertFalse(weekdays_only("평일 09:00~18:00 / 토요일 09:00~13:00"))
        self.assertFalse(weekdays_only("3월~10월 09:00~18:00"))


if __name__ == "__main__":
    unittest.main()
