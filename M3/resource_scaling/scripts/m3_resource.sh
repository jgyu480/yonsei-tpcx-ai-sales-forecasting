#!/bin/bash
# M3 resource scaling: SF1 fixed; only Spark resources change; separate and shared run under the same conditions.
# Copy to M2/docker/ and run inside the client container:
#   docker compose exec client docker/m3_resource.sh yarn  <executors> <cores> <memory> <repeat>
#   docker compose exec client docker/m3_resource.sh local <threads> <driver-memory> <repeat>
# Differences from run_cluster.sh
#   - no --reingest: both modes reuse the existing clean tables (same loading conditions).
#   - run order alternates by repeat number: odd separate->shared, even shared->separate.
#   - shuffle partitions fixed at 24 for every setting (the M2 e2c3 default). Change with PART=<n>.
#   - COOLDOWN=120 waits 120 s before each run.
#   - MODES=separate runs separate only (extra settings for the curves). Default: both modes.
#   - local mode uses the local disk (data/sf1, warehouse_local), not HDFS.
#     The client container sets TPCXAI_WAREHOUSE to HDFS, so --warehouse must be given explicitly.
# Prerequisites
#   yarn : after load_hdfs.sh 1, run run_cluster.sh 1 2 3 4g once to build the clean tables (and check the M2 scores)
#   local: the first local run (r0) includes the local load, so it is not measured.
set -euo pipefail
SF=1
PART="${PART:-24}"
MODES="${MODES:-both}"
COOLDOWN="${COOLDOWN:-0}"   # wait before each run (s), to limit heat build-up on a fanless MacBook Air
KIT="--model-python /opt/kitenv/bin/python"
mkdir -p runs

run_pair () {   # $1 tag, $2 repeat, rest = common run.py arguments
  local TAG=$1 REP=$2; shift 2
  local ORDER
  if [[ "$MODES" != both ]]; then ORDER="$MODES"
  elif (( REP % 2 == 1 )); then ORDER="separate shared"; else ORDER="shared separate"; fi
  for M in $ORDER; do
    local ID="${TAG}_r${REP}_${M}"
    if (( COOLDOWN > 0 )); then echo "cooldown ${COOLDOWN}s"; sleep "$COOLDOWN"; fi
    echo "=== $ID  ($(date '+%F %T')) ==="
    python3 run.py "$@" --mode "$M" --run-id "$ID" 2>&1 | tee "runs/${ID}.log"
  done
}

case "${1:-}" in
  yarn)
    EX=$2; CORES=$3; MEM=$4; REP=$5
    run_pair "m3_sf${SF}_yarn_e${EX}c${CORES}m${MEM}" "$REP" \
      --data-dir "hdfs://namenode:9000/tpcxai/sf${SF}" --sf "$SF" --master yarn \
      --executors "$EX" --executor-cores "$CORES" --executor-memory "$MEM" \
      --driver-memory 3g --shuffle-partitions "$PART" $KIT ;;
  local)
    N=$2; DMEM=$3; REP=$4
    run_pair "m3_sf${SF}_local${N}" "$REP" \
      --data-dir "file:///workspace/data/sf${SF}" --sf "$SF" --master local --workers "$N" \
      --warehouse /workspace/warehouse_local --driver-memory "$DMEM" \
      --shuffle-partitions "$PART" $KIT ;;
  *)
    sed -n 2,5p "$0"; exit 1 ;;
esac
