#!/bin/bash
# 2번 축 측정 큐 (Mac 터미널에서, 저장소 어디서든 실행 가능):
#   M3/docker/m3_queue.sh            # 아래 QUEUE를 처음부터 확인하며 끝난 것은 건너뛰고 이어서 실행
#   STOP_AT=23:30 M3/docker/m3_queue.sh   # 이 시각까지 끝나지 않을 실행은 시작하지 않음(예상 시간 기준)
#   DRY=1 M3/docker/m3_queue.sh      # 무엇을 돌릴지만 출력
# 규칙(M3_PLAN.md 5.4·5.7절): 한 번에 하나, 회차마다 순서 교대, 실패하면 그 자리에서 멈춤(같은 이름 재실행 금지).
# 실행마다: analysis/record_run.py 로 results/ 기록 → git commit (push 하지 않음).
# 측정하는 동안 docker stats 를 runs/docker_stats.csv 에 기록하고(5.3절), caffeinate 로 잠자기를 막는다.
# 프로토콜 v2 (11/26 19:20): 팬 없는 MacBook Air M2의 발열 스로틀링으로 연속 실행 시 같은 설정이 2배까지 느려졌다
#   (컨테이너 CPU 사용량은 같고 시간만 늘어남 = 클럭 저하). 그래서 실행마다 COOLDOWN 초(기본 900) 동안 쉬고 시작한다.
#   v1(r1~r3, 쿨다운 없음)은 시간 분석에서 제외하고, v2는 반복 번호 r11~r13을 쓴다(같은 이름 재실행 금지 규칙).
set -uo pipefail
COOLDOWN="${COOLDOWN:-900}"

REPO="$(cd "$(dirname "$0")/../.." && pwd)"
M3="$REPO/M3"; RUNS="$M3/runs"
export COMPOSE_FILE=docker-compose.yml:../M3/docker/compose.m3.yml
cd "$REPO/M2"

# 단계: "load <SF>" | "warm <SF>" | "run <SF> <REP> <모드1> <모드2>"
# 묶음 A → D3 → D9, 프로토콜 v2 반복 r11~r13 (11/26 결정: SF10은 시간이 남을 때 따로)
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
# 실행 1회 예상 분(쿨다운 포함, 이 Mac 실측 기준 여유 포함). STOP_AT 판정용
est() { local m; case $1 in 1) m=20;; 3) m=35;; 9) m=75;; 10) m=115;; *) m=120;; esac; echo $((m + COOLDOWN / 60)); }

log() { echo "[queue $(date '+%F %T')] $*" | tee -a "$RUNS/queue.log"; }
cexec() { docker compose exec -T client "$@"; }
done_run() { [ -f "$RUNS/$1/metrics.json" ]; }
fits() {   # fits <분>: STOP_AT 전에 끝나는가
  [ -z "${STOP_AT:-}" ] && return 0
  local now end; now=$(date +%s); end=$(date -j -f '%Y-%m-%d %H:%M' "$(date +%F) $STOP_AT" +%s 2>/dev/null) || return 0
  [ "$end" -lt "$now" ] && end=$((end + 86400))
  [ $((now + $1 * 60)) -le "$end" ]
}
on_ac() { pmset -g batt | grep -q "AC Power"; }
wait_ac() {    # 5.7절: 전원 연결. 배터리면 실행을 시작하지 않고 연결될 때까지 기다린다
  on_ac && return 0
  log "배터리 전원($(pmset -g batt | grep -o '[0-9]*%')) → 전원 어댑터 연결까지 대기"
  until on_ac; do sleep 30; done
  log "전원 연결됨 → 계속"
}
commit() {
  (cd "$REPO" && git add M3/results/ && git diff --cached --quiet) && return 0
  (cd "$REPO" && git commit -q -m "M3: axis-2 $1

Recorded by M3/docker/m3_queue.sh (results/axis2_runs.csv).

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>" && log "commit $(git log -1 --format=%h): $1")
}

preflight() {
  local n
  n=$(docker compose ps --status running -q 2>/dev/null | wc -l | tr -d ' ')
  if [ "$n" -lt 6 ]; then log "컨테이너 $n/6 실행 중 → docker compose up -d"; docker compose up -d >/dev/null 2>&1; fi
  cexec test -d /m3/runs || { log "client에 /m3 없음 (COMPOSE_FILE 확인, 5.1절)"; exit 1; }
  log "DataNode·NodeManager 대기"
  for _ in $(seq 60); do
    [ "$(cexec bash -c 'hdfs dfsadmin -report 2>/dev/null | grep -c ^Name:')" -ge 2 ] &&
    [ "$(cexec bash -c 'yarn node -list 2>/dev/null | grep -c RUNNING')" -ge 2 ] && return 0
    sleep 5
  done
  log "HDFS DataNode 또는 YARN NodeManager 2개가 안 뜸"; exit 1
}

STATS_PID=
stats_start() {
  ( while true; do docker stats --no-stream --format '{{.Name}},{{.MemUsage}},{{.CPUPerc}}' 2>/dev/null |
      sed "s/^/$(date +%s),/"; sleep 5; done >> "$RUNS/docker_stats.csv" ) &
  STATS_PID=$!
}
trap '[ -n "$STATS_PID" ] && kill "$STATS_PID" 2>/dev/null' EXIT

run_mode() {   # run_mode <SF> <REP> <모드>  → 0 성공/이미 완료, 1 실패, 2 시간 부족
  local SF=$1 REP=$2 M=$3 ID="m3_sf$1_yarn_e2c3m4g_r$2_$3"
  if done_run "$ID"; then log "건너뜀(완료): $ID"; return 0; fi
  if [ -e "$RUNS/$ID" ]; then log "!!! $ID 폴더가 있는데 metrics.json 없음 = 실패한 실행. 반복 번호를 바꿔 다시(5.7절). 멈춤"; return 1; fi
  fits "$(est "$SF")" || { log "STOP_AT=$STOP_AT 전에 $ID(약 $(est "$SF")분)가 안 끝남. 멈춤"; return 2; }
  [ -n "${DRY:-}" ] && { log "(DRY) 실행 예정: $ID"; return 0; }
  wait_ac
  log "쿨다운 ${COOLDOWN}초 (발열 스로틀링 방지, 프로토콜 v2)"
  sleep "$COOLDOWN"
  wait_ac
  log "시작: $ID  [therm: $(pmset -g therm | grep -v '^Note' | tr '\n' ' ')]"
  caffeinate -dims docker compose exec -T client bash -c "source /m3/docker/m3_env.sh >/dev/null && m3one $SF 2 $REP $M" \
    > "$RUNS/queue_last.out" 2>&1
  local rc=$?
  (cd "$M3" && python3 analysis/record_run.py "$ID") | tee -a "$RUNS/queue.log"
  commit "$ID"
  if [ $rc -ne 0 ] || ! done_run "$ID"; then log "!!! $ID 실패 (exit $rc). 로그: runs/$ID.log. 멈춤"; return 1; fi
  on_ac || log "주의: $ID 끝날 때 배터리 전원이었음. 실행 중 전원이 빠졌다면 성능 비교에서 제외 검토"
  grep -q "^$ID,.*,yes,0,2,yes," "$M3/results/axis2_runs.csv" ||
    log "주의: $ID 가 timing_eligible=no (checks 실패 또는 executor 교체). 계속 진행, 분석에서 제외"
  return 0
}

mkdir -p "$RUNS"
log "큐 시작 (STOP_AT=${STOP_AT:-없음} DRY=${DRY:-})"
[ -n "${DRY:-}" ] || { preflight; stats_start; }
for step in "${QUEUE[@]}"; do
  set -- $step
  case $1 in
    load)
      if [ -f "$RUNS/hdfs_sf$2.txt" ] && cexec hdfs dfs -test -e "/tpcxai/sf$2/training/order.csv" 2>/dev/null; then
        log "건너뜀(적재됨): sf$2"; continue; fi
      [ -n "${DRY:-}" ] && { log "(DRY) 적재 예정: sf$2"; continue; }
      fits 20 || { log "STOP_AT 전에 sf$2 적재·워밍업이 안 끝남. 멈춤"; exit 0; }
      wait_ac
      log "적재: sf$2"
      caffeinate -dims docker compose exec -T client /m3/docker/m3_load.sh "$2" > "$RUNS/load_sf$2.log" 2>&1 ||
        { log "!!! sf$2 적재 실패. 로그: runs/load_sf$2.log. 멈춤"; exit 1; }
      mkdir -p "$M3/results/inputs" && cp "$RUNS/hdfs_sf$2.txt" "$M3/results/inputs/" ;;
    warm)
      if done_run "m3_sf$2_warmup"; then log "건너뜀(워밍업 완료): sf$2"; continue; fi
      [ -e "$RUNS/m3_sf$2_warmup" ] && { log "!!! m3_sf$2_warmup 실패 흔적. 폴더를 확인하고 지운 뒤 다시. 멈춤"; exit 1; }
      [ -n "${DRY:-}" ] && { log "(DRY) 워밍업 예정: sf$2"; continue; }
      wait_ac
      log "워밍업: sf$2"
      caffeinate -dims docker compose exec -T client bash -c "source /m3/docker/m3_env.sh >/dev/null && m3warm $2" \
        > "$RUNS/queue_last.out" 2>&1 || { log "!!! sf$2 워밍업 실패. 로그: runs/m3_sf$2_warmup.log. 멈춤"; exit 1; }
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
log "큐 완료"
