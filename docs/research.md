# Research: data, routing, speech and models

Everything needed to decide the architecture, collected on 2026-12-11. Facts about public APIs come from the data.go.kr detail pages and the Swagger specs embedded in them, saved in [api-specs/](api-specs/). Items marked *unverified* come from prior knowledge and were not checked against a live source.

## 1. Public data (data.go.kr)

All APIs below are free, need one service key per API application, and are auto-approved for a development account. Quotas are per day for a development account; they can be raised by registering a use case.

### Attractions and events

| API | Base URL | Quota | Key operations |
|---|---|---|---|
| KTO Korean tourism info (TourAPI) — [spec](api-specs/spec_15101578.json) | `apis.data.go.kr/B551011/KorService2` | 1,000 | `areaBasedList2` (list by region and type), `locationBasedList2` (within a radius, max 20 km), `searchKeyword2`, `detailCommon2` (overview), `detailIntro2` (opening hours, closed days, fees, parking), `detailImage2`, `searchFestival2`, `barrierFreeList2` |
| Daejeon festivals — [spec](api-specs/spec_15006969.json) | `apis.data.go.kr/6300000/openapi2022/festv` | 10,000 | `getfestv` |
| Daejeon lodging — [spec](api-specs/spec_15001021.json) | `apis.data.go.kr/6300000/openapi2022/tourroms` | 10,000 | `gettourroms` (for overnight trips later) |
| KTO visitor counts by region — [spec](api-specs/spec_15101972.json) | `apis.data.go.kr/B551011/DataLabService` | 1,000 | daily visitor aggregates; optional, for popularity |

Notes on TourAPI:
- Version 2 (`KorService2`). Region filtering moved to legal-dong codes (`lDongRegnCd`, `lDongSignguCd`); the old `areaCode`/`cat1-3` fields are marked for removal. Daejeon's legal-dong province code should be `30` (*unverified*, confirm with `ldongCode2`).
- `contentTypeId`: 12 attraction, 14 cultural facility, 15 festival, 28 leisure sports, 32 lodging, 38 shopping, 39 restaurant.
- List results carry `mapx`/`mapy` (WGS84), address, image and `cpyrhtDivCd` (image licence type). Opening hours and closed days are free text in `detailIntro2`, so they need parsing.
- Required on every call: `MobileOS`, `MobileApp`, `_type=json`.

### Daejeon city bus

| API | Base URL | Quota | Key operations and fields |
|---|---|---|---|
| Route info — [spec](api-specs/spec_15157896.json) | `apis.data.go.kr/6300000/busRouteInfo` | 10,000 | `getRouteInfoAll`: per route `ROUTE_NO`, type, headway (`ALLO_INTERVAL`, weekday/Sat/Sun), first and last bus times, average run time `RUN_TM`. `getStaionByRouteAll` / `getStaionByRoute`: ordered stops per route with `BUSSTOP_SEQ`, `GPS_LATI`/`GPS_LONG`, cumulative distance `TOTAL_DIST` |
| Stop info — [spec](api-specs/spec_15157895.json) | `apis.data.go.kr/6300000/stationinfo` | 10,000 | `getStationByStopID`, `getStationByUid` |
| Arrivals by stop — [spec](api-specs/spec_15157920.json) | `apis.data.go.kr/6300000/arrive` | 10,000 | `getArrInfoByStopID`: per bus `ROUTE_NO`, minutes to arrival `EXTIME_MIN`, stops remaining |
| Bus positions | `apis.data.go.kr/6300000/...` | **100** | too small a quota to rely on |
| Road traffic — [spec](api-specs/spec_15157924.json) | `apis.data.go.kr/6300000/rest` | 10,000 | road link speeds only. Despite its description, the spec has **no transit routing** operation |

Also available as file downloads: Daejeon bus stop list (annual), city bus base data, boardings and alightings.

TAGO (national) offers the same kinds of bus data for every city; the Daejeon APIs above are richer for Daejeon (headways, coordinates, stop order), so TAGO is a fallback only.

### Daejeon subway (Line 1)

| API | Base URL | Quota | Key operations |
|---|---|---|---|
| Travel time, distance, fare between stations — [spec](api-specs/spec_15158794.json) | `apis.data.go.kr/B554695/TimeDistSVC` | 1,000 | `getTimeDist01` (start station, end station) |
| Timetable — [spec](api-specs/spec_15159278.json) | `apis.data.go.kr/B554695/TimeTableSVC` | 1,000 | `getAllTimeTable`, `getTimeTable` |
| Transfer info — [spec](api-specs/spec_15158428.json) | `apis.data.go.kr/B554695/TransferSVC` | 1,000 | `getTransferInfo`, `getStationTransferInfo` |

### Weather (optional)

KMA short-term forecast (`15084084`), free, 10,000/day. Useful to swap outdoor spots for indoor ones on rainy days. Its spec did not parse from the page; read the guide document before use.

### No GTFS

No GTFS feed for Daejeon was found on data.go.kr. Standard open-source trip planners (OpenTripPlanner, R5) need GTFS, so they are not usable without first converting the route data ourselves.

### Public data MCP

data.go.kr now lists "public data MCP" servers (13 at the time of checking), for example procurement and drug information. None for tourism or Daejeon transit yet. Worth re-checking; not a dependency.

## 2. Transit routing: the main design question

The public APIs give stops, routes, stop order, coordinates, headways and run times, but **no door-to-door transfer routing**. Options:

| Option | How | Pros | Cons |
|---|---|---|---|
| A. Own approximate router | Build a graph from `getStaionByRouteAll` (stop → next stop on each route), ride time ≈ `RUN_TM` × distance share, waiting ≈ half the headway, walking edges between stops within ~500 m by straight-line distance, subway from `getTimeDist01`. Search with Dijkstra or RAPTOR | Free, offline, fully explainable, no extra host | Times are estimates, not schedules; a day of work to build and check |
| B. Commercial transit API | ODsay, TMAP public-transit API (*unverified*: pricing, free tier and terms) | Real schedules and transfers | Cost, a second key, outside dependency, extra network host |
| C. LLM only | Let the model "know" the buses | None | Invents routes. Rejected |

Recommendation: **A for the MVP**, with B kept as a later swap behind the same interface. Whatever the router, the LLM never makes up stops or times; it only reads them from the router.

## 3. Speech

| Part | Candidate | Licence | Notes |
|---|---|---|---|
| Speech-to-text | `openai/whisper-large-v3-turbo` | MIT | Korean supported. Run with `faster-whisper` 1.2.1 (CTranslate2); a CT2 build exists (`deepdml/faster-whisper-large-v3-turbo-ct2`) |
| | `openai/whisper-small` | Apache-2.0 | Smaller and faster, lower accuracy; fallback for CPU |
| | Hosted STT (OpenAI, Google, Naver Clova) | paid | *unverified*: current prices and Korean quality |
| Text-to-speech | `myshell-ai/MeloTTS-Korean` | MIT | Korean-specific, light |
| | `FunAudioLLM/CosyVoice2-0.5B` | Apache-2.0 | Korean tagged, higher quality, heavier |
| | `ResembleAI/chatterbox` | MIT | Korean tagged (multilingual) |
| | `edge-tts` 7.4.2 | LGPL-3.0 | Calls Microsoft Edge's online voices; unofficial, terms unclear for a product. Demo only |
| Rejected | `coqui/XTTS-v2` | non-commercial (CPML) | licence |
| | `hexgrad/Kokoro-82M` | Apache-2.0 | no Korean |

Voice-agent frameworks that handle streaming audio, turn-taking and interruption: `pipecat-ai` 1.18.0 (BSD-2), `livekit-agents` 1.9.2 (Apache-2.0). For a two-week MVP, a plain push-to-talk flow (record → STT → LLM → TTS) is enough; a framework is worth it only if we want live, interruptible conversation.

Latency target: first audio within about 1 to 2 seconds of the user finishing speaking (*target, not measured*).

## 4. LLM

The LLM's jobs: understand the request (start point, time, interests, pace), pick candidate places, call tools (place search, router, weather), and write a short spoken answer. Tool calling and Korean quality matter most.

| Option | Candidates | Licence / cost | Notes |
|---|---|---|---|
| Hosted API | Claude, GPT and similar | paid per token | Best tool use and Korean; fastest to build |
| Open model, self-hosted | `Qwen/Qwen3-4B-Instruct-2507`, `Qwen/Qwen3-8B` | Apache-2.0 | Good tool calling; Korean not tagged on the card, needs testing |
| | `kakaocorp/kanana-1.5-8b-instruct-2505` | Apache-2.0 | Korean-focused |
| | `LGAI-EXAONE/EXAONE-4.0-1.2B` | custom licence | Korean-focused; check the licence before any public deployment |
| | `naver-hyperclovax/HyperCLOVAX-SEED-Text-Instruct-1.5B` | custom licence | Korean-focused; check the licence |

Serving an open model fast needs a GPU (`vllm` 0.35.0). The project runs on CPU (see [plan.md](plan.md)), where a small quantized model through llama.cpp is the realistic local option.

## 5. Application stack candidates

| Layer | Candidate | Version checked |
|---|---|---|
| Backend API | FastAPI | 0.167.0 |
| HTTP client for public APIs | httpx | 0.29.0 |
| Agent and tool calling | pydantic-ai, or the model vendor's SDK directly | 2.80.0 |
| Graph search | networkx (or a small custom Dijkstra/RAPTOR) | 3.7 |
| Demo UI | Gradio (has microphone input) or a small web page | 6.33.0 |
| Storage | SQLite for synced places and the transit graph | standard library |

## 6. Constraints found

- TourAPI's 1,000 calls/day quota is the tightest. Sync Daejeon places once into a local database and serve from there; do not call TourAPI per user request.
- Daejeon bus positions: 100 calls/day. Do not use.
- Opening hours are free text; parsing will be imperfect. Show the raw text next to the parsed value.
- Image reuse depends on each item's `cpyrhtDivCd`.
- All public APIs return XML by default; ask for JSON where supported.
- data.go.kr sometimes resets connections; clients need retries with backoff.
