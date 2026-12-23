"""Travel assistant on a free local model (Qwen3.5-4B, Apache 2.0): no API key, no cost.

The model does one small job: it turns a question into a form (intent, places, times). Our
code works out the date, searches, routes and plans, and writes the answer from templates,
so the model has no chance to invent a time, a line or a fare. Names and times in the form
that are not in the question are dropped. Each question stands alone; earlier ones are not
remembered.

Start the model server first and leave it running (the first start downloads 3 GB):
    llama-server -hf ggml-org/Qwen3.5-4B-GGUF:Q4_K_M --no-mmproj -c 4096 -np 1 --port 8080

Usage (from the repository root):
    python app/local_agent.py                                  # chat; empty line to quit
    python app/local_agent.py "내일 10시에 대전역에서 출발하는 하루 코스 짜줘"
    python app/local_agent.py --themes      # which places of app/themes.txt are in the data
"""
import argparse
import datetime
import json
import math
import os
import re
import sqlite3
import sys
import time

import requests

sys.path.insert(0, os.path.dirname(__file__))
import itinerary  # noqa: E402
from itinerary import WEEKDAYS, day_router, load_places, to_min  # noqa: E402
from router import MAX_WALK_ONLY_MIN, resolve, taxi_estimate  # noqa: E402

URL = "http://127.0.0.1:8080"
KST = datetime.timezone(datetime.timedelta(hours=9))  # the server's clock may be UTC
MAX_LISTED, MAX_FOOD = 5, 3
DAY_NAMES = "월화수목금토일"
FIXED_HOLIDAYS = {(1, 1), (3, 1), (5, 5), (6, 6), (8, 15), (10, 3), (10, 9), (12, 25)}

PROMPT = """대전 여행 비서에게 온 질문을 JSON으로 바꾼다. 질문에 나온 말만 쓰고, 나오지 않은 항목은 뺀다.
intent:
- route: 한 곳에서 다른 한 곳까지 가는 방법, 걸리는 시간, 택시비
- plan: 하루 코스나 일정 짜기, 여러 곳을 둘러보기
- food: 맛집, 음식점, 식당, 카페, 먹을 곳 추천
- place: 장소 찾기, 운영시간, 쉬는 날. 이름이 나온 가게의 영업시간도 place
- other: 날씨, 인사 등 그 밖의 모든 것
origin: 출발하는 곳
destination: route에서 도착하는 곳
must_visit: plan에서 들르고 싶은 장소들
query: place에서 찾는 장소의 이름이나 종류 (예: 미술관)
near: food에서 이 근처를 찾는 기준 장소
menu: food에서 찾는 음식이나 가게 종류 (예: 칼국수, 국밥집, 카페, 맛집)
area: 구나 동 이름 (예: 서구)
start_time, end_time: 출발하는 시각과 끝나는 시각, 24시간제 HH:MM"""
_TEXT = {"type": "string"}
_CLOCK = {"type": "string", "pattern": "^([01][0-9]|2[0-3]):[0-5][0-9]$"}
_LIST = {"type": "array", "items": _TEXT}


def _form(intent, required=(), **fields):
    return {"type": "object", "additionalProperties": False, "required": ["intent", *required],
            "properties": {"intent": {"const": intent}, **fields}}


SCHEMA = {"anyOf": [  # one form per intent, so nothing needed is left out and nothing else gets in
    _form("route", ["destination"], origin=_TEXT, destination=_TEXT),
    _form("plan", ["must_visit"], origin=_TEXT, must_visit=_LIST, start_time=_CLOCK, end_time=_CLOCK),
    _form("food", ["menu"], near=_TEXT, menu=_TEXT, area=_TEXT),
    _form("place", ["query"], query=_TEXT, area=_TEXT),
    _form("other")]}

# The tone is a guide's: polite, sorry once when something is missing, then what to try next. It never
# claims to know what it does not, and asks no yes/no question, since it forgets the last question.
NAME = "대쩌니"
HELP = (f"저는 대전 여행을 도와드리는 {NAME}예요. 길 찾기, 하루 코스, 추천 루트, 관광지 운영시간, 근처 음식점을 안내해 드릴 수 있어요. "
        "예를 들어, 내일 10시에 대전역에서 출발하는 하루 코스 짜 줘, 라고 편하게 말씀해 주세요.")
THANKS = "도움이 되셨다니 기뻐요. 즐거운 대전 여행 되세요."
CHECK_FIRST = " 정확한 운영시간은 방문 전에 한 번 더 확인해 주시면 좋겠어요."
LEFT_OUT = {"closed that day": "그날 쉬어서", "may be closed that day": "그날 쉴 수 있어서",
            "does not fit the time, or no route": "시간 안에 다녀오기 어려워서"}


# --- Reading the question -----------------------------------------------------------------

_DAY_WORD = re.compile(r"크리스마스(?:이브)?|성탄절|오늘|내일|모레|주말|.요일")  # no place to visit


def find_date(text, today):
    """The day a question is about, or None if it names none. Small models get weekdays wrong."""
    after = lambda n: today + datetime.timedelta(days=n)
    if m := re.search(r"(\d{1,2})월\s*(\d{1,2})일", text):
        day = datetime.date(today.year, int(m[1]), int(m[2]))
        return day if day >= today else day.replace(year=today.year + 1)
    if m := re.search(r"크리스마스\s*(이브)?|성탄절", text):
        day = datetime.date(today.year, 12, 24 if m[1] else 25)
        return day if day >= today else day.replace(year=today.year + 1)
    if m := re.search(r"(\d{1,2})일\s*(?:뒤|후)", text):
        return after(int(m[1]))
    for word, n in (("글피", 3), ("모레", 2), ("내일", 1), ("오늘", 0)):  # 내일모레 is 모레
        if word in text:
            return after(n)
    if m := re.search(r"(다음\s*주|담주)?\s*(?:([월화수목금토일])요일|주말)", text):
        weekday = DAY_NAMES.index(m[2]) if m[2] else 5
        if m[1]:
            return after(7 - today.weekday() + weekday)
        return after((weekday - today.weekday()) % 7)
    if m := re.search(r"(?<!박)(?<!박 )(?<!\d)(\d{1,2})일(?!\s*(?:동안|간|정도|코스|권))", text):
        for n in range(62):  # the next day with that number
            if after(n).day == int(m[1]):
                return after(n)
    return None


def default_start(day, now):
    """When a plan sets off if nobody said: 10:00, or for today the next half hour after that."""
    soon = -(-(now.hour * 60 + now.minute) // 30) * 30 if day == now.date() else 0
    return max(600, soon)


def squeeze(text):
    return re.sub(r"\s", "", text)


_DETAIL = re.compile(r"에서|부터|까지|출발|들르|들러|\d")  # a themed day with more to understand than its name


def find_theme(question, themes):
    """The name of the themed route asked for, "" for "which ones are there?", or None."""
    said = squeeze(question)
    for name, theme in themes.items():
        if any(s in said for s in theme["said"]):
            return name
    return "" if re.search("추천루트|추천경로|테마", said) and not _DETAIL.search(said) else None


ANY_FOOD = re.compile("맛집|맛있|음식|식당|먹을|^(?:아침|점심|저녁|밥|밥집|식사|곳|데)$")
MEALS = {"아침": 8 * 60, "점심": 12 * 60, "저녁": 18 * 60}
_TIME = re.compile(r"\d\s*시|[한두세네섯곱덟홉열]\s*시|정오|\d:\d\d")


def tidy(form, question):
    """Keep only what the question supports."""
    said = squeeze(question)
    is_said = lambda v: v and squeeze(v) in said and squeeze(v) not in ("대전", "대전시")
    out = {"intent": form["intent"]}
    out |= {k: form[k].strip() for k in ("origin", "destination", "query", "near", "menu", "area") if is_said(form.get(k))}
    place = lambda v: re.sub(r"(?<=\S)\s*(?:근처|주변|인근|옆|앞)$", "", v.strip())  # "대전역 근처" → "대전역"
    out |= {k: place(out[k]) for k in out.keys() & {"origin", "destination", "near"}}
    if "origin" in out and not re.search(  # "부모님이랑" is no place to start from
            re.escape(squeeze(out["origin"])) + "(?:에서|부터|출발|시작|갔다|근처|앞)", said):
        del out["origin"]
    if not out.get("area", "구").endswith(("구", "동")):  # a misheard word, not a district
        del out["area"]
    if out["intent"] == "route" and "destination" not in out:
        return {"intent": "other"}
    if out.get("near") and out["near"] == out.get("menu"):  # "가마솥국밥 몇 시까지 해?" is about one place
        return {"intent": "place", "query": out["near"]}
    if re.search("[구동]$", out.get("near", "")):  # a district is an area, not a spot to walk from
        out["area"] = out.pop("near")
    if "menu" in out:  # "국밥집" → "국밥"; "맛집" is no dish
        dish = "" if ANY_FOOD.search(out["menu"]) else re.sub(r"집$", "", out["menu"])
        out |= {"menu": dish}
    if out["intent"] == "plan":
        must = [place(m) for m in form["must_visit"] if is_said(place(m)) and not ANY_FOOD.search(m)
                and not _DAY_WORD.fullmatch(squeeze(m)) and m != "카페"]
        if "origin" not in out:  # the start sometimes ends up among the places to visit
            out |= {"origin": m for m in must if re.search(re.escape(squeeze(m)) + "(?:근처|주변)?에서", said)}
        out["must_visit"] = [m for m in must if m != out.get("origin")]
        times = {k: form[k] for k in ("start_time", "end_time") if form.get(k)}
        named = len(_TIME.findall(question))
        if named == 1 and len(times) == 2:  # one of the two was made up
            del times["start_time" if re.search(r"시\s*(?:반|\d+분)?\s*(?:까지|전)", question) else "end_time"]
        out |= times if named else {}
    return out


# --- Speaking Korean ----------------------------------------------------------------------

def one_per_line(text):
    return re.sub(r"(?<=[.?!])\s+", "\n", text.strip())


def josa(word, pair):
    """The word with the right particle: josa('대전역', '은는') → '대전역은'. '로' also works."""
    last = re.sub(r"\([^)]*\)|[^가-힣]", "", word)[-1:]
    final = (ord(last) - 0xAC00) % 28 if last else 0
    if pair == "로":
        return word + ("으로" if final and final != 8 else "로")
    return word + pair[0 if final else 1]


def clock(minutes):
    h, m = divmod(minutes % 1440, 60)
    part = "오전" if h < 12 else "오후"
    return f"{part} {h % 12 or 12}시" + (f" {m}분" if m else "")


def say_date(day):
    return f"{day.month}월 {day.day}일 {DAY_NAMES[day.weekday()]}요일"


def say_hours(p):
    if p["hours"][1] - p["hours"][0] >= 1440:
        return "하루 종일 열려 있어요"
    breaks = " ".join(f"{clock(a)}부터 {clock(b)}까지는 준비시간이에요." for a, b in p["breaks"])
    return f"{clock(p['hours'][0])}부터 {clock(p['hours'][1])}까지 열어요" + (f". {breaks[:-1]}" if breaks else "")


def say_taxi(a, b):
    t = taxi_estimate(a, b)
    return f"택시로는 약 {t['minutes']:.0f}분, 요금은 {t['fare_low']:,}원에서 {t['fare_high']:,}원 정도예요."


def line_name(router, cd):
    return "지하철 1호선" if cd.startswith("M1") else f"{router.route_info[cd][0]}번 버스"


def stop_name(router, node):
    return router.stops[node[1] if node[0] == "S" else router._sid(node)][0]


def say_legs(router, legs):
    """Every step of a trip, for a route question."""
    out, walk = [], 0
    for leg in legs:
        if leg[0] == "walk":
            walk = round(leg[4])
        elif leg[0] == "ride":
            at, to = stop_name(router, leg[2]), stop_name(router, leg[3])
            place = f"{walk}분 걸어서 {at}에서" if walk else "같은 정류장에서" if out else f"{at}에서"
            out.append(f"{place} {josa(line_name(router, leg[1]), '을를')} 타시고 {to}에서 내리세요.")
            walk = 0
    for i in range(1, len(out)):
        out[i] = "그다음 " + out[i]
    return " ".join(out + ([f"거기서 {walk}분 걸으시면 도착해요."] if walk else []))


def say_trip(router, total, legs):
    """One phrase for a trip inside a day plan."""
    lines = list(dict.fromkeys(line_name(router, l[1]) for l in legs if l[0] == "ride"))
    minutes = max(1, math.ceil(router.shown_minutes(total, legs)))
    return (josa(", ".join(lines), "로") if lines else "걸어서") + f" 약 {minutes}분"


def say_food(found):
    """'A(걸어서 3분, 대표 메뉴 칼국수), B(…)'"""
    out = []
    for walk, p in found:
        dish = re.split(r"[,/·\n(]", p["menu"] or "")[0].strip()
        notes = ([f"걸어서 {max(1, round(walk))}분"] if walk is not None else []) + ([f"대표 메뉴 {dish}"] if dish else [])
        out.append(p["title"] + (f"({', '.join(notes)})" if notes else ""))
    return ", ".join(out)


# --- The assistant ------------------------------------------------------------------------

class LocalAssistant:
    """ask() returns the answer; .stats describes the last question."""

    def __init__(self, conn, url=URL, today=None):
        self.conn, self.url = conn, url
        self.fixed = today and datetime.datetime.combine(today, datetime.time())  # for tests
        self.routers, self.stats, self.themes = {}, {}, itinerary.load_themes()

    @property
    def today(self):
        return self.now.date()

    @property
    def now(self):
        return self.fixed or datetime.datetime.now(KST)

    def _model(self, question):
        r = requests.post(f"{self.url}/v1/chat/completions", timeout=120, json={
            "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": question}],
            "temperature": 0, "max_tokens": 300, "chat_template_kwargs": {"enable_thinking": False},
            "response_format": {"type": "json_schema", "json_schema": {
                "name": "question", "schema": SCHEMA, "strict": True}}})
        r.raise_for_status()
        return json.loads(r.json()["choices"][0]["message"]["content"])

    def understand(self, question):
        theme = find_theme(question, self.themes)
        if theme is None:
            form = tidy(self._model(question), question)
        elif theme and _DETAIL.search(question):
            form = self._model(question)
            if form["intent"] != "plan":
                form = {"intent": "plan", "must_visit": []} | ({"origin": form["origin"]} if "origin" in form else {})
            named = "".join(self.themes[theme]["said"])
            form["must_visit"] = [m for m in form["must_visit"] if squeeze(m) not in named]
            form = tidy(form, question) | {"theme": theme}
        else:  # the name is enough; the model is not needed
            form = {"intent": "plan", "must_visit": [], "theme": theme}
        day = find_date(question, self.today)
        return form | ({"date": day} if day else {})

    def ask(self, question):
        began = time.time()
        try:
            find_date(question, self.today)
        except ValueError:  # such as 2월 30일
            self.stats = {"form": None, "understand": 0, "seconds": time.time() - began}
            return one_per_line("말씀하신 날짜는 달력에서 찾기 어려워요. 날짜를 한 번 더 말씀해 주시겠어요?")
        form = self.understand(question)
        self.stats = {"form": form, "understand": time.time() - began}
        day = form.get("date", self.today)
        try:
            answer = getattr(self, "_" + form["intent"])(form, day, question)
        except ValueError as e:
            name = re.search(r"matches '(.*)'", str(e))
            answer = (f"죄송해요, {josa(name[1], '을를')} 찾지 못했어요. 대전에 있는 곳이라면 이름을 한 번 더 말씀해 주시겠어요?"
                      if name else "죄송해요, 말씀하신 조건으로는 안내해 드리기 어려워요. "
                                   "날짜나 시간을 바꿔서 말씀해 주시면 다시 찾아볼게요.")
            self.stats["error"] = str(e)
        self.stats["seconds"] = time.time() - began
        return one_per_line(answer)

    def _other(self, form, day, question):
        return THANKS if re.search("고마|고맙|감사", question) else HELP

    def _route(self, form, day, question):
        start = form.get("origin", "대전역")
        a, b = resolve(self.conn, start), resolve(self.conn, form["destination"])
        _, router = day_router(self.conn, day, self.routers)
        total, legs = router.route(a[:2], b[:2])
        assumed = "" if "origin" in form else "출발지를 따로 말씀하지 않으셔서 대전역에서 출발하는 길로 안내해 드릴게요. "
        trip = f"{a[2]}에서 {b[2]}까지 "
        if all(l[0] == "walk" for l in legs):
            if total > MAX_WALK_ONLY_MIN:
                text = f"죄송해요, {trip}가는 대중교통은 찾지 못했어요."
            else:
                text = f"{trip}걸어서 약 {max(1, round(total))}분 걸려요."
        else:
            text = f"{trip}대중교통으로 약 {router.shown_minutes(total, legs):.0f}분 걸려요. {say_legs(router, legs)}"
        parts = [text, say_taxi(a[:2], b[:2])]
        if "택시" in question:
            parts = [trip + parts[1], text.replace(trip, "", 1)]
        return assumed + " ".join(parts)

    def _food(self, form, day, question):
        food = load_places(self.conn, WEEKDAYS[day.weekday()], food=True)
        dish, area = form.get("menu", ""), form.get("area", "")
        begin = next((t for word, t in MEALS.items() if word in question), None)
        if day == self.today and begin is None:  # nothing that is about to close
            now = self.now.hour * 60 + self.now.minute
            food = [p for p in food if not p["hours"] or now + 60 <= p["hours"][1]]
        if dish:
            words = ("카페", "커피") if dish == "카페" else (squeeze(dish),)
            food = [p for p in food if any(w in squeeze(p["title"] + (p["menu"] or "")) for w in words)]
        if area and "near" not in form:
            address = dict(self.conn.execute("SELECT contentid, addr1 FROM places"))
            here = [p for p in food if area in (address[p["id"]] or "") and not p["closed"]
                    and (begin is None or not p["hours"] or itinerary.open_during(p, begin, begin + 60))]
            found = [(None, p) for p in sorted(here, key=lambda p: (not p["hours"], p["id"]))]
            where = f"{area}에서"
        else:
            lat, lon, name = resolve(self.conn, form.get("near", "대전역"))
            found = itinerary.food_near(food, (lat, lon), begin, begin and begin + 60)
            where = f"{name}에서 걸어갈 만한 거리에서"
        assumed = "" if "near" in form or area else "위치를 따로 말씀하지 않으셔서 대전역 근처로 안내해 드릴게요. "
        what = "카페" if dish == "카페" else f"{josa(dish, '을를')} 파는 음식점" if dish else "음식점"
        if not found:
            return (f"{assumed}죄송해요, {where} {josa(what, '은는')} {say_date(day)}에 갈 만한 곳을 찾지 못했어요. "
                    "다른 동네나 메뉴를 말씀해 주시면 다시 찾아볼게요.")
        found = found[:MAX_FOOD]
        order = "영업시간이 확인된 곳, 가까운 곳 순서로 안내해 드렸어요. " if found[0][0] is not None else ""
        # Short sentences: the first is spoken as soon as it is ready.
        return (f"{assumed}{where} {what} {len(found)}곳을 골라 봤어요. "
                + "".join(f"{say_food([f])}. " for f in found)
                + f"{order}맛에 대한 평가와 영업시간은 방문 전에 한 번 확인해 보시면 좋겠어요.")

    def _place(self, form, day, question):
        weekday = WEEKDAYS[day.weekday()]
        query, area = form.get("query", ""), form.get("area", "")
        if re.fullmatch(r".*(?:곳|데|관광지|명소|여행지|장소|구경거리)", query):
            query = ""  # "가볼 만한 곳": any well-known place
        address = dict(self.conn.execute("SELECT contentid, addr1 FROM places"))
        found = [p for p in load_places(self.conn, weekday)
                 if (squeeze(query) in squeeze(p["title"]) if query else p["featured"] or area)
                 and area in (address[p["id"]] or "")]
        if not found and query:  # a restaurant asked for by name
            found = [p for p in load_places(self.conn, weekday, food=True) if squeeze(query) in squeeze(p["title"])
                     and area in (address[p["id"]] or "")]
        if not found:
            what = " ".join(filter(None, (area, query)))
            return (f"죄송해요, {josa(what, '은는')} 아직 안내해 드리기 어려워요. "
                    "지금은 한국관광공사에 등록된 관광지, 문화시설, 음식점을 안내해 드리고 있어요. "
                    "다른 이름이 있다면 그 이름으로 한 번 더 말씀해 주시겠어요?")
        # The place itself before others that only contain its name; then well-known, then short names.
        found.sort(key=lambda p: (squeeze(p["title"]) != squeeze(query), not p["featured"], len(p["title"])))
        if len(found) == 1 or squeeze(found[0]["title"]) == squeeze(query):
            p = found[0]
            if not p["hours"]:
                return f"{p['title']}의 운영시간은 확인이 필요하겠어요. 방문 전에 전화나 홈페이지로 확인해 보시길 권해 드려요."
            if p["closed"]:
                text = f"{josa(p['title'], '은는')} {say_date(day)}에 쉬어요. 다른 날짜를 말씀해 주시면 다시 확인해 드릴게요."
            else:
                text = f"{josa(p['title'], '은는')} {say_date(day)}에 {say_hours(p)}."
            return text + (self._holiday(day) or (CHECK_FIRST if p["check"] else ""))
        is_open = [p for p in found if p["hours"] and not p["closed"]]
        if not is_open:
            return f"죄송해요, {say_date(day)}에 여는 곳은 찾지 못했어요. 다른 날짜를 말씀해 주시면 다시 찾아볼게요."
        names = ", ".join(p["title"] for p in is_open[:MAX_LISTED])
        text = (f"{say_date(day)}에 여는 곳은 {names}, 이렇게 {len(is_open)}곳이에요." if len(is_open) <= MAX_LISTED
                else f"{say_date(day)}에 여는 곳은 모두 {len(is_open)}곳이고, {names} 등이 있어요.")
        return text + self._holiday(day)

    def _holiday(self, day):
        return " 이날은 공휴일이라 운영시간이 다를 수 있어요. 방문 전에 한 번 확인해 주시면 좋겠어요." if (day.month, day.day) in FIXED_HOLIDAYS else ""

    def _plan(self, form, day, question):
        theme = form.get("theme")
        if theme == "":
            return (f"{NAME} 추천 루트는 {', '.join(self.themes)}, 이렇게 {len(self.themes)}가지예요. "
                    "마음에 드는 루트 이름을 말씀해 주시면 바로 안내해 드릴게요.")
        if theme and not form.keys() & {"date", "start_time"} and default_start(day, self.now) > itinerary.NO_LUNCH_AFTER:
            day += datetime.timedelta(days=1)  # too late today to go round
        weekday, router = day_router(self.conn, day, self.routers)
        places = load_places(self.conn, weekday)
        lat, lon, name = resolve(self.conn, form.get("origin", "대전역"))
        start = to_min(form["start_time"]) if "start_time" in form else default_start(day, self.now)
        end = to_min(form.get("end_time", "18:00"))
        if start >= end and "start_time" not in form:
            return (f"오늘은 {clock(end)}까지 둘러보실 시간이 조금 부족해요. "
                    "내일 코스로 물어봐 주시거나 끝나는 시각을 함께 말씀해 주시면 알맞게 짜 드릴게요.")
        food = load_places(self.conn, weekday, food=True)
        is_sight = lambda m: any(squeeze(m) in squeeze(p["title"]) for p in places)
        must = [itinerary.find_place(places if is_sight(m) else food, m) for m in form["must_visit"]]
        if theme:
            places = itinerary.theme_places(self.themes[theme], places, food)
            chosen, names = {p["id"] for p in places}, self.themes[theme]["names"]  # lunch is somewhere else
            food = [f for f in food if f["id"] not in chosen and not any(n in squeeze(f["title"]) for n in names)]
        plan = itinerary.build_theme if theme else itinerary.build
        items, left_out = plan(router, [p for p in places if p["title"] != name], (lat, lon), start, end, must)
        bad = itinerary.problems(router, items, start, end)
        if bad:
            raise ValueError("the plan failed its own check: " + "; ".join(bad))
        if not items:
            return (f"죄송해요, {say_date(day)} {clock(start)}부터 {clock(end)} 사이에는 다녀오실 만한 곳을 찾지 못했어요. "
                    "시간을 조금 더 넉넉히 말씀해 주시면 다시 찾아볼게요.")
        out = [f"{NAME} 추천 루트, {theme}!"] if theme else []
        out += [f"{say_date(day)}, {name}에서 {clock(start)}에 출발하는 코스를 안내해 드릴게요."]
        for it in items:
            if it["kind"] == "lunch":
                near = itinerary.food_near(food, it["at"], it["begin"], it["leave"])[:2]
                out.append(f"{clock(it['begin'])}부터 {clock(it['leave'])}까지 근처에서 점심을 드세요."
                           + (f" 가까운 음식점으로 {josa(say_food(near), '을를')} 추천해 드려요." if near else ""))
            elif it["kind"] == "visit":
                title = it["place"]["title"]
                out.append(f"{say_trip(router, it['total'], it['legs'])} 이동해서 {clock(it['begin'])}부터 {clock(it['leave'])}까지 "
                           + (f"{title}에 들러 보세요." if "shop" in it["place"] else f"{josa(title, '을를')} 둘러보세요."))
            else:
                out.append(f"{say_trip(router, it['total'], it['legs'])} 이동하면 "
                           f"{clock(it['arrive'])}에 {josa(name, '로')} 돌아와요.")
        out += [f"아쉽지만 {josa(p['title'], '은는')} {LEFT_OUT[why]} 이번 코스에 넣지 못했어요." for p, why in left_out]
        unsure = [it["place"]["title"] for it in items if it["kind"] == "visit" and it["place"]["check"]]
        if unsure:
            out.append(f"{josa(', '.join(unsure), '은는')} 방문 전에 운영시간을 한 번 더 확인해 주시면 좋겠어요.")
        missing = [w for k, w in (("origin", "출발지"), ("date", "날짜"), ("start_time", "출발 시각"),
                                  ("end_time", "도착 시각")) if k not in form]
        if missing:
            out.append(f"{josa(', '.join(missing), '은는')} 따로 말씀하지 않으셔서 제가 정했어요. "
                       "원하시는 대로 질문에 함께 말씀해 주시면 다시 짜 드릴게요.")
        return " ".join(out) + self._holiday(day)

    def describe_themes(self):
        """What each themed route can choose from today, and the names that are not in the data."""
        weekday, lines = WEEKDAYS[self.today.weekday()], []
        sights, food = load_places(self.conn, weekday), load_places(self.conn, weekday, food=True)
        for name, theme in self.themes.items():
            found = itinerary.theme_places(theme, sights, food)
            usable = [p for p in found if p["hours"]]
            titles = [squeeze(p["title"]) for p in sights + food]
            lines += [f"[{name}] {len(usable)} usable",
                      *(f"  {p['title']}: {say_hours(p)}" + (f" ({p['menu']})" if p["menu"] else "") for p in usable),
                      "  hours not readable: " + (", ".join(p["title"] for p in found if not p["hours"]) or "none"),
                      "  not in the data: " + (", ".join(n for n in theme["names"] if not any(n in t for t in titles)) or "none")]
        return "\n".join(lines)

    def describe_stats(self):
        s = self.stats
        return (f"[{s['seconds']:.1f} s, of which the model {s['understand']:.1f} s]\n"
                f"[understood] {json.dumps(s['form'], ensure_ascii=False, default=str)}"
                + (f"\n[error] {s['error']}" if "error" in s else ""))


def main():
    sys.stdout.reconfigure(errors="replace")  # Windows pipes use cp949, which lacks some characters
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("question", nargs="?", help="ask one question; leave out to chat")
    ap.add_argument("--db", default="data/places.db")
    ap.add_argument("--url", default=URL, help="where llama-server listens")
    ap.add_argument("--themes", action="store_true", help="show which places the themed routes can use")
    args = ap.parse_args()
    if not os.path.exists(args.db):
        sys.exit(f"{args.db} not found; run the sync scripts first (docs/handoff.ko.md).")
    assistant = LocalAssistant(sqlite3.connect(args.db), args.url)
    if args.themes:
        return print(assistant.describe_themes())
    while True:
        try:
            question = args.question or input("\n질문> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not question:
            break
        try:
            print(assistant.ask(question))
            print(assistant.describe_stats())
        except requests.ConnectionError:
            sys.exit(f"No model server at {args.url}. Start llama-server first (see the top of this file).")
        except (requests.RequestException, ValueError, KeyError) as e:  # still loading, or a cut-off form
            print(f"The model did not answer properly ({type(e).__name__}); try again in a moment.")
        if args.question:
            break


if __name__ == "__main__":
    main()
