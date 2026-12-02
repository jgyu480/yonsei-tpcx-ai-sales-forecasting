#!/bin/bash
# [after the runs] merge the results and copy them to results/ in this folder.
#   bash scripts/05_collect.sh
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
if [ -d "$HERE/m3work" ]; then WORK="${WORK:-$HERE/m3work}"; else WORK="${WORK:-$HOME/m3work}"; fi
cd "$WORK/yonsei-tpcx-ai-sales-forecasting/M2"
# Analysed: repeats 1-3 only (excludes local load r0, P/E observation r7, memory test r9)
RUNS=$(ls -d runs/m3_*_r[123]_*/ | sed 's:/$::')
echo "$RUNS" | wc -l | xargs echo "run folders (41 at first, 45 after the third local repeat):"
docker compose exec -T client python3 tools/compare_runs.py $RUNS
mkdir -p "$HERE/results"
cp runs/all_stages.csv "$HERE/results/"
cp m3_all.log "$HERE/results/" 2>/dev/null || true
cp therm.log "$HERE/results/" 2>/dev/null || true
for d in $RUNS; do
  mkdir -p "$HERE/results/runs/$(basename "$d")"
  cp "$d"/metrics.json "$d"/stages.csv "$d"/validation.json "$HERE/results/runs/$(basename "$d")/" 2>/dev/null || true
done
echo "copied: $HERE/results/"
