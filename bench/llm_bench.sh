#!/usr/bin/env bash
# Measure how fast a small LLM reads a prompt (pp) and writes tokens (tg) on CPU,
# pinned to one NUMA node. The model is read into that node's memory (-lm none,
# no mmap). Builds llama.cpp at a fixed tag and downloads the models once.
#
# Usage (from anywhere):  bash bench/llm_bench.sh
# Override settings:      CORES=15-29 NODE=1 bash bench/llm_bench.sh
set -euo pipefail

# --- Settings -----------------------------------------------------------------
LLAMA_TAG="${LLAMA_TAG:-b13326}"          # llama.cpp release, pinned for repeatable results
MODEL_REPO="unsloth/Qwen3-4B-Instruct-2507-GGUF"
MODEL_FILES="${MODEL_FILES:-Qwen3-4B-Instruct-2507-Q4_K_M.gguf Qwen3-4B-Instruct-2507-Q4_0.gguf}"
NODE="${NODE:-2}"                         # NUMA node with the most free memory (checked 2026-12-11)
CORES="${CORES:-30-44}"                   # that node's cores
THREADS="${THREADS:-15}"
REPS="${REPS:-5}"

cd "$(dirname "$0")/.."                   # project root, wherever the script is run from
SRC="third_party/llama.cpp"
BENCH="$SRC/build/bin/llama-bench"
HF=".venv/bin/hf"
OUT="results/llm_bench.md"

# --- A. llama.cpp source at a fixed tag -----------------------------------------
if [ ! -d "$SRC" ]; then
    git clone --depth 1 --branch "$LLAMA_TAG" https://github.com/ggml-org/llama.cpp "$SRC"
fi
have_tag="$(git -C "$SRC" describe --tags --exact-match 2>/dev/null || echo unknown)"
if [ "$have_tag" != "$LLAMA_TAG" ]; then
    echo "error: $SRC is at '$have_tag', expected '$LLAMA_TAG'. Remove $SRC and run again." >&2
    exit 1
fi

# --- B. Build llama-bench for this CPU ------------------------------------------
if [ ! -x "$BENCH" ]; then
    cmake -S "$SRC" -B "$SRC/build" -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=ON -DLLAMA_CURL=OFF
    cmake --build "$SRC/build" -j "$THREADS" --target llama-bench
fi

# --- C. Models ------------------------------------------------------------------
if [ ! -x "$HF" ]; then
    echo "error: $HF not found. Create .venv and install bench/requirements.txt first." >&2
    exit 1
fi
df -h . | tail -1
for f in $MODEL_FILES; do
    [ -f "models/llm/$f" ] || "$HF" download "$MODEL_REPO" "$f" --local-dir models/llm
done

# --- D + E. Measure on one node and save ------------------------------------------
mkdir -p results
{
    echo "# LLM benchmark"
    echo
    echo "- Date: $(date '+%Y-%m-%d %H:%M %Z')"
    echo "- CPU: $(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2- | sed 's/^ //')"
    echo "- llama.cpp: $LLAMA_TAG"
    echo "- Pinned to cores $CORES (NUMA node $NODE), $THREADS threads, load mode none (no mmap), $REPS repetitions"
    echo "- Node $NODE free memory before the run: $(awk '/MemFree/ {printf "%.1f GB", $4/1048576}' "/sys/devices/system/node/node$NODE/meminfo" 2>/dev/null || echo unknown)"
    for f in $MODEL_FILES; do
        echo
        echo "## $f"
        echo
        # One model at a time, so only one is in memory.
        taskset -c "$CORES" "$BENCH" -m "models/llm/$f" -p 512,1024 -n 128 \
            -t "$THREADS" -lm none -r "$REPS" -o md
    done
} | tee "$OUT"

echo
echo "Saved to $OUT"
