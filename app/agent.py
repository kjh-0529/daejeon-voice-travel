"""Text travel assistant: Claude picks places and words the answer, our code does the facts.

Claude gets three tools (search_places, get_route, plan_day) over data/places.db and is told
to take every stop, route, time and fare from them. After each answer the numbers in it are
checked against the tool results; an answer with an unknown number is rewritten once, and
if one remains it is named under the answer. The check knows whether a number was in the
results, not whether it is used for the right thing.

The loop runs here, on the Messages API, because the tools and the database are local.
Needs ANTHROPIC_API_KEY in .env (see docs/handoff.ko.md).

Usage (from the repository root):
    python app/agent.py                                  # chat; empty line to quit
    python app/agent.py "내일 10시에 대전역에서 출발하는 하루 코스 짜줘"
"""
import argparse
import datetime
import json
import os
import re
import sqlite3
import sys
import time

import anthropic
from anthropic import beta_tool
from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(__file__))
import itinerary  # noqa: E402
from itinerary import WEEKDAYS, hhmm, load_places, to_min  # noqa: E402
from router import Router, describe_taxi, resolve, taxi_estimate  # noqa: E402

MODEL = "claude-opus-5-6"
EFFORT = "low"          # a spoken answer should come quickly; compare levels in the evaluation
PRICE = {"claude-opus-5-6": (4.00, 20.00), "claude-haiku-5-5": (0.10, 0.50)}  # $ per 1M tokens in, out
MAX_STEPS = 8           # model calls per question
MAX_RESULTS = 12
KST = datetime.timezone(datetime.timedelta(hours=9))  # the server's clock may be UTC

SYSTEM = """You are a travel assistant for Daejeon, Korea. Your answers are read aloud to a \
traveller, so reply in natural spoken Korean, in a few short sentences, without markdown, \
lists, symbols or URLs.

Every place, stop, bus or subway line, time, distance, opening hour and fare you mention comes \
from a tool result in this conversation. If the tools don't have it, say you don't know. Copy \
numbers as digits exactly as the tools give them, and don't add, convert or round them: \
say "13시 30분" for 13:30 and "4,800원" for 4,800 won.

Travel times are estimates without live traffic or a timetable, so say "약" with them. When a \
place is marked CHECK OPENING HOURS, tell the traveller to check its hours before going. \
Public holidays are not checked; mention that if the date is one.

For a day plan, give each place with its start time and how to get there, then when they are \
back. Leave out stop-by-stop detail and taxi fares unless asked. If the traveller leaves out \
the date, start point or hours, assume today, 대전역 and 10:00 to 18:00, and say so. \
Ask only when you can't go on without the answer."""

RETRY = """[자동 검사] 방금 답변의 다음 숫자가 도구 결과에 없습니다: {numbers}. 도구 결과에 있는 숫자만 \
써서 답변을 다시 말해 주세요. 이 검사는 언급하지 마세요."""

_NUMBER = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")
_COUNT = re.compile(r"(?<![\d,.])[1-9]\s*(?:곳|군데|가지|번째|개|명|분이서)")  # "4곳", "2번째"


def numbers(text):
    return {n.replace(",", "").lstrip("0") or "0" for n in _NUMBER.findall(text)}


def known_numbers(text):
    """Numbers in a tool result, plus the 12-hour form of its times (13:30 → 1, 30)."""
    out = numbers(text)
    for h in re.findall(r"\b(\d{2}):\d{2}\b", text):
        out.add(str(int(h) % 12 or 12))
    return out


def unsupported(reply, known):
    return sorted(numbers(_COUNT.sub(" ", reply)) - known, key=float)


class Assistant:
    """One conversation. ask() returns the answer; .stats describes the last question."""

    def __init__(self, conn, client=None, model=MODEL, today=None):
        self.conn, self.model = conn, model
        self.client = client or anthropic.Anthropic()
        self.today = today or datetime.datetime.now(KST).date()
        self.messages, self.known, self.routers, self.stats = [], set(), {}, {}
        self.tools = [beta_tool(f) for f in (self.search_places, self.get_route, self.plan_day)]

    def _day(self, date):
        """(weekday, router for that kind of day) for an ISO date."""
        weekday = WEEKDAYS[datetime.date.fromisoformat(date).weekday()]
        kind = weekday if weekday in ("sat", "sun") else "weekday"
        if kind not in self.routers:
            self.routers[kind] = Router(self.conn, kind)
        return weekday, self.routers[kind]

    def search_places(self, query: str, date: str) -> str:
        """Find attractions and museums in Daejeon by name or district, with their opening hours.
        Use it to find the exact name of a place, or what there is of a kind.

        Args:
            query: One word that appears in the place's Korean name or address, such as 미술관,
                수목원 or 유성구. Empty for a list of well-known places.
            date: The day of the visit, YYYY-MM-DD.
        """
        q, found = query.replace(" ", ""), []
        weekday, _ = self._day(date)
        address = dict(self.conn.execute("SELECT contentid, addr1 FROM places"))
        for p in load_places(self.conn, weekday):
            addr = address[p["id"]] or ""
            if (q in (p["title"] + "|" + addr).replace(" ", "")) if q else p["featured"]:
                hours = "~".join(map(hhmm, p["hours"])) if p["hours"] else "unknown"
                found.append((not p["featured"], len(p["title"]), {
                    "name": p["title"], "address": addr, "hours": hours, "closed_that_day": p["closed"],
                    **({"CHECK OPENING HOURS": p["raw"] or "none given"} if p["check"] else {})}))
        found.sort(key=lambda f: f[:2])
        return json.dumps({"total": len(found), "places": [f[2] for f in found[:MAX_RESULTS]]},
                          ensure_ascii=False)

    def get_route(self, origin: str, destination: str, date: str) -> str:
        """Get from one point to another by bus, subway and walking, with a taxi estimate.

        Args:
            origin: A place name from search_places, a subway station such as 대전역, or a bus stop name.
            destination: Same as origin.
            date: The day of travel, YYYY-MM-DD.
        """
        _, router = self._day(date)
        a, b = resolve(self.conn, origin), resolve(self.conn, destination)
        total, legs = router.route(a[:2], b[:2])
        return (f"{a[2]} → {b[2]}\n{router.describe(total, legs)}\n"
                + describe_taxi(taxi_estimate(a[:2], b[:2])))

    def plan_day(self, start_place: str, date: str, start_time: str = "10:00",
                 end_time: str = "18:00", must_visit: list[str] | None = None) -> str:
        """Plan one day of up to four places with lunch, from the start point and back to it.
        Checks opening hours and travel times, and fills free time with well-known places.

        Args:
            start_place: Where the day starts and ends: a place, a subway station such as 대전역, or a bus stop.
            date: The day of the trip, YYYY-MM-DD.
            start_time: When to set off, HH:MM in 24-hour time.
            end_time: When to be back at the start, HH:MM in 24-hour time.
            must_visit: Names of the places the traveller asked for, as given by search_places.
        """
        weekday, router = self._day(date)
        places = load_places(self.conn, weekday)
        lat, lon, name = resolve(self.conn, start_place)
        start, end = to_min(start_time), to_min(end_time)
        must = [itinerary.find_place(places, m) for m in must_visit or []]
        items, left_out = itinerary.build(router, [p for p in places if p["title"] != name],
                                          (lat, lon), start, end, must)
        bad = itinerary.problems(router, items, start, end)
        if bad:
            raise ValueError("the plan failed its own check: " + "; ".join(bad))
        return f"{date} ({weekday}) from {name}\n" + itinerary.describe(router, items, left_out)

    def _run(self, block):
        tool = next((t for t in self.tools if t.name == block.name), None)
        self.stats["tools"].append(f"{block.name}({json.dumps(block.input, ensure_ascii=False)})")
        try:
            if not tool:
                raise ValueError(f"no tool named {block.name}")
            text = tool.call(block.input)
            # Dates and times it asked for are fine to repeat once the tool accepted them.
            self.known |= known_numbers(text) | known_numbers(json.dumps(block.input, ensure_ascii=False))
            return {"type": "tool_result", "tool_use_id": block.id, "content": text}
        except ValueError as e:  # a wrong name, date or time: Claude can correct it
            return {"type": "tool_result", "tool_use_id": block.id, "content": f"Error: {e}", "is_error": True}

    def _reply(self):
        """Call Claude until it answers, running the tools it asks for."""
        # If a safety check declines by mistake, another Claude model answers instead.
        # Haiku has no such fallback.
        fallback = {} if "haiku" in self.model else {
            "betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        for _ in range(MAX_STEPS):
            r = self.client.beta.messages.create(
                model=self.model, max_tokens=16000, tools=self.tools, messages=self.messages,
                system=f"{SYSTEM}\n\nToday is {self.today} ({WEEKDAYS[self.today.weekday()]}).",
                output_config={"effort": EFFORT}, cache_control={"type": "ephemeral"}, **fallback)
            u = r.usage
            self.stats["calls"] += 1
            self.stats["in"] += u.input_tokens + (u.cache_read_input_tokens or 0)
            self.stats["cache_write"] += u.cache_creation_input_tokens or 0
            self.stats["out"] += u.output_tokens
            if r.stop_reason not in ("tool_use", "end_turn"):
                raise RuntimeError(f"no complete answer ({r.stop_reason})")
            self.messages.append({"role": "assistant", "content": r.content})
            if r.stop_reason == "end_turn":
                return "".join(b.text for b in r.content if b.type == "text").strip()
            self.messages.append({"role": "user", "content": [
                self._run(b) for b in r.content if b.type == "tool_use"]})
        raise RuntimeError(f"no answer after {MAX_STEPS} steps")

    def ask(self, question):
        kept, known, began = len(self.messages), set(self.known), time.time()
        self.stats = {"calls": 0, "in": 0, "cache_write": 0, "out": 0, "tools": [], "retried": []}
        tomorrow = self.today + datetime.timedelta(days=1)  # "내일" is often said back as a date
        self.known |= known_numbers(f"{question} {self.today} {tomorrow}")
        self.messages.append({"role": "user", "content": question})
        try:
            reply = self._reply()
            wrong = unsupported(reply, self.known)
            if wrong:
                self.stats["retried"] = wrong
                self.messages.append({"role": "user", "content": RETRY.format(numbers=", ".join(wrong))})
                reply = self._reply()
                wrong = unsupported(reply, self.known)
        except Exception:
            del self.messages[kept:]  # drop the unfinished turn so the next question still works
            self.known = known
            raise
        self.stats["unsupported"], self.stats["seconds"] = wrong, time.time() - began
        if wrong:
            reply += f"\n(확인되지 않은 숫자: {', '.join(wrong)})"
        return reply

    def describe_stats(self):
        s, (p_in, p_out) = self.stats, PRICE.get(self.model, (0, 0))
        # Upper bound: cache reads are counted at the full input price.
        cost = (s["in"] * p_in + s["cache_write"] * p_in * 1.25 + s["out"] * p_out) / 1e6
        return (f"[{s['seconds']:.1f} s, {s['calls']} model calls, {s['in'] + s['cache_write']:,} tokens in, "
                f"{s['out']:,} out, at most ${cost:.3f}]"
                + "".join(f"\n[tool] {t}" for t in s["tools"])
                + (f"\n[rewritten because of: {', '.join(s['retried'])}]" if s["retried"] else ""))


def main():
    sys.stdout.reconfigure(errors="replace")  # Windows pipes use cp949, which lacks some characters
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("question", nargs="?", help="ask one question; leave out to chat")
    ap.add_argument("--db", default="data/places.db")
    ap.add_argument("--model", default=MODEL)
    args = ap.parse_args()
    if not os.path.exists(args.db):
        sys.exit(f"{args.db} not found; run the sync scripts first (docs/handoff.ko.md).")
    load_dotenv()
    assistant = Assistant(sqlite3.connect(args.db), model=args.model)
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
        except TypeError as e:  # the SDK's error when there is no credential at all
            if "authentication" not in str(e):
                raise
            sys.exit("ANTHROPIC_API_KEY is missing. Put it in .env.")
        except anthropic.AuthenticationError:
            sys.exit("The API key was refused. Check ANTHROPIC_API_KEY in .env.")
        except anthropic.RateLimitError:
            print("Too many requests; wait a minute and ask again.")
        except anthropic.APIStatusError as e:  # includes an empty credit balance
            print(f"API error {e.status_code}: {e.message}")
        except anthropic.APIConnectionError:
            print("Could not reach the API; check the network.")
        except RuntimeError as e:
            print(f"Sorry, {e}.")
        if args.question:
            break


if __name__ == "__main__":
    main()
