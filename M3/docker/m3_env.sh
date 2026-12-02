# Data-scaling run functions. Load them inside the client container:
#   docker compose exec client bash
#   source /m3/docker/m3_env.sh
# Runs are written to /m3/runs/<run_id>/ (= M3/runs, not in git); M2/runs is not used.
# Run names follow the resource-scaling scripts (resource_scaling/scripts/m3_resource.sh):
#   m3_sf<SF>_yarn_e<EX>c<C>m<MEM>_r<REP>_<mode>
# Conditions: no --reingest in either mode (both reuse the clean tables), mode order alternates
# between repeats, shuffle partitions fixed at 24.

cd /workspace                      # run.py and the Derby metastore (metastore_db/) live in M2
export M3RUNS=/m3/runs
mkdir -p "$M3RUNS"
KIT=/opt/kitenv/bin/python
PART=${PART:-24}

_m3one() {   # _m3one <run_id> <run.py arguments...>
  local ID=$1; shift
  if [ -e "$M3RUNS/$ID" ]; then echo "already exists: $M3RUNS/$ID (use a new repeat number)"; return 1; fi
  echo "=== $ID  ($(date '+%F %T')) ==="
  python3 run.py "$@" --run-id "$ID" --runs-dir "$M3RUNS" 2>&1 | tee "$M3RUNS/$ID.log"
  local rc=${PIPESTATUS[0]}
  m3check "$ID"
  [ "$rc" -eq 0 ] || echo "!!! $ID failed (exit $rc); not starting the next run"
  return "$rc"
}

m3one() {    # m3one <SF> <executors> <repeat> <mode>   one mode only (used by m3_queue.sh)
  local SF=$1 EX=$2 REP=$3 M=$4
  _m3one "m3_sf${SF}_yarn_e${EX}c3m4g_r${REP}_${M}" --data-dir "hdfs://namenode:9000/tpcxai/sf$SF" --sf "$SF" \
    --master yarn --executors "$EX" --executor-cores 3 --executor-memory 4g --driver-memory 3g \
    --shuffle-partitions "$PART" --model-python "$KIT" --mode "$M"
}

m3run() {    # m3run <SF> <executors> <repeat> <mode to run first: separate|shared>
  local SF=$1 EX=$2 REP=$3 FIRST=$4 ORDER M
  [ "$FIRST" = shared ] && ORDER="shared separate" || ORDER="separate shared"
  for M in $ORDER; do m3one "$SF" "$EX" "$REP" "$M" || return 1; done
}

m3local() {  # m3local <SF> <repeat> <mode to run first>   (optional local-mode run, not used in the report)
  local SF=$1 REP=$2 FIRST=$3 ORDER M
  local C="--data-dir hdfs://namenode:9000/tpcxai/sf$SF --sf $SF --master local --workers 6 --driver-memory 8g --shuffle-partitions $PART --model-python $KIT"
  [ "$FIRST" = shared ] && ORDER="shared separate" || ORDER="separate shared"
  for M in $ORDER; do _m3one "m3_sf${SF}_local6_r${REP}_${M}" $C --mode "$M" || return 1; done
}

m3warm() {   # m3warm <SF>   build the clean tables only (not analysed); once per SF after m3_load.sh
  local SF=$1
  _m3one "m3_sf${SF}_warmup" --data-dir "hdfs://namenode:9000/tpcxai/sf$SF" --sf "$SF" --master yarn \
    --executors 2 --executor-cores 3 --executor-memory 4g --driver-memory 3g --shuffle-partitions "$PART" \
    --model-python "$KIT" --mode separate --reingest --workloads uc03
}

m3check() {  # m3check <run_id>   failed checks and executors added (more than 2 with 2 executors = a replacement)
  local ID=$1 D="$M3RUNS/$1" n=0 f
  # Spark 4 event logs are spark-events/eventlog_v2_<app>/events_*.zstd (subfolder); appstatus_* is an empty marker
  for f in $(find "$D/spark-events" -type f -name 'events_*' 2>/dev/null) $(find "$D/spark-events" -maxdepth 1 -type f 2>/dev/null); do
    [ -e "$f" ] || continue
    case "$f" in
      *.zstd|*.zst) if command -v zstd >/dev/null; then n=$((n + $(zstd -dc "$f" | grep -c '"Event":"SparkListenerExecutorAdded"')));
                    else n="?(no zstd: check in the History Server)"; break; fi ;;
      *.lz4|*.snappy) n="?(compressed: check in the History Server)"; break ;;
      *) n=$((n + $(grep -c '"Event":"SparkListenerExecutorAdded"' "$f"))) ;;
    esac
  done
  echo "[m3check] $ID  $(grep -h 'checks failed' "$M3RUNS/$ID.log" 2>/dev/null | tail -1)  executors_added=$n"
  echo "$(date '+%F %T'),$ID,$n" >> "$M3RUNS/executor_check.csv"
}

m3history() {  # m3history <pattern, e.g. 'm3_sf3_*'>   http://localhost:4040 (Ctrl+C to stop); like M2 history_server.sh with /m3/runs
  local L=/tmp/spark-history d
  rm -rf "$L" && mkdir -p "$L"
  for d in "$M3RUNS"/${1:-m3_sf*}/spark-events/*; do [ -e "$d" ] && cp -r "$d" "$L/"; done
  local SH; SH="$(python3 -c 'import pyspark, os; print(os.path.dirname(pyspark.__file__))')"
  SPARK_HISTORY_OPTS="-Dspark.history.fs.logDirectory=file://$L -Dspark.history.ui.port=4040" \
    "$SH/bin/spark-class" org.apache.spark.deploy.history.HistoryServer
}

echo "m3_env: m3run <SF> <EX> <REP> <first>, m3warm <SF>, m3local, m3check <id>, m3history <pattern>  (runs -> $M3RUNS)"
