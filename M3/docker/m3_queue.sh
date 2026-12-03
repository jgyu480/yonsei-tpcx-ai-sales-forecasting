#!/bin/bash
# Data-scaling run queue (run on the macOS host, from anywhere in the repository):
#   M3/docker/m3_queue.sh                 # walk QUEUE from the top, skip finished steps, continue
#   STOP_AT=23:30 M3/docker/m3_queue.sh   # do not start a run expected to end after this time
#   DRY=1 M3/docker/m3_queue.sh           # only print what would run
# Rules: one run at a time, mode order alternates between repeats, stop at the first failure
# (a run name is never reused).
# For each run: record it in results/ with analysis/record_run.py, then git commit (no push).
# While measuring, docker stats is sampled into runs/docker_stats.csv and caffeinate keeps the Mac awake.
# Protocol v2: on the fanless MacBook Air, back-to-back runs of the same setting slowed by up to 2x from
#   thermal throttling (same container CPU use, longer time). Each run therefore starts after COOLDOWN
#   seconds (default 900). Protocol v1 runs (r1-r3, no cooldown) are excluded from timing; v2 uses r11-r13.
set -uo pipefail
COOLDOWN="${COOLDOWN:-900}"

REPO="$(cd "$(dirname "$0")/../.." && pwd)"
M3="$REPO/M3"; RUNS="$M3/runs"
export COMPOSE_FILE=docker-compose.yml:../M3/docker/compose.m3.yml
cd "$REPO/M2"

# Steps: "load <SF>" | "warm <SF>" | "run <SF> <REP> <mode1> <mode2>"
# SF1 -> SF3 -> SF9, protocol v2 repeats r11-r13 (SF10 was not run: its estimated memory exceeded the Docker limit)
QUEUE=(
  "run 1 11 separate shared"
  "run 1 12 shared separate"
  "run 1 13 separate shared"
  "load 3" "warm 3"
  "run 3 11 separate shared"
  "run 3 12 shared separate"
  "run 3 13 separate shared"
  "load 9" "warm 9"
  "run 9 11 separate shared"
  "run 9 12 shared separate"
  "run 9 13 separate shared"
)
# Expected minutes per run on this Mac, including the cooldown (used for STOP_AT)
est() { local m; case $1 in 1) m=20;; 3) m=35;; 9) m=75;; 10) m=115;; *) m=120;; esac; echo $((m + COOLDOWN / 60)); }

log() { echo "[queue $(date '+%F %T')] $*" | tee -a "$RUNS/queue.log"; }
cexec() { docker compose exec -T client "$@"; }
done_run() { [ -f "$RUNS/$1/metrics.json" ]; }
fits() {   # fits <minutes>: does it finish before STOP_AT?
  [ -z "${STOP_AT:-}" ] && return 0
  local now end; now=$(date +%s); end=$(date -j -f '%Y-%m-%d %H:%M' "$(date +%F) $STOP_AT" +%s 2>/dev/null) || return 0
  [ "$end" -lt "$now" ] && end=$((end + 86400))
  [ $((now + $1 * 60)) -le "$end" ]
}
on_ac() { pmset -g batt | grep -q "AC Power"; }
wait_ac() {    # never start a run on battery: wait until the power adapter is connected
  on_ac && return 0
  log "on battery ($(pmset -g batt | grep -o '[0-9]*%')): waiting for the power adapter"
  until on_ac; do sleep 30; done
  log "power connected: continuing"
}
commit() {
  (cd "$REPO" && git add M3/results/ && git diff --cached --quiet) && return 0
  (cd "$REPO" && git commit -q -m "M3: axis-2 $1

Recorded by M3/docker/m3_queue.sh (results/axis2_runs.csv)." && log "commit $(git log -1 --format=%h): $1")
}

preflight() {
  local n
  n=$(docker compose ps --status running -q 2>/dev/null | wc -l | tr -d ' ')
  if [ "$n" -lt 6 ]; then log "$n/6 containers running: docker compose up -d"; docker compose up -d >/dev/null 2>&1; fi
  cexec test -d /m3/runs || { log "no /m3 in the client container (check COMPOSE_FILE)"; exit 1; }
  log "waiting for DataNodes and NodeManagers"
  for _ in $(seq 60); do
    [ "$(cexec bash -c 'hdfs dfsadmin -report 2>/dev/null | grep -c ^Name:')" -ge 2 ] &&
    [ "$(cexec bash -c 'yarn node -list 2>/dev/null | grep -c RUNNING')" -ge 2 ] && return 0
    sleep 5
  done
  log "two HDFS DataNodes or YARN NodeManagers did not come up"; exit 1
}

STATS_PID=
stats_start() {
  ( while true; do docker stats --no-stream --format '{{.Name}},{{.MemUsage}},{{.CPUPerc}}' 2>/dev/null |
      sed "s/^/$(date +%s),/"; sleep 5; done >> "$RUNS/docker_stats.csv" ) &
  STATS_PID=$!
}
trap '[ -n "$STATS_PID" ] && kill "$STATS_PID" 2>/dev/null' EXIT

run_mode() {   # run_mode <SF> <REP> <mode>  -> 0 done or already done, 1 failed, 2 not enough time
  local SF=$1 REP=$2 M=$3 ID="m3_sf$1_yarn_e2c3m4g_r$2_$3"
  if done_run "$ID"; then log "skip (done): $ID"; return 0; fi
  if [ -e "$RUNS/$ID" ]; then log "!!! $ID exists without metrics.json = a failed run. Rerun with a new repeat number. Stopping"; return 1; fi
  fits "$(est "$SF")" || { log "$ID (about $(est "$SF") min) would not finish before STOP_AT=$STOP_AT. Stopping"; return 2; }
  [ -n "${DRY:-}" ] && { log "(DRY) would run: $ID"; return 0; }
  wait_ac
  log "cooldown ${COOLDOWN} s (thermal throttling, protocol v2)"
  sleep "$COOLDOWN"
  wait_ac
  log "start: $ID  [therm: $(pmset -g therm | grep -v '^Note' | tr '\n' ' ')]"
  caffeinate -dims docker compose exec -T client bash -c "source /m3/docker/m3_env.sh >/dev/null && m3one $SF 2 $REP $M" \
    > "$RUNS/queue_last.out" 2>&1
  local rc=$?
  (cd "$M3" && python3 analysis/record_run.py "$ID") | tee -a "$RUNS/queue.log"
  commit "$ID"
  if [ $rc -ne 0 ] || ! done_run "$ID"; then log "!!! $ID failed (exit $rc). Log: runs/$ID.log. Stopping"; return 1; fi
  on_ac || log "warning: on battery when $ID ended; exclude it from timing if power was lost during the run"
  grep -q "^$ID,.*,yes,0,2,yes," "$M3/results/axis2_runs.csv" ||
    log "warning: $ID has timing_eligible=no (failed checks or a replaced executor); continuing, excluded from analysis"
  return 0
}

mkdir -p "$RUNS"
log "queue start (STOP_AT=${STOP_AT:-none} DRY=${DRY:-})"
[ -n "${DRY:-}" ] || { preflight; stats_start; }
for step in "${QUEUE[@]}"; do
  set -- $step
  case $1 in
    load)
      if [ -f "$RUNS/hdfs_sf$2.txt" ] && cexec hdfs dfs -test -e "/tpcxai/sf$2/training/order.csv" 2>/dev/null; then
        log "skip (loaded): sf$2"; continue; fi
      [ -n "${DRY:-}" ] && { log "(DRY) would load: sf$2"; continue; }
      fits 20 || { log "loading and warming up sf$2 would not finish before STOP_AT. Stopping"; exit 0; }
      wait_ac
      log "load: sf$2"
      caffeinate -dims docker compose exec -T client /m3/docker/m3_load.sh "$2" > "$RUNS/load_sf$2.log" 2>&1 ||
        { log "!!! loading sf$2 failed. Log: runs/load_sf$2.log. Stopping"; exit 1; }
      mkdir -p "$M3/results/inputs" && cp "$RUNS/hdfs_sf$2.txt" "$M3/results/inputs/" ;;
    warm)
      if done_run "m3_sf$2_warmup"; then log "skip (warmed up): sf$2"; continue; fi
      [ -e "$RUNS/m3_sf$2_warmup" ] && { log "!!! m3_sf$2_warmup left a failed run. Check and remove the folder, then rerun. Stopping"; exit 1; }
      [ -n "${DRY:-}" ] && { log "(DRY) would warm up: sf$2"; continue; }
      wait_ac
      log "warm-up: sf$2"
      caffeinate -dims docker compose exec -T client bash -c "source /m3/docker/m3_env.sh >/dev/null && m3warm $2" \
        > "$RUNS/queue_last.out" 2>&1 || { log "!!! warm-up of sf$2 failed. Log: runs/m3_sf$2_warmup.log. Stopping"; exit 1; }
      (cd "$M3" && python3 analysis/record_run.py "m3_sf$2_warmup") | tee -a "$RUNS/queue.log"
      commit "SF$2 loaded and warmed up" ;;
    run)
      for M in "$4" "$5"; do
        run_mode "$2" "$3" "$M"; rc=$?
        [ $rc -eq 2 ] && exit 0
        [ $rc -ne 0 ] && exit 1
      done ;;
  esac
done
log "queue finished"
