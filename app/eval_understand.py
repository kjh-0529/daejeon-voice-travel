"""How well does the local model understand questions? Compares the form it fills in with the
right one, after our own clean-up. Needs llama-server running (see local_agent.py), no database.

    python app/eval_understand.py            # all questions
    python app/eval_understand.py --set new  # only one set
    python app/eval_understand.py --voice    # said by our own voice, then heard by Whisper
    python app/eval_understand.py --voice --no-names  # Whisper alone: no place-name hints or repair

--voice needs data/places.db and the speech packages. A clean computer voice is easier to hear
than a person in a noisy place, so it shows the best case. The voice differs a little each time,
and so does the score.
"""
import argparse
import datetime
import os
import sqlite3
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
from local_agent import URL, LocalAssistant, squeeze  # noqa: E402

TODAY = datetime.date(2026, 12, 22)  # a Tuesday; the dates below depend on it


def d(day):
    return datetime.date(2026, 12, day)


# "tuned": used while writing the prompt and the rules. "new": written before the first run
# on them and not used for tuning, so this set is the fairer measure. "food": written before the
# first run too, when restaurants were added.
SETS = {"tuned": [
    ("대전시립미술관에서 대동벽화마을까지 어떻게 가?", dict(intent="route", origin="대전시립미술관", destination="대동벽화마을")),
    ("내일 10시에 대전역에서 출발해서 이응노미술관이랑 한밭수목원 들르는 하루 코스 짜줘",
     dict(intent="plan", origin="대전역", date=d(23), start_time="10:00", must_visit=["이응노미술관", "한밭수목원"])),
    ("성심당 본점 영업시간 알려줘", dict(intent="place", query="성심당")),
    ("국립중앙과학관 이번 주 금요일에 열어?", dict(intent="place", query="국립중앙과학관", date=d(25))),
    ("토요일에 유성온천역에서 오전 9시부터 오후 5시까지 놀 건데 코스 추천해줘",
     dict(intent="plan", origin="유성온천역", date=d(26), start_time="09:00", end_time="17:00")),
    ("대전역에서 한빛탑까지 택시비 얼마야?", dict(intent="route", origin="대전역", destination="한빛탑")),
    ("유성구에 박물관 뭐 있어?", dict(intent="place", query="박물관", area="유성구")),
    ("오후 1시에 정부청사역에서 출발해서 저녁 7시까지 돌아오는 일정 부탁해. 대전아쿠아리움은 꼭 가고 싶어",
     dict(intent="plan", origin="정부청사역", start_time="13:00", end_time="19:00", must_visit=["대전아쿠아리움"])),
    ("모레 한밭수목원에서 장태산자연휴양림 가는 버스 알려줘",
     dict(intent="route", origin="한밭수목원", destination="장태산자연휴양림", date=d(24))),
    ("오늘 날씨 어때?", dict(intent="other", date=d(22))),
    ("동물원 가려는데 대전역에서 뭐 타야 돼?", dict(intent="route", origin="대전역", destination="동물원")),
    ("내일모레 아침 열한시에 유성온천에서 출발하는 코스 하나 짜줄래? 국립중앙과학관은 넣어줘",
     dict(intent="plan", origin="유성온천", date=d(24), start_time="11:00", must_visit=["국립중앙과학관"])),
    ("일요일에 문 여는 미술관 알려줘", dict(intent="place", query="미술관", date=d(27))),
    ("한밭수목원 갔다가 계족산황톳길까지 이동하려면 얼마나 걸려", dict(intent="route", origin="한밭수목원", destination="계족산황톳길")),
    ("부모님이랑 대전 하루 여행하려고 하는데 추천 좀", dict(intent="plan")),
    ("서대전네거리역에서 오후 두시 반에 출발해서 여섯시까지 구경할 거야 일정 짜줘",
     dict(intent="plan", origin="서대전네거리역", start_time="14:30", end_time="18:00")),
    ("고마워 잘 쓸게", dict(intent="other")),
    ("중구에 가볼 만한 전시관 있을까", dict(intent="place", query="전시관", area="중구")),
    ("금요일 오전 열시에 대전역에서 시작해서 대전오월드랑 뿌리공원 둘 다 가고 싶어",
     dict(intent="plan", origin="대전역", date=d(25), start_time="10:00", must_visit=["대전오월드", "뿌리공원"])),
    ("지질박물관 월요일에 쉬나?", dict(intent="place", query="지질박물관", date=d(28))),
], "new": [
    ("한빛탑에서 성심당 가려면 몇 번 버스 타?", dict(intent="route", origin="한빛탑", destination="성심당")),
    ("택시 타고 유성온천역에서 국립대전현충원 가면 얼마 나와?", dict(intent="route", origin="유성온천역", destination="국립대전현충원")),
    ("다음 주 수요일에 아이랑 갈 만한 과학관 있어?", dict(intent="place", query="과학관", date=d(30))),
    ("대전시민천문대 몇 시까지 해?", dict(intent="place", query="대전시민천문대")),
    ("내일 오후 3시부터 저녁 8시까지 시간이 비는데 대전역 근처에서 어디 둘러보면 좋을까, 코스로 짜 줘",
     dict(intent="plan", origin="대전역", date=d(23), start_time="15:00", end_time="20:00")),
    ("크리스마스에 정부청사역에서 출발해서 한밭수목원이랑 대전시립미술관 도는 일정 만들어 줘",
     dict(intent="plan", origin="정부청사역", date=d(25), must_visit=["한밭수목원", "대전시립미술관"])),
    ("안녕 너는 뭐 할 수 있어?", dict(intent="other")),
    ("대전역에서 뿌리공원 가는 길", dict(intent="route", origin="대전역", destination="뿌리공원")),
    ("동구에 있는 문학관 오늘 문 열었어?", dict(intent="place", query="문학관", area="동구", date=d(22))),
    ("9시 반에 반석역에서 만나서 오후 4시에 헤어질 건데 하루 일정 추천해 줘, 화폐박물관 포함해서",
     dict(intent="plan", origin="반석역", start_time="09:30", end_time="16:00", must_visit=["화폐박물관"])),
], "food": [
    ("한밭수목원 근처 맛집 추천해줘", dict(intent="food", near="한밭수목원")),
    ("대전역 근처에 칼국수 잘하는 집 있어?", dict(intent="food", near="대전역", menu="칼국수")),
    ("유성구에서 저녁 먹을 만한 곳 알려줘", dict(intent="food", area="유성구")),
    ("내일 점심에 국립중앙과학관 주변에서 밥 먹을 데 있을까", dict(intent="food", near="국립중앙과학관", date=d(23))),
    ("대전 맛집 알려줘", dict(intent="food")),
    ("이응노미술관 옆에 카페 있어?", dict(intent="food", near="이응노미술관", menu="카페")),
    ("중구에 두부두루치기 파는 식당 어디야", dict(intent="food", area="중구", menu="두부두루치기")),
    ("배고픈데 유성온천역 근처에서 뭐 먹지", dict(intent="food", near="유성온천역")),
    ("성심당 몇 시에 문 닫아?", dict(intent="place", query="성심당")),
    ("토요일에 대전역에서 출발해서 뿌리공원 들르고 맛집도 가는 코스 짜줘",
     dict(intent="plan", origin="대전역", date=d(26), must_visit=["뿌리공원"])),
]}


def differences(got, want):
    norm = lambda v: sorted(map(squeeze, v)) if isinstance(v, list) else squeeze(v) if isinstance(v, str) else v
    keys = {k for k in got.keys() | want.keys() if got.get(k) or want.get(k)}
    if want["intent"] == "other":
        keys = {"intent"}
    return {k: (got.get(k), want.get(k)) for k in sorted(keys)
            if not (k == "query" and want.get(k) and squeeze(want[k]) in squeeze(got.get(k, "")))
            and norm(got.get(k)) != norm(want.get(k))}


def make_voice(db, names=True):
    """A function that says a text with our TTS and returns what Whisper hears."""
    import numpy as np

    from stt import Listener
    from tts import Speaker
    speaker, listener = Speaker(), Listener(sqlite3.connect(db))
    if not names:
        listener.hints, listener.names = "", []

    def say_and_hear(text):
        audio = np.concatenate(list(speaker.say(text))) / 32768
        at = np.arange(0, len(audio) / speaker.rate, 1 / 16000)  # Whisper wants 16 kHz
        return listener.hear(np.interp(at, np.arange(len(audio)) / speaker.rate, audio).astype(np.float32))
    return say_and_hear


def main():
    sys.stdout.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--set", choices=SETS, action="append")
    ap.add_argument("--url", default=URL)
    ap.add_argument("--voice", action="store_true")
    ap.add_argument("--no-names", action="store_true", help="with --voice: Whisper without our help on place names")
    ap.add_argument("--db", default="data/places.db", help="place names for --voice")
    args = ap.parse_args()
    hear = make_voice(args.db, not args.no_names) if args.voice else lambda text: text
    assistant = LocalAssistant(None, args.url, TODAY)
    for name in args.set or SETS:
        right, times = 0, []
        for question, want in SETS[name]:
            began = time.time()
            heard = hear(question)
            got = assistant.understand(heard)
            times.append(time.time() - began)
            bad = differences(got, want)
            right += not bad
            if bad:
                print(f"X {question}\n" + (f"    heard: {heard}\n" if args.voice else "") + "    " + "; ".join(f"{k}: got {g}, want {w}" for k, (g, w) in bad.items()))
        times.sort()
        print(f"{name}: {right}/{len(times)} right; seconds per question: median {times[len(times) // 2]:.1f}, "
              f"slowest {times[-1]:.1f}", flush=True)


if __name__ == "__main__":
    main()
