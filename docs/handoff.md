# Continuing on another PC

Korean version with full steps: [handoff.ko.md](handoff.ko.md). As of 2026-12-21; work branch `claude/focused-hopper-vhspmx`, not yet merged to `main`.

1. **Setup:** Git and Python 3.11+. Clone to an ASCII path such as `C:\dev\daejeon-voice-travel` (a non-ASCII user folder causes cp949 errors), check out the work branch, create `.venv`, `uv pip install -r sync\requirements.txt -r app\requirements.txt`, `uv pip install --no-deps git+https://github.com/myshell-ai/MeloTTS@209145371cff8fc3bd60d7be902ea69cbdb7965a` (the published MeloTTS package is broken), and put `DATA_GO_KR_KEY=<Decoding key>` (and `ANTHROPIC_API_KEY=<Console key>` only for `app/agent.py`) in a git-ignored `.env`.
   Local model: `winget install llama.cpp` (not in an administrator window), then keep `llama-server -hf ggml-org/Qwen3.5-4B-GGUF:Q4_K_M --no-mmproj -c 4096 -np 1 --port 8080` running (3 GB download, about 6.6 GB of memory).
2. **Data:** `data/places.db` is not in git. Copy it from the old PC, or run `tourapi_sync.py`, `tourapi_hours.py`, `transit_sync.py`, `subway_sync.py` in that order.
3. **Check:** run the unit tests in `sync/` and `app/` (with `PYTHONPATH=../sync`), then one `app\router.py` trip, `app\eval_understand.py` (add `--voice` for speech), and the voice page: `python app\voice_app.py`, http://127.0.0.1:7860.
4. **AWS:** sign in fresh on each PC with `aws login --profile daejeon` (Region ap-southeast-2, MSI install of the CLI). Never copy `~/.aws`. Set the $50 budget alert and $100 spend limit before starting an instance.
5. **Next (2026-12-23):** the demo is on 12/24 on my PC (`demo.md`). Ask by voice and check that the question is heard correctly (playback is confirmed); check four answers against map apps (questions 2, 3, 5, 6); check the new page design on my PC, then decide on the phone (a temporary Gradio share address with a password); rehearse, once with Wi-Fi off. After the demo: AWS, taxi tuning, Day 3 hand checks, remembering the conversation.
6. **Never commit** keys, `.env`, `places.db`, AWS account numbers, server hostnames or personal paths.
