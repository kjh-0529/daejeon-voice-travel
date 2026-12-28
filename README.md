# Daejeon Voice Travel

[한국어](README.ko.md)

"대쩌니" (Daejjeoni), a voice-first AI travel assistant for Daejeon, South Korea. Ask out loud, for example "Plan a day trip around Daejeon by bus, starting at Daejeon Station at 10 a.m.", and get back an itinerary that links attractions to real public-transit stops.

Status: working prototype, demo on 2026-12-24. Speech, the language model and routing all run on one PC; no paid API is needed.

## MVP scope

- **Input:** speech (Korean) or text.
- **Output:** shown as text and read aloud:
  - a day trip: places in visiting order, bus and subway legs, restaurants for lunch, and the time back at the start
  - themed routes: bakeries, sights, science, the old town (edit [app/themes.txt](app/themes.txt))
  - directions between two places by bus, subway and taxi (estimated fare)
  - opening hours of a place, and restaurants near a place or in a district
- **Area:** Daejeon only. Day trips first; overnight trips after the MVP.

Out of scope for the MVP: booking, payments, user accounts, real-time traffic.

## How it works

```
speech → Whisper small → question → Qwen3.5-4B fills in a form → Python code → answer text → MeloTTS → speech
                                                                  ├ places, hours: SQLite (TourAPI)
                                                                  └ routes, itinerary: router.py, itinerary.py
```

The language model only turns the question into a small form (what is asked, from where, to where, when). Places, stops, times and fares come from the database and from code, so the model cannot make them up.

## Results so far

Measured on 2026-12-23 on a Windows PC, with ten typed questions ([docs/demo.md](docs/demo.md)):

- All ten questions were understood. Six answers are fully checked and right; the other four still need a check against map apps or the venue.
- Time to the first sound of the answer: median 5.0 s, slowest 7.8 s (a day trip). Speech recognition comes on top and is not measured yet.

## Limits

- **Timetables:** waiting and riding times are estimates from bus headways and distances; there are no live arrivals. One route compared: 60 minutes here, 48 in Naver Map, 47 in KakaoMap.
- **Opening hours** are read from free text. When the text is unclear, the answer says to check first. Lunar and substitute holidays are not known.
- **Restaurants** come only from the Korea Tourism Organization's list (352 in Daejeon on 2026-12-23), which has no ratings; the suggestions are the nearest ones, not the best ones.
- **Conversation:** each question stands alone; it does not remember the previous one.

## Data sources

All from [data.go.kr](https://www.data.go.kr). Each needs a free service key, issued after an online application.

| Data | Provider | Cost | Dev quota (calls/day) |
|---|---|---|---|
| Korean tourism information (TourAPI) | Korea Tourism Organization | Free | 1,000 |
| Bus route lookup | Daejeon Metropolitan City | Free | 10,000 |
| Subway times between stations | Daejeon Transportation Corporation | Free | see the detail page |

Checked on the data.go.kr detail pages on 2026-12-11. Terms can change; check each page before relying on it.

## Plan and decisions

Decisions so far, the architecture, the runtime environment and next steps are in [docs/plan.md](docs/plan.md). Background research on data, routing, speech and models is in [docs/research.md](docs/research.md). The daily two-week schedule is in [docs/schedule.md](docs/schedule.md), and the demo steps and the evaluation table in [docs/demo.md](docs/demo.md).

## How we will know it works

- **Route feasibility:** 20 itineraries checked by hand. Every stop must exist, every leg must be reachable by the stated transit, and the plan must fit the venues' opening hours.
- **Voice latency:** time from the end of speech to the first audio of the answer, measured over a fixed set of prompts.

## Setup

Put the data.go.kr service key in a local `.env` file, which is git-ignored. Never commit it:

```
DATA_GO_KR_KEY=...
```

```bash
# 1. packages (Python with uv; llama-server comes from llama.cpp)
uv pip install -r sync/requirements.txt -r app/requirements.txt
uv pip install --no-deps git+https://github.com/myshell-ai/MeloTTS@209145371cff8fc3bd60d7be902ea69cbdb7965a

# 2. data, once: download the file as of 2026-12-23 (no API key needed)
mkdir -p data
curl -fL -o data/places.db https://github.com/kjh-0529/daejeon-voice-travel/releases/download/data-2026-12-23/places.db
#    or fetch it fresh (needs the key, about 540 calls to TourAPI in all)
python sync/tourapi_sync.py
python sync/tourapi_hours.py
python sync/transit_sync.py
python sync/subway_sync.py

# 3. the model, in its own terminal
llama-server -hf ggml-org/Qwen3.5-4B-GGUF:Q4_K_M --no-mmproj -c 4096 -np 1 --port 8080

# 4. the page, then open http://127.0.0.1:7860
python app/voice_app.py
```
