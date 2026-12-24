# Two-week schedule

[한국어](schedule.ko.md)

Draft over 10 weekdays: 2026-12-11 (Fri) to 2026-12-24 (Thu). Status is updated at the end of each day.

- Status: ✅ done · 🔄 in progress · ⬜ planned · ⚠️ blocked
- Owner: **Me** = the person (runs things on the server, applies for keys, checks by hand), **C** = Claude (docs, analysis), **Both** = explained, then decided together
- Code tasks marked **C** follow the code workflow in [plan.md](plan.md): Claude explains the feature, the person implements it first, Claude reviews, fixes and hardens it

## Overall progress

| Week | Goal | Progress |
|---|---|---|
| Week 1 (12/11–12/18) | Environment, measurements, attraction data | Days 1–3 done, except 2 hand checks on Day 3; server LLM run moved to AWS |
| Week 2 (12/21–12/24) | Transit, router, LLM, voice, demo (re-planned 12/21) | Day 4 in progress |

## Daily plan

### Day 1 — Fri 12/11: topic and environment
| Task | Owner | Done when | Status |
|---|---|---|---|
| Topic and key decisions (routing, speech, CPU, mobile web) | Both | Recorded in `docs/plan.md` | ✅ |
| Repository, plan and research docs | C | Pushed to GitHub | ✅ |
| Personal server account, project folder, Python 3.11 + `.venv` | Me | `python --version` shows 3.11 | ✅ |
| Whisper benchmark script | C | Runs end to end here | ✅ |
| Make the repo public, or choose another way to get it onto the server | Me | Script available on the server | ✅ |

### Day 2 — Mon 12/14: measure on the server, choose the LLM
| Task | Owner | Done when | Status |
|---|---|---|---|
| Run the Whisper small and turbo benchmark on the server | Me | Result CSV and summary | ✅ |
| LLM benchmark script (llama.cpp, Qwen3-4B 4-bit) | C | Script pushed | ✅ |
| Build llama.cpp on the server and run the LLM benchmark | Me | Tokens per second | ⚠️ Server down; moves to AWS (decision 13) |
| Read the results; choose the STT model and the LLM | Both | Decisions 12 and 14 in the plan | 🔄 STT: small (decision 12) |
| Apply for data.go.kr keys (TourAPI, 3 Daejeon bus APIs, 3 subway APIs) | Me | Keys issued | ⬜ |

### Day 3 — Tue 12/15: attraction data
| Task | Owner | Done when | Status |
|---|---|---|---|
| TourAPI → local database (SQLite) sync script | C | Daejeon attractions, cultural sites and festivals stored | ✅ `sync/tourapi_sync.py` (Claude draft, delay exception): 131 attractions, 53 cultural sites; region 30 confirmed |
| Run the sync; check counts and coordinates | Me | Counts; 10 samples checked on a map | 🔄 0 missing, 0 outside Daejeon; map check pending |
| Parse opening hours and closed days (raw text kept too) | C | 20 parsed samples reviewed | 🔄 `sync/hours.py` + `sync/tourapi_hours.py` (Claude draft); offline tests pass; waiting for a run and review |

### Day 4 — Mon 12/21: transit data and stop graph (re-planned)
| Task | Owner | Done when | Status |
|---|---|---|---|
| Probe the transit APIs (real request and response format) | C | Responses seen | ✅ Bus: XML, 141 routes, 12,643 route-stop rows; subway `getTimeDist01` answers |
| Bus routes and stop sequences → SQLite (`sync/transit_sync.py`) | C | Counts stored; stop counts match `BUSSTOP_CNT` | ✅ 141 routes, 12,643 rows, 3,531 stops; 0 count mismatches, 0 missing coordinates |
| Run the sync; compare 3 routes with the official route maps | Me | Stop order matches | 🔄 Sync run ✅; map comparison of routes 511, 314, 1005 pending |
| Stop graph: ride edges (time by distance share of `RUN_TM`), wait = half the headway, walk edges ≤ 500 m | C | Node and edge counts | 🔄 `app/router.py` (Claude draft); tests pass; 0.2 s build, ~65 ms per search on a same-size test network |

### Day 5 — Tue 12/22: router and itineraries
| Task | Owner | Done when | Status |
|---|---|---|---|
| Shortest path with transfers (bus + walk), travel-time estimate labelled as an estimate | C | Route and time for A→B | 🔄 Draft in `app/router.py`; waiting for a run on real data |
| Compare 5 familiar trips with a map app | Me | Error table | 🔄 3 of 5: art museum → Daedong mural village 47 vs 47–48 min (maps use the subway); Namganjeongsa → literature museum 29 vs 24/43; CNU museum → Sangso forest failed (no stop within 700 m), fixed by widening to 1,500 m, re-run after fixes: CNU museum → Sangso forest 112 vs 107–120 min with the same buses and transfer stop; art museum → mural village 60 vs 47–48 with the maps' bus 618 and subway 정부청사 → 대동 (ours then takes bus 605 where the maps walk); Namganjeongsa → literature museum 30 vs 24/43 with Kakao's buses and transfer stop (105 → 605 at Gayang crossroads) |
| Day-trip itinerary: pick places, order visits, respect opening hours (`ok` rows only, others flagged) | C | One itinerary from a start point and time | 🔄 `app/itinerary.py` drafted by Claude: nearest first by visit start, lunch, `--must` places, self-check of all times. First real run chained four squares and parks around the station; 24 h places now count as 40 min further, and the trip back must fit the end time. Re-run: four spread-out places, back at 17:57. Uncertain hours now give their common span, marked to check (`--list-hours`). Reviewed 78: 47 read, one wrong (숲체원, its lunch break taken as opening hours), fixed. `app/featured.txt` (28 places, first draft) is now preferred and libraries and culture centres are not suggested; Re-run: modern history hall → Temiorae → aquarium → Bomunsan lookout, back at 17:57; my edit of the list pending |
| Taxi option: road distance, car time and fare estimate (fares as reported for 2026-11-01; official notice not yet checked) | C | Shown with every route | 🔄 Added to `app/router.py`; tests pass |
| Subway: adjacent-station times from `getTimeDist01` | C | Line 1 in the router | ✅ Raised from stretch (map apps use it); parameters `strstnno`/`endstnno` confirmed; `sync/subway_sync.py` + router support drafted, tests pass. First run: codes 101–122 confirmed (21 neighbour links sum to 40 min / 20.5 km, same as the end-to-end call); 7 stations had no bus stop named after them, which cut the line at 대동 → wider name matching, interpolation along the track, and the router no longer breaks at a missing station. Re-run: all 22 stations placed from exit bus stops (e.g. 대동역2번출구), no neighbour gap too wide. Art museum → mural village still picks buses (66 min); `router.py --compare`: walk + subway only is 70 min (23 min walk to the station); the maps take bus 618 to it, so `--compare` now allows buses too. Removed a double-counted 30 s stop per station. Re-run: 60 min, same bus and subway legs as the maps |

### Day 6 — Wed 12/23: LLM agent, voice and UI
| Task | Owner | Done when | Status |
|---|---|---|---|
| Choose the LLM: hosted API (no time left to measure local models; decision 14) | Both | Provider and key ready | ✅ Free local Qwen3.5-4B (decision 15) |
| LLM agent with tools (place search, router, itinerary); no invented stops or times | C | Text question → itinerary answer; every number matches the router | 🔄 `app/local_agent.py`: 30/30 questions understood on my PC too, about 3 s each; three answers on real data correct |
| STT Whisper small + TTS MeloTTS (decision 16) | C | Spoken question → spoken answer | 🔄 `app/stt.py`, `app/tts.py` work here; run on my PC pending |
| Gradio push-to-talk page | C | Works in a browser | 🔄 `app/voice_app.py` passes a browser test here; runs on my PC; the start of an answer sometimes went missing (probably the player; not reproduced here) → Gradio's player replaced by our own; everything is heard on my PC (2026-12-23). New page design (`app/voice_app.css`, checked down to 320 px wide), to confirm on my PC |
| Restaurants: collection, lunch in the plan, "food near X" (decision 17) | C + Me | Real restaurants in the answers | 🔄 352 restaurants collected; answers use them. Found on real data: kitchen breaks ("준비시간 15:00~17:00") were read as the opening hours, so those restaurants were skipped at lunch. Fixed; rerun pending |
| Start the AWS instance (g4dn if the GPU quota is approved, else c7i) after the budget alert | Me | App reachable | ➡️ After the demo: the demo runs on my PC (decision 18) |

### Day 7 — Thu 12/24: demo
| Task | Owner | Done when | Status |
|---|---|---|---|
| HTTPS for the phone microphone | Both | Voice question from a phone works | ✅ The bakery tour question answered with sound on a real phone through `--share` (2026-12-23) |
| Evaluate 10 questions; measure latency | Both | Evaluation table and latency numbers | 🔄 Table in `docs/demo.md`; the page now shows the time to first sound. Typed on my PC: 10/10 understood, 6 answers verified, 4 to check outside; spoken run pending |
| README: results, limits, how to run | C | English and Korean docs updated | 🔄 How it works, limits, setup written; evaluation results to add |
| Demo rehearsal | Me | 3 scenarios succeed | ✅ Voice, phone and Wi-Fi off all checked (2026-12-24) |

**Cut to keep 12/24 (can return later):** live bus arrivals, weather, festivals, subway transfers, evaluation reduced from 20 to 10 questions.

## Risks

- **Company server down (from 12/17, two weeks):** measurements and the demo move to AWS Sydney (decision 13). GPU quota request pending; CPU fallback available. Budget alert and spend limit first.
- **Schedule:** about four days behind (12/21 is planned Day 7; work is starting Day 3). Re-planned on 12/21 to keep 12/24: days 4–7 below, with the cuts listed.
- **CPU speed:** Whisper is measured: turbo is too slow, small is used (decision 12). MeloTTS needs about 0.4 s per second of speech on 4 vCPUs. Using all 60 cores made inference slower; run within one socket.
- **Disk:** 18 GB free on `/home`. MeloTTS needs PyTorch, which can take several more GB.
- **HTTPS on the company network:** depends on company policy for certificates. Fallback: demo from a laptop browser.
- **Key approval:** most are auto-approved; a delay pushes Day 3.
