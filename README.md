# Daejeon Voice Travel

[한국어](README.ko.md)

A voice-first AI travel assistant for Daejeon, South Korea. Ask out loud, for example "Plan a day trip around Daejeon by bus, starting at Daejeon Station at 10 a.m.", and get back an itinerary that links attractions to real public-transit stops.

Status: planning. Target: a working MVP in two weeks.

## MVP scope

- **Input:** speech (Korean) or text.
- **Output:** one to three day-trip itineraries, each with attractions in visiting order, nearest bus stops or subway stations, rough travel times, and opening hours. The answer is shown as text and read aloud.
- **Area:** Daejeon only. Day trips first; overnight trips after the MVP.

Out of scope for the MVP: booking, payments, user accounts, real-time traffic.

## Data sources

All from [data.go.kr](https://www.data.go.kr). Each needs a free service key, issued after an online application.

| Data | Provider | Cost | Dev quota (calls/day) |
|---|---|---|---|
| Korean tourism information (TourAPI) | Korea Tourism Organization | Free | 1,000 |
| Bus arrival information (TAGO) | Ministry of Land, Infrastructure and Transport | Free | 10,000 |
| Bus stop lookup | Daejeon Metropolitan City | Free | 10,000 |
| Bus route lookup | Daejeon Metropolitan City | Free | 10,000 |

Checked on the data.go.kr detail pages on 2026-12-11. Terms can change; check each page before relying on it.

## Open questions

- **Transit routing.** The public APIs give stops, routes and arrivals, not door-to-door transfer paths. Options: a commercial routing API, or an approximate stop graph built from the route data.
- **Speech stack.** Speech-to-text and text-to-speech, hosted or local, chosen by latency and cost.
- **LLM.** Which model plans the route and writes the answer.

## How we will know it works

- **Route feasibility:** 20 itineraries checked by hand. Every stop must exist, every leg must be reachable by the stated transit, and the plan must fit the venues' opening hours.
- **Voice latency:** time from the end of speech to the first audio of the answer, measured over a fixed set of prompts.

## Setup

Put the data.go.kr service key in a local `.env` file, which is git-ignored. Never commit it:

```
DATA_GO_KR_SERVICE_KEY=...
```
