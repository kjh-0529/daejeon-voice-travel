"""Offline checks for hours.py, with texts in the styles TourAPI uses.
Run from the repository root:  python -m unittest sync/test_hours.py
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
from hours import clean, parse_hours, parse_restdate, parse_usetime  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
