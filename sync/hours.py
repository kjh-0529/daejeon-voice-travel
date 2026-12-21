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
