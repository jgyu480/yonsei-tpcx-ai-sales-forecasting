#!/bin/bash
# [once before the main runs] run the two tightest-memory settings once each to check for OOM (about 20 min)
#   bash scripts/02_smoke_test.sh
# Meanwhile, in another terminal: docker stats -> how close the containers come to the Docker limit (12 GB).
set -euo pipefail
cd "${WORK:-$HOME/m3work}/yonsei-tpcx-ai-sales-forecasting/M2"
S="docker compose exec -T -e MODES=separate client docker/m3_resource.sh"
$S yarn 4 1 1g 9
$S yarn 2 4 2g 9
echo
grep -h "checks failed" runs/m3_sf1_yarn_e4c1m1g_r9_separate.log runs/m3_sf1_yarn_e2c4m2g_r9_separate.log
echo "Passed if both lines show 'checks failed: 0'. These test runs (r9) are not used in the analysis:"
echo "  rm -rf runs/m3_*_r9_*"
