# Two-week schedule

[한국어](schedule.ko.md)

Draft over 10 weekdays: 2026-12-11 (Fri) to 2026-12-24 (Thu). Status is updated at the end of each day.

- Status: ✅ done · 🔄 in progress · ⬜ planned · ⚠️ blocked
- Owner: **Me** = the person (runs things on the server, applies for keys, checks by hand), **C** = Claude (docs, analysis), **Both** = explained, then decided together
- Code tasks marked **C** follow the code workflow in [plan.md](plan.md): Claude explains the feature, the person implements it first, Claude reviews, fixes and hardens it

## Overall progress

| Week | Goal | Progress |
|---|---|---|
| Week 1 (12/11–12/18) | Environment and measurements, data, transit router | 1 / 6 days (Day 1 done) |
| Week 2 (12/21–12/24) | LLM, voice, web UI, evaluation, demo | 0 / 4 days |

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

### Day 4 — Wed 12/16: transit data
| Task | Owner | Done when | Status |
|---|---|---|---|
| Sync Daejeon bus routes and stops, subway station-to-station data | C | Route and stop counts stored | ⬜ |
| Build the stop graph (ride, wait and walk edges) | C | Node and edge counts | ⬜ |
| Compare 3 routes with the official route maps | Me | Stop order matches | ⬜ |

### Day 5 — Thu 12/17: transit router
| Task | Owner | Done when | Status |
|---|---|---|---|
| Shortest path with transfers, travel-time estimate | C | Route and time for A→B | ⬜ |
| Compare 10 familiar trips with a map app | Me | Error table | ⬜ |
| Find causes of error and correct | Both | Before/after comparison | ⬜ |

### Day 6 — Fri 12/18: itineraries + week 1 review
| Task | Owner | Done when | Status |
|---|---|---|---|
| Pick places, order visits, respect opening hours | C | One day-trip itinerary from a start point and time | ⬜ |
| Check 5 itineraries by hand | Me | Feasibility table | ⬜ |
| Week 1 review; adjust week 2 | Both | This table updated | ⬜ |

### Day 7 — Mon 12/21: LLM end to end, text only
| Task | Owner | Done when | Status |
|---|---|---|---|
| LLM agent with tools (place search, router, arrivals, weather) | C | Text question → itinerary answer | ⬜ |
| Check that the LLM invents no stops or times | C | Every number in the answer matches the router | ⬜ |
| Try 10 questions | Me | List of odd answers | ⬜ |

### Day 8 — Tue 12/22: voice and UI
| Task | Owner | Done when | Status |
|---|---|---|---|
| Wire STT (Whisper) and TTS (MeloTTS) | C | Spoken question → spoken answer | ⬜ |
| Measure MeloTTS speed on the server | Me | Seconds per sentence | ⬜ |
| Gradio push-to-talk UI | C | Works in a browser | ⬜ |

### Day 9 — Wed 12/23: company-network demo setup and evaluation
| Task | Owner | Done when | Status |
|---|---|---|---|
| HTTPS inside the company network (needed for the phone mic) | Both | Voice question from a phone works | ⬜ |
| Evaluate 20 itineraries; measure latency | Both | Evaluation table and latency numbers | ⬜ |
| Place-name fixes for STT (hint words, matching against place names) | C | Place-name error rate before/after | ⬜ |

### Day 10 — Thu 12/24: finish and demo
| Task | Owner | Done when | Status |
|---|---|---|---|
| Fix remaining bugs | C | Issues from the evaluation resolved | ⬜ |
| README: results, limits, how to run the demo | C | English and Korean docs updated | ⬜ |
| Demo rehearsal | Me | 3 scenarios succeed | ⬜ |

## Risks

- **Company server down (from 12/17, two weeks):** measurements and the demo move to AWS Sydney (decision 13). GPU quota request pending; CPU fallback available. Budget alert and spend limit first.
- **Schedule:** about four days behind (12/21 is planned Day 7; work is starting Day 3). Re-plan week 2 at the end of Day 3.
- **CPU speed:** Whisper is measured: turbo is too slow, small is used (decision 12). MeloTTS speed is still unknown (Day 8). Using all 60 cores made inference slower; run within one socket.
- **Disk:** 18 GB free on `/home`. MeloTTS needs PyTorch, which can take several more GB.
- **HTTPS on the company network:** depends on company policy for certificates. Fallback: demo from a laptop browser.
- **Key approval:** most are auto-approved; a delay pushes Day 3.
