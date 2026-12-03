#!/bin/bash
# [once] get the code -> copy the SF1 data -> build the images -> load HDFS -> warm-up run (about 40 min)
#   bash scripts/01_setup.sh
# Settings (environment variables)
#   WORK     : working folder (default ~/m3work).
#   TARBALL  : SF1 archive (default: sf1_data.tar.gz in this folder). Used first if present.
#   SF1_SRC  : SF1 data folder used when there is no TARBALL (contains training/ serving/ scoring/)
#   SKIP_SHA=1 : skip the archive SHA-256 check (only if the archive was rebuilt)
#   WARM_MEM : warm-up executor memory (default 2g, for a 16 GB MacBook Air)
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
WORK="${WORK:-$HOME/m3work}"
TARBALL="${TARBALL:-$HERE/../sf1_data.tar.gz}"
SHA_EXPECTED=51366aeabf4ffeb4b57d30099c1ea14edc1d804a13cb8971879c9302d6e3c3aa   # sf1_data.tar.gz published with M2
SF1_SRC="${SF1_SRC:-}"
WARM_MEM="${WARM_MEM:-2g}"
COMMIT=2239421          # M2 code when the experiment was designed (2026-11-17). Every run uses this version.

mkdir -p "$WORK"; cd "$WORK"
if [ ! -d yonsei-tpcx-ai-sales-forecasting ]; then
  git clone https://github.com/jgyu480/yonsei-tpcx-ai-sales-forecasting.git
fi
cd yonsei-tpcx-ai-sales-forecasting
git checkout -q "$COMMIT"
cd M2

if [ ! -f data/sf1/training/lineitem.csv ]; then
  if [ -f "$TARBALL" ]; then
    if [ "${SKIP_SHA:-0}" != 1 ]; then
      echo "checking SHA-256: $TARBALL"
      GOT=$(shasum -a 256 "$TARBALL" | awk '{print $1}')
      if [ "$GOT" != "$SHA_EXPECTED" ]; then
        echo "SHA-256 mismatch: $GOT (expected $SHA_EXPECTED)"
        echo "The file is damaged or a different version. Check with the M2 team; if it is correct, rerun with SKIP_SHA=1."
        exit 1
      fi
    fi
    echo "unpacking: $TARBALL -> M2/ (creates data/sf1/)"
    tar -xzf "$TARBALL"
  else
    if [ -z "$SF1_SRC" ] || [ ! -d "$SF1_SRC" ]; then
      echo "SF1 data not found. Set TARBALL or SF1_SRC." >&2
      exit 1
    fi
    echo "copying SF1 data: $SF1_SRC -> data/sf1"
    mkdir -p data && cp -R "$SF1_SRC" data/sf1
  fi
fi
for f in training/lineitem.csv training/order.csv serving/lineitem.csv scoring/order_labels.csv; do
  [ -f "data/sf1/$f" ] || { echo "missing: data/sf1/$f  (see Running the resource-scaling runs in the README)"; exit 1; }
done

cp "$HERE/m3_resource.sh" docker/ && chmod +x docker/m3_resource.sh

docker compose build
docker compose up -d
docker compose exec -T client docker/load_hdfs.sh 1
docker compose exec -T client docker/run_cluster.sh 1 2 2 "$WARM_MEM"

echo
echo "=== warm-up scores (expected: two lines each of msle 4.01xx and accuracy 0.69xx) ==="
grep -h -E "msle|accuracy" runs/sf1_yarn_e2c2_kit_*.log
echo "next: bash scripts/02_smoke_test.sh"
