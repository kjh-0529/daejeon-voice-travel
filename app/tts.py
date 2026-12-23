"""Korean speech from text with MeloTTS-Korean (MIT), on the CPU.

MeloTTS installs packages for every language it speaks, and that install is broken. We use only
its network code and do the Korean text preparation here: numbers and letters are spelled out,
g2pkk applies the pronunciation rules, and a Korean BERT gives the intonation hints.

Install (from the repository root, in the .venv):
    uv pip install -r app/requirements.txt
    uv pip install --no-deps git+https://github.com/myshell-ai/MeloTTS@209145371cff8fc3bd60d7be902ea69cbdb7965a

The first run downloads about 700 MB of models. Usage:
    python app/tts.py "618번 버스를 타고 정부청사역에서 내리세요." out.wav
"""
import json
import re
import sys
import threading
import time
import types
import wave

import numpy as np

MELO = ("myshell-ai/MeloTTS-Korean", "0207e5adfc90129a51b6b03d89be6d84360ed323")
# Hugging Face's own safetensors conversion (pull request 1): the same weights as main, but not a
# pickle file, which could run code when opened.
BERT = ("kykim/bert-kor-base", "280b7b79f6f9a6eaf02d0d3ccf7874ae6a6bc816")
MAX_CHARS = 90  # longer sentences are split at a comma or a space
PAUSE_S = 0.15

_DIGITS = "영일이삼사오육칠팔구"
_ONES = ["", "한", "두", "세", "네", "다섯", "여섯", "일곱", "여덟", "아홉"]
_TENS = ["", "열", "스물", "서른", "마흔", "쉰", "예순", "일흔", "여든", "아흔"]
_LETTERS = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", (
    "에이 비 씨 디 이 에프 지 에이치 아이 제이 케이 엘 엠 엔 오 피 큐 알 에스 티 유 브이 더블유 엑스 와이 제트").split()))


# --- Text -----------------------------------------------------------------------------------

def sino(n):
    """618 → 육백십팔"""
    if n == 0:
        return "영"
    out = ""
    for unit, name in ((10 ** 8, "억"), (10 ** 4, "만")):
        if n >= unit:
            high, n = divmod(n, unit)
            out += ("" if high == 1 and name == "만" else sino(high)) + name
    for unit, name in ((1000, "천"), (100, "백"), (10, "십"), (1, "")):
        d, n = divmod(n, unit)
        if d:
            out += ("" if d == 1 and name else _DIGITS[d]) + name
    return out


def native(n):
    """The counting form, 1 to 99: 12 → 열두, 20 → 스무"""
    return "스무" if n == 20 else _TENS[n // 10] + _ONES[n % 10]


def spell(text):
    """Only Hangul, spaces and . , ? ! are left, with numbers and letters as they are said."""
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text)

    def number(m):
        n, rest = m[1], m[2] or ""
        if len(n) > 12 or (len(n) > 1 and n[0] == "0"):  # a code, read digit by digit
            return "".join(_DIGITS[int(c)] for c in n) + rest
        if re.match(r"\s*(?:시(?!간?\s*표)|곳|군데|가지|개(?!월)|명|번째)", rest) and 1 <= int(n) <= 99:
            return native(int(n)) + rest
        if re.match(r"\s*월", rest) and n in ("6", "10"):
            return {"6": "유", "10": "시"}[n] + rest
        return sino(int(n)) + rest

    text = re.sub(r"(\d+)\.(\d+)", lambda m: sino(int(m[1])) + "쩜" + "".join(_DIGITS[int(c)] for c in m[2]), text)
    text = re.sub(r"(\d+)(\s*[가-힣]{1,3})?", number, text)
    text = re.sub(r"[A-Za-z]", lambda m: _LETTERS[m[0].upper()], text)
    text = re.sub(r"[^가-힣.,?!\s]", " ", text)
    return re.sub(r"\s+", " ", re.sub(r"\s+([.,?!])", r"\1", text)).strip()


def pieces(text):
    """Sentences short enough for the model."""
    out = []
    for sentence in re.split(r"(?<=[.?!])\s+", text):
        while len(sentence) > MAX_CHARS:
            cut = max(sentence.rfind(", ", 0, MAX_CHARS) + 1, 0) or sentence.rfind(" ", 0, MAX_CHARS)
            cut = cut if cut > 0 else MAX_CHARS
            out.append(sentence[:cut].strip())
            sentence = sentence[cut:].strip()
        if re.search("[가-힣]", sentence):
            out.append(sentence)
    return out


def share(phones, letters):
    """Spread the sounds of a word over its BERT tokens as evenly as possible."""
    return [phones // letters + (i < phones % letters) for i in range(letters)]


# --- Speech ---------------------------------------------------------------------------------

class Speaker:
    def __init__(self):
        import torch
        from g2pkk.g2pkk import G2p
        from g2pkk.utils import get_rule_id2text, parse_table
        from huggingface_hub import hf_hub_download
        from mecab import MeCab
        from transformers import AutoTokenizer, BertModel
        from transformers.utils import logging

        logging.set_verbosity_error()  # it lists every unused weight
        # The next sentence is made while the last one plays: leave a core for the browser's sound.
        torch.set_num_threads(max(1, torch.get_num_threads() - 1))

        if not hasattr(torch.jit, "script"):  # removed in new torch; melo uses it only for speed
            torch.jit.script = lambda f: f
        # Used in training only, and it needs numba.
        sys.modules.setdefault("melo.monotonic_align", types.ModuleType("melo.monotonic_align"))
        from melo.models import SynthesizerTrn
        from melo.text.symbols import language_id_map, language_tone_start_map

        class Pronounce(G2p):
            """g2pkk without its installer and English dictionary; the same MeCab on every system."""
            def __init__(self):
                self.mecab, self.table, self.cmu = MeCab(), parse_table(), {}
                self.rule2text = get_rule_id2text()

            def idioms(self, string, descriptive=False, verbose=False):
                return string

        self.torch, self.pronounce, self.lock = torch, Pronounce(), threading.Lock()
        name, revision = MELO
        with open(hf_hub_download(name, "config.json", revision=revision), encoding="utf-8") as f:
            config = json.load(f)
        data = config["data"]
        self.rate, self.speaker = data["sampling_rate"], data["spk2id"]["KR"]
        self.ids = {s: i for i, s in enumerate(config["symbols"])}
        self.tone, self.language = language_tone_start_map["KR"], language_id_map["KR"]
        self.model = SynthesizerTrn(
            len(self.ids), data["filter_length"] // 2 + 1, config["train"]["segment_size"] // data["hop_length"],
            n_speakers=data["n_speakers"], num_tones=config["num_tones"], num_languages=config["num_languages"],
            **config["model"]).eval()
        weights = torch.load(hf_hub_download(name, "checkpoint.pth", revision=revision),
                             map_location="cpu", weights_only=True)
        self.model.load_state_dict(weights["model"])
        self.tokenizer = AutoTokenizer.from_pretrained(BERT[0], revision=BERT[1])
        self.bert = BertModel.from_pretrained(BERT[0], revision=BERT[1], add_pooling_layer=False).eval()

    def _phones(self, text):
        """(sounds, sounds per BERT token), both with a silence at each end."""
        words = []
        for token in self.tokenizer.tokenize(text):
            if token.startswith("##"):
                words[-1].append(token[2:])
            else:
                words.append([token])
        phones, per_token = ["_"], [1]
        for word in words:
            joined = "".join(word)
            sounds = ["_"] if joined == "[UNK]" else [joined] if joined in ".,?!" else \
                [s for s in self._jamo(joined) if s in self.ids] or ["_"]
            phones += sounds
            per_token += share(len(sounds), len(word))
        return phones + ["_"], per_token + [1]

    def _jamo(self, word):
        from jamo import hangul_to_jamo
        return hangul_to_jamo(self.pronounce(word))

    def _sentence(self, text):
        torch = self.torch
        phones, per_token = self._phones(text)
        ids = [0] * (2 * len(phones) + 1)  # a blank around every sound, as in training
        ids[1::2] = [self.ids[p] for p in phones]
        per_token = [2 * n for n in per_token]
        per_token[0] += 1
        with torch.inference_mode():
            hidden = self.bert(**self.tokenizer(text, return_tensors="pt"), output_hidden_states=True)
            hints = torch.repeat_interleave(hidden.hidden_states[-3][0], torch.tensor(per_token), dim=0).T
            n = len(ids)
            tones, languages = [0] * n, [0] * n
            tones[1::2], languages[1::2] = [self.tone] * len(phones), [self.language] * len(phones)
            audio = self.model.infer(
                torch.tensor([ids]), torch.tensor([n]), torch.tensor([self.speaker]), torch.tensor([tones]),
                torch.tensor([languages]), torch.zeros(1, 1024, n), hints[None],
                sdp_ratio=0.2, noise_scale=0.6, noise_scale_w=0.8, length_scale=1.0)[0][0, 0]
        return audio.numpy()

    def say(self, text):
        """16-bit samples, one sentence at a time, so the first can play while the next is made."""
        for piece in pieces(spell(text)):
            with self.lock:
                audio = self._sentence(piece)
            yield (np.clip(audio, -1, 1) * 32767).astype(np.int16)


def main():
    sys.stdout.reconfigure(errors="replace")
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    began = time.time()
    speaker = Speaker()
    loaded = time.time()
    rate = speaker.rate
    gap = np.zeros(int(rate * PAUSE_S), dtype=np.int16)
    audio = np.concatenate([a for sentence in speaker.say(sys.argv[1]) for a in (sentence, gap)] or [gap])
    with wave.open(sys.argv[2], "wb") as f:
        f.setparams((1, 2, rate, 0, "NONE", None))
        f.writeframes(audio.tobytes())
    print(f"Said as: {spell(sys.argv[1])}\nLoading {loaded - began:.1f} s; speaking {len(audio) / rate:.1f} s "
          f"of sound took {time.time() - loaded:.1f} s")


if __name__ == "__main__":
    main()
