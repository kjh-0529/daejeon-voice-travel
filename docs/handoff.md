# Continuing on another PC

Korean version with full steps: [handoff.ko.md](handoff.ko.md). As of 2026-12-21; work branch `claude/focused-hopper-vhspmx`, not yet merged to `main`.

1. **Setup:** Git and Python 3.11+. Clone to an ASCII path such as `C:\dev\daejeon-voice-travel` (a non-ASCII user folder causes cp949 errors), check out the work branch, create `.venv`, `python -m pip install -r sync\requirements.txt -r app\requirements.txt`, and put `DATA_GO_KR_KEY=<Decoding key>` (and `ANTHROPIC_API_KEY=<Console key>` only for `app/agent.py`) in a git-ignored `.env`.
2. **Data:** `data/places.db` is not in git. Copy it from the old PC, or run `tourapi_sync.py`, `tourapi_hours.py`, `transit_sync.py`, `subway_sync.py` in that order.
3. **Check:** run the unit tests in `sync/` and `app/` (with `PYTHONPATH=../sync`), then one `app\router.py` trip.
4. **AWS:** sign in fresh on each PC with `aws login --profile daejeon` (Region ap-southeast-2, MSI install of the CLI). Never copy `~/.aws`. Set the $50 budget alert and $100 spend limit before starting an instance.
5. **Next:** subway data and the art museum → Daedong mural village trip are checked (2026-12-22); tune the taxi estimate against map apps; Day 3 hand checks; then Day 5 itinerary builder. See `schedule.md`.
6. **Never commit** keys, `.env`, `places.db`, AWS account numbers, server hostnames or personal paths.
