# Plan and decisions

[한국어](plan.ko.md)

This project is built by a person and Claude together. Every step is explained and agreed before the next one starts, so this page records what was decided, why, and what is still open. Background facts are in [research.md](research.md).

Last updated: 2026-12-11.

## Principles

- **The LLM never invents transit facts.** Stops, routes and times come only from our router and the public data. The LLM chooses places and writes the answer.
- **Estimates are labelled as estimates.** Travel times from our router are approximate, and the answer says so.
- **Prototype first.** It runs on CPU and is demonstrated inside the company network.
- **Measure, don't guess.** Before each measurement we write down a prediction, then compare.
- **Code workflow.** For every piece of code: (1) Claude explains the feature that is needed, (2) the person implements it first, (3) Claude reviews it, fixes it and hardens its security.

## Decisions

| # | Date | Decision | Why |
|---|---|---|---|
| 1 | 2026-12-11 | Topic: a voice-first travel assistant for Daejeon | Chosen from five candidates; fits two weeks and uses free public data |
| 2 | 2026-12-11 | Separate repository, not tied to earlier HPC work | Different kind of project |
| 3 | 2026-12-11 | Transit routing: **build our own approximate router** (option A) | Public APIs have no transfer routing. Daejeon bus data has stop order, coordinates, headways and run times, enough to estimate. Free and explainable. A commercial routing API can replace it later behind the same interface |
| 4 | 2026-12-11 | Interaction: **push-to-talk** | A trip request is one question and one answer; live, interruptible conversation can come later |
| 5 | 2026-12-11 | ~~Speech-to-text: Whisper large-v3-turbo via faster-whisper~~ (replaced by decision 12) | Pretrained, Korean supported, MIT licence. No training needed to start; place names are handled by a hint-word list and fuzzy matching against our place database |
| 6 | 2026-12-11 | Text-to-speech: **MeloTTS-Korean** | Korean-specific, light, MIT licence |
| 7 | 2026-12-11 | Hardware: **CPU only** (company private server); under review, see decision 13 | Prototype. An internal GPU environment exists for training if ever needed, but it cannot be reached by users |
| 8 | 2026-12-11 | Client: **mobile web**, not a native app | No install or store review; a link is enough for a demo |
| 9 | 2026-12-11 | Demo **inside the company network**; under review, see decision 13 | The server is internal |
| 10 | 2026-12-11 | Virtual environment: a **`.venv` folder in each project**, labelled with `--prompt` (e.g. `uv venv --python 3.11 --prompt daejeon .venv`). The uv package cache and Python installs stay in uv's shared default locations; models are downloaded by our scripts into the project's git-ignored `models/` folder | Tools find `.venv` automatically and it is already git-ignored; folders in different projects never clash. `--prompt` shows which project is active. A shared cache links packages into each environment instead of copying them, which matters on an 18 GB disk |
| 11 | 2026-12-11 | Install Python 3.11 with **uv** (no sudo) | No admin rights needed, nothing installed system-wide, quick to set up and to remove. Fallback to `dnf` if company policy forbids outside binaries |
| 12 | 2026-12-11 | Speech-to-text: **Whisper small**, int8, 15 threads (one socket); replaces decision 5 | Measured on the server: turbo is slower than real time (RTF 1.27 on 15 threads, 1.47 on 60), small is 0.32. Small's higher error rate (5.2% vs 2.2%) is offset by hint words and matching against place names, checked on Daejeon place names on Day 9 |
| 13 | 2026-12-21 | Test and demo machine: **AWS EC2 in ap-southeast-2 (Sydney)** while the company server is down. GPU **g4dn.xlarge** (NVIDIA T4) preferred, quota increase requested; fallback **c7i.4xlarge** (16 vCPU, quota available). Development continues in Claude's cloud environment; instances run only for measurements and the demo | The company server is down for maintenance for two weeks from 2026-12-17. The AWS project's Region is fixed to Sydney. Paid plan with no credits, so a budget alert and a spend limit come before any instance. A GPU would make Whisper turbo and a local LLM possible, so decisions 7, 9 and 12 are revisited after measuring on AWS |
| 14 | 2026-12-22 | LLM: **Claude Opus 5.6 over the hosted API** (Messages API, our own tool loop) | Two days to the demo, and understanding the request matters most; about $0.09 a question by estimate, to be measured. Haiku 5.5 is compared in the 10-question evaluation. Stops, times and fares come only from our tools, and code checks the numbers in each answer. Free local models were tried briefly on 4 vCPUs (2026-12-22, made-up data, 1 to 3 questions each, thinking off): Qwen3.5-4B, Gemma 4 E4B and Qwen3.5-9B all failed to call `get_route` for a route question, at about 3 to 8 tokens/s |
| 15 | 2026-12-22 | LLM changed to a **free local model: Qwen3.5-4B** (Apache 2.0, llama.cpp), replacing decision 14 | No API credit. The model only turns a question into a form; code does dates, search, routes, plans and the answer text, so it cannot invent numbers. 20/20 on questions used for tuning, 10/10 on new ones, about 5 s a question on 4 vCPUs. Answers are templates and each question stands alone. The Claude version stays in `app/agent.py` |
| 16 | 2026-12-22 | Voice: **MeloTTS-Korean kept**, using only its network code with our own Korean text preparation; the page is Gradio, on the CPU | The published MeloTTS package does not install. Its Korean BERT is loaded from Hugging Face's safetensors conversion (weights checked identical) instead of a pickle file. Whisper small gets the featured places as hints, and near misses are matched to place names. Questions said by MeloTTS and heard by Whisper: 30/30 understood, a best case because the voice is clean. On 4 vCPUs: text answer 9.6 s after speaking ends, first sound 12.4 s |
| 17 | 2026-12-22 | **Restaurants added** (TourAPI type 39): suggested at lunch in a day plan, and on request near a place or in a district | Same API, no new key. Known-open places within a 10-minute walk, those with known hours first, then the nearest. TourAPI has no ratings, and the answers say so. Kept apart from sights, so a restaurant is never planned as one unless asked for by name |
| 18 | 2026-12-23 | **The 12/24 demo runs on my PC**; AWS and the phone (HTTPS) come after it | Nothing new to set up a day before, no cost, and it works without a network once the models are downloaded |
| 19 | 2026-12-23 | **Answers in a guide's tone, one sentence per line** | Pleasant for visitors and easier to read. When something is missing: one apology and what to try next, without pretending to know |
| 20 | 2026-12-23 | **The assistant is called "대쩌니" (working name) and offers themed routes**: bakeries, sights, science, the old town | One press to start without knowing what to ask. Places are edited in `app/themes.txt`; the day planner tries every group of them and keeps the one with the least travel. Blue Ribbon is a private rating, so its name and list are not used until permission is checked |
| 21 | 2026-12-23 | **A phone is an optional extra**: the PC is the server and shows a QR code of the `--share` address (new at every start; login `admin`/`admin`); USB port forwarding on Android is the fallback | The PC and network are personal, and HTTPS gives the microphone on any phone. The address goes through an outside relay, so it is off unless asked for. The PC stays the main demo |

## Architecture (draft)

```mermaid
flowchart LR
    phone["Phone browser<br/>(company network, HTTPS)"] -- audio --> api
    subgraph server["CPU server"]
        api["Web backend"] --> stt["STT<br/>Whisper small"]
        stt --> agent["LLM agent"]
        agent <--> places["Place search<br/>(local DB)"]
        agent <--> router["Transit router<br/>(bus + subway graph)"]
        agent <--> live["Live arrivals,<br/>weather"]
        agent --> tts["TTS<br/>MeloTTS"]
        tts --> api
    end
    api -- "text + audio" --> phone
    sync["Daily sync job"] --> places
    sync --> router
    publicdata[("data.go.kr")] --> sync
    publicdata --> live
```

- **Daily sync job:** downloads Daejeon places from TourAPI and the bus and subway network into a local database. TourAPI allows only 1,000 calls a day, so user requests never call it directly.
- **Transit router:** a graph of stops. Ride time is estimated from each route's average run time and distance, waiting time from half the headway, walking from straight-line distance between nearby stops.
- **Live calls per request:** only bus arrivals and weather.

## Runtime environment

The company server is down for maintenance from 2026-12-17 for two weeks, so measurements and the demo move to AWS (decision 13). This section describes the company server.

A company private server, used as a CPU-only virtual machine.

| Item | Value | What it means for us |
|---|---|---|
| CPU | 60 vCPU, 4 sockets × 15 cores, 4 NUMA nodes, Intel Ivy Bridge (2014) | Many cores, but an old generation |
| CPU instructions | AVX only; no AVX2, FMA or AVX-512 | Most AI libraries are tuned for AVX2, so expect slower inference; some prebuilt binaries may not run and need building on the server. LLM inference may run faster pinned to one socket |
| Memory | 93 GB | Enough for every model we consider |
| Disk (`/home`) | 18 GB free, shared | Keep models and caches inside the project folder; budget about 7 GB |
| OS | Rocky Linux 8.10, glibc 2.28 | Current Python wheels install |
| System Python | 3.6.8 | Too old; a separate Python 3.11 is needed. The system one stays untouched |
| Build tools | gcc 8.5, cmake 3.26 | gcc may be too old for recent llama.cpp; a newer gcc toolset is the fallback |
| Network | Reaches Hugging Face, PyPI and GitHub | Models and packages download directly |

Done so far:
- A personal (non-shared) account, without sudo. Sudo will be granted only if a step truly needs it.
- A project folder in that account's home, mode `700` (owner only), because the service key will live there.

### Installing Python 3.11 (decided: uv)

| Option | Needs sudo | Pros | Cons |
|---|---|---|---|
| **uv** | No | One binary; downloads a prebuilt Python in a minute or two; also creates the virtual environment and installs packages, faster than pip; everything stays in the project folder and is removed by deleting it | Newer tool (since 2024); an outside binary from GitHub, which a company security policy may not allow |
| `sudo dnf install python3.11` | Yes | The standard Rocky package; the OS manages security updates | Installed system-wide; may need IT approval |
| Miniconda / Anaconda | No | Common in data work | Heavy for an 18 GB disk; Anaconda's default channel needs a paid licence for larger companies (Miniforge avoids this) |
| Build from source (pyenv) | In practice yes | Any version | Needs development libraries (sudo), slow, error-prone |

Recommendation: **uv** for this prototype, unless company policy forbids outside binaries; then **dnf**. Either way each project gets its own `.venv` (decision 10).

## Next steps

See [schedule.md](schedule.md) for the day-by-day plan. Immediately next:

1. Set an AWS budget alert ($50) and a spend limit ($100) before starting any instance.
2. Apply for data.go.kr service keys (TourAPI, Daejeon bus route, stop and arrival APIs, Daejeon subway APIs).
3. Day 3: TourAPI to SQLite sync, developed in Claude's cloud environment.
4. When the GPU quota is decided: measure Whisper and the LLM (`bench/stt_bench.py`, `bench/llm_bench.sh`) on AWS, then choose the LLM (decision 14) and revisit decisions 7, 9 and 12. Prediction for the company server, written before measuring: too slow for voice, so the LLM likely ends up as a hosted API.

## Measurements

### Whisper on the server (2026-12-11)

`bench/stt_bench.py`, FLEURS Korean test split, first 20 sentences (244 s of audio, about 12 s each), int8, beam size 1.

| Model | Threads | Median s per sentence | RTF | CER |
|---|---|---|---|---|
| small | 15 | 3.93 | 0.320 | 5.2% |
| large-v3-turbo | 15 | 15.48 | 1.274 | 2.2% |
| large-v3-turbo | 60 | 17.76 | 1.465 | 2.2% |

- RTF = processing time ÷ audio length; below 1 is faster than real time. CER = character error rate, ignoring spaces and punctuation; number formats such as "15미터" vs "15m" count as errors.
- The old CPU supports int8 (`float32, int16, int8, int8_float32`).
- Predictions: small 2–5 s (held); turbo 5–15 s (slightly slower than predicted); turbo faster with 60 threads but under 2× (wrong: it got slower). Likely cause: memory traffic between the four NUMA sockets. Conclusion: run inference within one socket.
- For a 4-second spoken question, small needs about 1.3 s and turbo about 5 s (estimated from RTF).

## Open questions

- AWS instance: GPU g4dn.xlarge or CPU c7i.4xlarge (after the GPU quota request is decided).
- LLM: hosted API or local model (decided after measuring on AWS).
- HTTPS for the demo: phone browsers allow the microphone only on HTTPS pages.
- UI: Gradio first and a custom page later (proposed, not agreed).
