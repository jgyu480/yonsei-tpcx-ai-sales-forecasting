#!/bin/bash
# Inside the client container: upload M3 data (/m3/m3data/sf<SF>) to HDFS /tpcxai/sf<SF>.
# Same commands as M2/docker/load_hdfs.sh; only the source folder differs (M2 uses /workspace/data/sf<SF>).
# The HDFS path is the same, so the run.py argument (--data-dir hdfs://namenode:9000/tpcxai/sf<SF>) matches M2.
#   docker compose exec client /m3/docker/m3_load.sh <SF>
set -euo pipefail
SF="${1:?usage: m3_load.sh <SF>}"
SRC="/m3/m3data/sf${SF}"
DST="/tpcxai/sf${SF}"
OUT=/m3/runs; mkdir -p "$OUT"

for f in training/order.csv training/lineitem.csv serving/order.csv scoring/order_labels.csv; do
  [ -f "$SRC/$f" ] || { echo "missing: $SRC/$f (copy the generated data to M3/m3data/sf$SF first)"; exit 1; }
done

echo "waiting for 2 live DataNodes ..."
until [ "$(hdfs dfsadmin -report 2>/dev/null | grep -c '^Name:')" -ge 2 ]; do sleep 3; done
hdfs dfs -mkdir -p "$DST" /user/hive/warehouse /user/root /spark

echo "uploading $SRC -> hdfs://namenode:9000$DST  ($(date '+%F %T'))"
time hdfs dfs -put -f "$SRC/training" "$SRC/serving" "$SRC/scoring" "$DST/"

# Spark jars for the YARN containers (same as M2)
J="$(python3 -c 'import pyspark, os; print(os.path.dirname(pyspark.__file__))')/jars"
(cd "$J" && zip -q -r /tmp/spark-jars.zip .)
hdfs dfs -put -f /tmp/spark-jars.zip /spark/spark-jars.zip

# Record the input size
{ date '+%F %T'; hdfs dfs -du "$DST/*"; hdfs dfs -du -s -h "$DST"; } | tee "$OUT/hdfs_sf${SF}.txt"
hdfs dfsadmin -report | grep -E "^Name:|DFS Used:|DFS Remaining:" | head -9
