"""Korean speech to text with Whisper small (faster-whisper, int8, CPU).

Whisper often misspells place names, so it gets the well-known ones as hints, and what it
wrote is then compared with every place name we have: "실임미술관" becomes "시립미술관".
"""
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(__file__))
from itinerary import load_featured, load_places  # noqa: E402

MIN_LETTERS = 4  # shorter names are too easy to confuse with ordinary words
MIN_SAME = 0.8  # share of the sounds that must agree
MAX_WORDS = 4  # Whisper may split a name into this many words


def sounds(text):
    return unicodedata.normalize("NFD", text)


def same(a, b):
    """1.0 for equal, by edit distance."""
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            last, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, last + (x != y))
    return 1 - row[-1] / max(len(a), len(b), 1)


def fix_names(text, names):
    """Replace a near miss of a place name with the name; what follows it (에서, 까지) stays."""
    names = {re.sub(r"\s", "", n) for n in names}
    names = [n for n in names if len(n) >= MIN_LETTERS and re.fullmatch("[가-힣]+", n)]
    words, out = text.split(), []
    while words:
        best = (MIN_SAME, 0, "")
        for count in range(1, min(MAX_WORDS, len(words)) + 1):
            joined = "".join(words[:count])
            shortest = len("".join(words[:count - 1])) + 1  # the name must reach the last word
            letters = set(joined)
            for name in names:
                if 2 * len(letters & set(name)) < len(set(name)):
                    continue  # not even half the letters: skip the slow comparison
                for cut in range(max(shortest, len(name) - 1), min(len(joined), len(name) + 1) + 1):
                    score = same(sounds(joined[:cut]), sounds(name))
                    if score > best[0]:
                        best = (score, count, name + joined[cut:])
        _, count, fixed = best
        out.append(fixed or words[0])
        words = words[count or 1:]
    return " ".join(out)


class Listener:
    def __init__(self, conn, model="small"):
        from faster_whisper import WhisperModel

        self.names = [p["title"] for p in load_places(conn, "mon")]
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'subway_stations'").fetchone():
            self.names += [name.removesuffix("역") + "역" for name, in conn.execute("SELECT name FROM subway_stations")]
        # shortcut: Whisper keeps only the first 223 tokens, about 28 names; if featured.txt grows,
        # its last lines give no hint, so keep the important places first.
        self.hints = ", ".join(load_featured())
        self.model = WhisperModel(model, device="cpu", compute_type="int8", download_root="models/whisper")

    def hear(self, audio):
        """The words in an audio file, or in 16 kHz float samples; "" if nobody spoke."""
        segments, _ = self.model.transcribe(audio, language="ko", beam_size=1, vad_filter=True,
                                            hotwords=self.hints or None, condition_on_previous_text=False)
        return fix_names("".join(s.text for s in segments).strip(), self.names)
