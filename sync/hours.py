"""Read opening hours and closed days out of TourAPI's free-text fields.

The text is written by people ("09:00~18:00 (입장마감 17:00)", "매주 월요일, 1월 1일"),
so the parser only fills a value when it is sure, and marks everything else for
a human to check. A wrong opening time is worse than a missing one.
"""
import html
import re

WEEKDAYS = {"월": "mon", "화": "tue", "수": "wed", "목": "thu", "금": "fri", "토": "sat", "일": "sun"}
_TIME = r"(\d{1,2})\s*(?::|시)\s*(\d{2})?\s*분?"
_RANGE = re.compile(_TIME + r"\s*[~\-–]\s*" + _TIME)
# A run of weekday letters ending in 요일, e.g. "월요일", "월·화요일", "월, 화요일".
# Requiring 요일 keeps "1월 1일" (a date) out.
_WEEKDAY_RUN = re.compile(r"([월화수목금토일](?:\s*[,·/및]\s*[월화수목금토일])*)\s*요일")
_WEEKDAY_RANGE = re.compile(r"([월화수목금토일])(?:요일)?\s*[~\-–]\s*([월화수목금토일])요일")
# Words that mean the closed days depend on dates or holidays: keep, but flag.
_CONDITIONAL = ("공휴일", "경우", "명절", "설날", "설 ", "추석", "격주", "둘째", "넷째", "첫째", "셋째")
_NO_CLOSURE = ("연중무휴", "휴무 없음", "휴무없음", "없음", "무휴")
_ALWAYS_OPEN = ("24시간", "상시", "연중 개방", "상시개방")


def clean(text):
    """Strip the HTML tags and entities TourAPI puts in its text fields."""
    if not text:
        return ""
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text).strip()


def _hhmm(h, m):
    h, m = int(h), int(m or 0)
    if not (0 <= h <= 24 and 0 <= m < 60):
        return None
    return f"{h:02d}:{m:02d}"


def parse_usetime(text):
    """Return (open, close, ok). ok is False when the text has several different ranges
    (seasons, weekdays vs weekends) or none, so a person should look."""
    t = clean(text)
    if not t:
        return None, None, False
    ranges = []
    for h1, m1, h2, m2 in _RANGE.findall(t):
        a, b = _hhmm(h1, m1), _hhmm(h2, m2)
        if a and b:
            ranges.append((a, b))
    if not ranges:
        if any(w in t for w in _ALWAYS_OPEN):
            return "00:00", "24:00", True
        return None, None, False
    first = ranges[0]
    return first[0], first[1], all(r == first for r in ranges)


def parse_restdate(text):
    """Return (closed_weekdays, ok); closed_weekdays is like "mon" or "mon,tue", "" for none."""
    t = clean(text)
    if not t:
        return None, False
    days = []
    order = list(WEEKDAYS)
    # A range such as "월요일~금요일" means every day in between, not just both ends.
    for a, b in _WEEKDAY_RANGE.findall(t):
        i, j = order.index(a), order.index(b)
        for ch in (order[i:j + 1] if i <= j else order[i:] + order[:j + 1]):
            if WEEKDAYS[ch] not in days:
                days.append(WEEKDAYS[ch])
    for run in _WEEKDAY_RUN.findall(t):
        for ch in re.findall(r"[월화수목금토일]", run):
            if WEEKDAYS[ch] not in days:
                days.append(WEEKDAYS[ch])
    conditional = any(w in t for w in _CONDITIONAL)
    if not days:
        if any(w in t for w in _NO_CLOSURE):
            return "", not conditional
        return None, False
    return ",".join(days), not conditional


def parse_hours(usetime, restdate):
    """Combine both fields into one row; status is ok, partial or unparsed."""
    open_t, close_t, time_ok = parse_usetime(usetime)
    closed, closed_ok = parse_restdate(restdate)
    if time_ok and closed_ok:
        status = "ok"
    elif open_t or closed is not None:
        status = "partial"
    else:
        status = "unparsed"
    return {"open_time": open_t, "close_time": close_t, "closed_weekdays": closed,
            "parse_status": status}


# Closures that only matter on public holidays, which the itinerary does not check.
_HOLIDAY = re.compile(r"1월\s*1일|신정|구정|설날|설|추석|명절|(?:법정|국정|임시|정부지정\s*임시)?\s*공휴일|성탄절|크리스마스|근로자의\s*날|(?:창립|개교)기념일(?:\s*\([^)]*\))?|연휴(?:\s*\d일)?|당일|전날|다음\s*날"
                      r"|연중\s*무휴|휴무|휴관|휴원|매년|및|과|와|각")
# Closed for part of the year or on dates: not safe to guess from.
_DATED = re.compile(r"\d+\s*월|\d+\s*일|말일|[동하]절기|[동하]계|겨울|여름|임시|기간|공사|폐쇄|폐관")
_CLOSURE_LINE = re.compile(r"[^\n/※]*(?:휴관|휴무|휴장|휴원|미운영)[^\n/※]*")
_MON_TO_FRI = re.compile(r"평일|[월화](?:요일)?\s*[~\-–]\s*금")
_WEEKEND = re.compile(r"주말|토|일요일|매일|연중")


# "평일 준비시간 15:00~17:00, 14:30~17:00": closed in between, usually kitchens.
_BREAK = re.compile(r"(?:(?:평일|주말|매일)\s*)?(?:준비\s*시간|휴게\s*시간|브레이크\s*타임|break\s*time)\s*[:(]?\s*"
                    + _RANGE.pattern + r"(?:\s*[,/]\s*" + _RANGE.pattern + ")*", re.I)
_LAST_ORDER = re.compile(r"(?:점심|저녁)?\s*(?:마지막\s*주문|라스트\s*오더)")


def split_breaks(usetime):
    """(the text without its breaks, [(from, to)]). Breaks said to hold on some days count for all."""
    text = clean(usetime)
    breaks = [(_hhmm(h1, m1), _hhmm(h2, m2)) for found in _BREAK.finditer(text)
              for h1, m1, h2, m2 in _RANGE.findall(found[0])]
    return _BREAK.sub("", text), breaks


def weekdays_only(usetime):
    """True when the hours are given for weekdays and nothing is said about the weekend."""
    t = clean(usetime)
    return bool(_MON_TO_FRI.search(t)) and not _WEEKEND.search(t)


def safe_hours(usetime, restdate):
    """For text that parse_hours is unsure about: (open, close, closed_weekdays) that hold in
    every season and on every listed day, or None. All time ranges must agree on a common
    span ("3월~10월 10:00~19:00, 11월~2월 10:00~18:00" → 10:00–18:00), a weekday closed only
    on some weeks counts as closed, and any closure tied to dates or seasons gives None.
    Breaks are left out (see split_breaks). Public holidays are ignored, so the result still needs a person's check."""
    (use, breaks), rest = split_breaks(usetime), clean(restdate)
    if any(not a or not b or b <= a for a, b in breaks):
        return None
    if not rest or "오후" in use or re.search(r"\bPM\b", use, re.I):
        return None  # no word on closures, or a 12-hour clock
    if re.search(r"휴게|점심|브레이크|준비", _LAST_ORDER.sub("", use)):
        return None  # a break in another wording; the common span would be the break itself
    closures = "\n".join(_CLOSURE_LINE.findall(use))
    for text in (rest, closures):
        if _DATED.search(_HOLIDAY.sub("", text)):
            return None
    closed, _ = parse_restdate(rest + "\n" + closures)
    if closed is None:
        # No weekday named: fine only if nothing but holidays is mentioned.
        if re.search(r"\w", _HOLIDAY.sub("", (rest + closures).replace("매주", "").replace("주말", ""))):
            return None
        closed = ""
    spans = [(_hhmm(h1, m1), _hhmm(h2, m2)) for h1, m1, h2, m2 in _RANGE.findall(use)]
    if not spans:
        if not any(w in use for w in _ALWAYS_OPEN):
            return None
        spans = [("00:00", "24:00")]
    if any(not a or not b or b <= a for a, b in spans):
        return None  # unreadable, or past midnight
    if len(spans) == 1 and "주말" in use and "평일" not in use:
        return None  # may be the weekend's hours only
    start, end = max(a for a, _ in spans), min(b for _, b in spans)
    if end <= start:
        return None
    days = set(closed.split(",")) - {""}
    if weekdays_only(use) or "주말" in rest:
        days |= {"sat", "sun"}
    return start, end, ",".join(d for d in WEEKDAYS.values() if d in days)
