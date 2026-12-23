"""Checks for the speech parts that need no model: spelling out, splitting, fixing names.
Run:  python -m unittest (in app/)"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
from stt import fix_names  # noqa: E402

try:
    import tts
except ImportError:  # numpy is not installed
    tts = None

NAMES = ["한밭수목원", "계족산황톳길", "대동벽화마을", "대전시립미술관", "대전시립박물관", "서대전네거리역", "대전역", "테미오래(대전)"]


class TestNames(unittest.TestCase):
    def test_near_misses_become_names(self):  # all but the last were really heard by Whisper
        for heard, want in (
                ("한바수목원 갔다가 계족산항톱길까지", "한밭수목원 갔다가 계족산황톳길까지"),
                ("대동격화 마을까지 어떻게 가?", "대동벽화마을까지 어떻게 가?"),
                ("대전 실임미술관에서", "대전시립미술관에서"),
                ("서대전내거리역에서 오후 2시", "서대전네거리역에서 오후 2시"),
                ("대전 시립 박물관은", "대전시립박물관은"),
                ("이응노미술관이랑 한바수 모건 들리는", "이응노미술관이랑 한밭수목원 들리는")):
            self.assertEqual(fix_names(heard, NAMES), want)

    def test_other_words_stay(self):
        for text in ("부모님이랑 대전 하루 여행 추천 좀", "유성구에 미술관 뭐 있어?", "대전역에서 대전시립박물관까지", ""):
            self.assertEqual(fix_names(text, NAMES), text)


@unittest.skipUnless(tts, "needs numpy")
class TestSpelling(unittest.TestCase):
    def test_spell(self):
        for text, want in (
                ("618번 버스", "육백십팔번 버스"), ("오전 10시 30분", "오전 열시 삼십분"), ("오후 12시", "오후 열두시"),
                ("12,300원에서 110,000원", "만이천삼백원에서 십일만원"), ("12월 25일", "십이월 이십오일"),
                ("6월 6일", "유월 육일"), ("10월 3일", "시월 삼일"),
                ("모두 20곳이고", "모두 스무곳이고"), ("모두 101곳", "모두 백일곳"), ("약 1시간", "약 한시간"),
                ("지하철 1호선", "지하철 일호선"), ("2.5km", "이쩜오케이엠"), ("6분, 7분", "육분, 칠분"),
                ("테미오래(대전)은", "테미오래 대전 은"), ("3 시", "세 시")):
            self.assertEqual(tts.spell(text), want, text)

    def test_pieces(self):
        text = "짧아요. " + "아주 긴 문장이고, " * 20 + "끝나요."
        got = tts.pieces(text)
        self.assertEqual("".join(got).replace(" ", ""), text.replace(" ", ""))
        self.assertLessEqual(max(map(len, got)), tts.MAX_CHARS)
        self.assertEqual(tts.pieces("..."), [])


if __name__ == "__main__":
    unittest.main()
