"""Measure Whisper speed and accuracy on Korean speech, on CPU.

Data: the Korean test split of Google FLEURS (CC-BY-4.0), downloaded once
to data/ (about 290 MB). Models are downloaded to models/whisper/.

Example:
    python bench/stt_bench.py --models small large-v3-turbo --n 20 --threads 15
"""
import argparse
import csv
import os
import platform
import re
import statistics
import time
import urllib.request

FLEURS_URL = "https://huggingface.co/api/datasets/google/fleurs/parquet/ko_kr/test/0.parquet"
SAMPLE_RATE = 16000  # FLEURS audio is 16 kHz


def edit_distance(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def normalize(text):
    # Character error rate ignores spacing and punctuation, which Korean writes inconsistently.
    return re.sub(r"[^\w]", "", text).lower()


def cpu_name():
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor()


def wav_to_array(data):
    """FLEURS WAVs are mono 32-bit float at 16 kHz. Decoding them here avoids
    faster-whisper's PyAV path, which breaks with av 19 (metadata_errors)."""
    import numpy as np

    pos = 12
    while pos < len(data):
        cid, size = data[pos:pos + 4], int.from_bytes(data[pos + 4:pos + 8], "little")
        if cid == b"fmt ":
            fmt, channels, rate = (int.from_bytes(data[pos + 8 + a:pos + 8 + b], "little") for a, b in ((0, 2), (2, 4), (4, 8)))
            assert (fmt, channels, rate) == (3, 1, SAMPLE_RATE), f"unexpected WAV format {fmt, channels, rate}"
        if cid == b"data":
            return np.frombuffer(data[pos + 8:pos + 8 + size], dtype="<f4")
        pos += 8 + size + (size & 1)
    raise ValueError("no data chunk in WAV")


def load_samples(path, n):
    import pyarrow.parquet as pq

    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        print(f"Downloading FLEURS Korean test split to {path} ...")
        urllib.request.urlretrieve(FLEURS_URL, path)
    rows = pq.read_table(path, columns=["id", "num_samples", "audio", "transcription"]).slice(0, n).to_pylist()
    return [(r["id"], r["num_samples"] / SAMPLE_RATE, wav_to_array(r["audio"]["bytes"]), r["transcription"]) for r in rows]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=["small", "large-v3-turbo"])
    ap.add_argument("--n", type=int, default=20, help="number of sentences")
    ap.add_argument("--threads", type=int, default=15, help="CPU threads (15 = one socket on the server)")
    ap.add_argument("--beam", type=int, default=1, help="beam size; 1 is fastest")
    ap.add_argument("--compute-type", default="int8")
    ap.add_argument("--data", default="data/fleurs_ko_test.parquet")
    ap.add_argument("--out", default="results/stt_bench.csv")
    args = ap.parse_args()

    import ctranslate2
    from faster_whisper import WhisperModel

    print(f"CPU: {cpu_name()} | threads: {args.threads} | ctranslate2 {ctranslate2.__version__}")
    print(f"Supported CPU compute types: {sorted(ctranslate2.get_supported_compute_types('cpu'))}")
    samples = load_samples(args.data, args.n)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)

    rows = []
    for name in args.models:
        t0 = time.perf_counter()
        model = WhisperModel(name, device="cpu", compute_type=args.compute_type,
                             cpu_threads=args.threads, download_root="models/whisper")
        load_s = time.perf_counter() - t0
        # Warm-up on the first sentence; not timed.
        list(model.transcribe(samples[0][2], language="ko", beam_size=args.beam)[0])

        for sid, dur, audio, ref in samples:
            t0 = time.perf_counter()
            segments, _ = model.transcribe(audio, language="ko", beam_size=args.beam)
            hyp = "".join(s.text for s in segments).strip()  # segments is lazy; joining runs the decode
            sec = time.perf_counter() - t0
            r, h = normalize(ref), normalize(hyp)
            rows.append(dict(model=name, id=sid, audio_s=round(dur, 2), time_s=round(sec, 2),
                             rtf=round(sec / dur, 3), edits=edit_distance(r, h), ref_chars=len(r),
                             ref=ref, hyp=hyp))

        mine = [x for x in rows if x["model"] == name]
        cer = sum(x["edits"] for x in mine) / sum(x["ref_chars"] for x in mine)
        audio_total = sum(x["audio_s"] for x in mine)
        time_total = sum(x["time_s"] for x in mine)
        print(f"\n{name}: load {load_s:.1f}s | {len(mine)} sentences, {audio_total:.0f}s of audio"
              f" | median {statistics.median(x['time_s'] for x in mine):.2f}s per sentence"
              f" | RTF {time_total / audio_total:.3f} | CER {cer:.1%}")
        for x in mine[:3]:
            print(f"  REF: {x['ref']}\n  HYP: {x['hyp']}")

    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"\nPer-sentence results: {args.out}")


if __name__ == "__main__":
    main()
