#!/bin/bash
# Run all three variants on one pack and keep each run with the prompts it used.
# Writes to a new folder each time, so earlier evidence in runs/ is never changed.
#
# Usage: scripts/run_all.sh [TICKER] [PACK] [AS_OF]
set -euo pipefail
cd "$(dirname "$0")/.."

ticker="${1:-SRVCABLE}"
pack="${2:-data/research_pack}"
as_of="${3:-2026-09-23}"
batch="runs/$(date +%Y%m%d_%H%M%S)_${ticker}"

for variant in baseline triage full; do
  out="$batch/$variant"
  echo "=== $variant -> $out ==="
  mkdir -p "$out/prompts"
  cp prompts/*.md "$out/prompts/"
  python -m research_agent.cli run --ticker "$ticker" --pack "$pack" --as-of "$as_of" \
    --variant "$variant" --out "$out"
done

echo "All runs saved in $batch"
