#!/bin/bash
# [main runs 1/2] repeats 1 and 2: join-mode core + (1) scale-out + (2) scale-up  (about 4-5 hours)
#   bash scripts/03_run_night1.sh
# Before starting: power connected, other apps closed, low-power mode off, (optional) powermetrics in another terminal (see P/E core observation in the README)
set -euo pipefail
cd "${WORK:-$HOME/m3work}/yonsei-tpcx-ai-sales-forecasting/M2"
REPS="${REPS:-1 2}"
caffeinate -i bash -c '
set -euo pipefail
X="docker compose exec -T -e COOLDOWN=120 client docker/m3_resource.sh"
S="docker compose exec -T -e COOLDOWN=120 -e MODES=separate client docker/m3_resource.sh"
for R in '"$REPS"'; do
  echo "##### repeat $R start $(date "+%F %T")"
  $X yarn 1 2 2g $R; $X yarn 2 2 2g $R                                   # core (both modes)
  $S yarn 1 1 1g $R; $S yarn 2 1 1g $R; $S yarn 3 1 1g $R; $S yarn 4 1 1g $R   # ① scale-out
  $S yarn 2 1 2g $R; $S yarn 2 3 2g $R; $S yarn 2 4 2g $R                # (2) scale-up (e2c2 is shared with the core)
  pmset -g therm >> therm.log || true
done
echo "##### end $(date "+%F %T")"
' 2>&1 | tee -a m3_all.log
