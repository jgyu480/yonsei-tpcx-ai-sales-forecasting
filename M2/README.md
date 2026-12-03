# Team 7 M2: TPCx-AI UC03 + UC08 pipeline

A PySpark + Hive pipeline that runs TPCx-AI **UC03 (weekly sales forecasting)** and **UC08 (shopping trip
classification)** from the raw CSV files to predictions and scores in one go. The same code runs on one machine
(`local`) and on a Hadoop cluster in Docker (HDFS + YARN, `--master yarn`). Processing rules follow the official
Python implementation in TPCx-AI Tools v2.0.0 (`UseCase03.py`, `UseCase08.py`); the differences are listed in
[Relation to the kit](#relation-to-the-kit).

## Result summary (SF1, Docker cluster, kit model libraries)

| | separate | shared | Threshold |
| --- | --- | --- | --- |
| UC03 MSLE | 4.01 | 4.01 | ≤ 5.4 (pass) |
| UC08 accuracy | 0.693 | 0.693 | ≥ 0.65 (pass) |
| Work time (validation excluded, `work_seconds`) | 292 s | 354 s (incl. 30 s loading) | |
| Total time (validation included) | 332 s | 377 s | |
| Preprocessing (train + serve + score) | 52 s | 73 s | |
| UC08 training (about 60–70% of work time) | 212 s | 221 s | |
| Failed checks | 0 | 0 | |

- Reports use work time (validation excluded). Separate mode reused the clean tables, so its loading took 0 s;
  without loading, shared mode took about 324 s.
- Environment: Docker on an Apple Silicon Mac, two HDFS DataNodes, Spark on YARN with 2 executors × 3 cores × 4 GB,
  3 GB driver. One run each.
- Both modes give the same scores; at SF1, storing the join result (shared) did not pay off
  (see [SF1 cluster results](#sf1-cluster-results)).
- UC08 passes only with the kit's model libraries (xgboost 1.7.3 and others); with current versions accuracy is 0.567
  (see [Development runs](#development-runs-cloud-workspace)).

## Folder layout

```
M2/
  run.py                 entry point (train -> serve -> score)
  src/common/            configuration (kit department and label lists, thresholds), SparkSession with Hive,
                         stage timer, model job runner
  src/prep/              raw load, cleaning and label split (ingest.py); join and separate/shared switch (join.py)
  src/uc03/              weekly aggregation, per-pair ETS training and serving, scoring (MSLE)
  src/uc08/              order features (Spark), XGBoost training and serving, scoring (accuracy)
  src/jobs/              model steps (UC03 ETS, UC08 XGBoost) run as separate Python processes
  src/checks/outputs.py  output file checks
  tools/                 fake data, run comparison, comparison with the kit logic and library versions
  docker/, docker-compose.yml   Hadoop cluster (HDFS + YARN) image, configuration and scripts
  requirements*.txt      packages for the pipeline / for the kit-version model environment
```

The kit code and the generated data are licensed by the TPC and bankmark and are not in the repository. Run
outputs (`runs/`) are not committed either; summaries of the M2 runs are in [`results/`](results/README.md).

## Installation (local mode)

- **Java 17 or 21** (required by Spark 4.0); check with `java -version`
- Python 3.10 or later

```bash
pip install -r requirements.txt
```

To reproduce the kit's results, create a second environment with the kit's library versions for the model steps
(see [Development runs](#development-runs-cloud-workspace)):

```bash
uv venv --python 3.9 kitenv
uv pip install --python kitenv/bin/python -r requirements-kit.txt
python run.py ... --model-python kitenv/bin/python
```

Local mode needs no separate Hadoop or Hive installation. It uses the Hive support built into PySpark
(`enableHiveSupport()`); table metadata goes to `metastore_db/` and table data to `warehouse/`.

## Quick run (fake data)

```bash
python tools/gen_fake_data.py --out data/fake
python run.py --data-dir data/fake --sf fake --mode shared
```

The fake data contains deliberate defects to exercise the checks (unmatched keys, duplicate products, bad dates),
so `checks failed: 2` is expected.

## Real data (TPCx-AI kit PDGF)

PDGF runs only on **x86 Linux with Java 8**. With Java 11 or later it fails with `ClassCastException`; on Apple
Silicon neither native execution (no JHDF5 library) nor amd64 emulation (Docker, hangs during initialization)
worked. The first run asks you to accept the PDGF license (Enter, then `YES`). The working directory must be the
kit's `data-gen/`.

The commands below use the same seeds and options as the kit driver (`driver/tpcxai-driver/data_generation.py`).
Change only `SF`. On x86 Linux with Docker, `docker/gen_data.sh <kit> <SF>` runs the same commands in a Java 8
container.

```bash
cd <kit>/data-gen
J=<java8>/bin/java
SF=1                      # 3, 10 ...
O="-l config/tpcxai-schema.xml -l config/tpcxai-generation.xml -ns"
T="order lineitem product store_dept"
R=<kit>/output/raw_data
run() { printf '\nYES\n' | $J -Djava.awt.headless=true -Xmx4g -jar ../lib/pdgf/pdgf.jar $O "$@"; }
run -sf $SF -sp MY_SEED 1234 -sp includeLabels 1.0 -sp TTVF 1.0 -s $T -output "\"$R/training/\""
run -sf $SF -sp SF_TRAINING $SF -sp MY_SEED 1235 -sp includeLabels 0.0 -sp TTVF 0.1 -s $T -output "\"$R/serving/\""
run -sf 1 -sp SF_TRAINING $SF -sp MY_SEED $((1234 + SF)) -sp includeLabels 2.0 -sp TTVF 0.1 -s $T order_weekly_sales -output "\"$R/scoring/\""
```

**What changes with SF** (same as the kit driver)

| | `-sf` | `SF_TRAINING` | `MY_SEED` | `TTVF` | Size |
| --- | --- | --- | --- | --- | --- |
| training | SF | (none) | 1234 | 1.0 | grows with SF |
| serving | SF | SF | 1235 | 0.1 | grows with SF |
| scoring | **always 1** | SF | **1234 + SF** | 0.1 | **independent of SF (520,000 orders, about 3.26 M line items)** |

- Scoring data is always generated with `-sf 1`. `SF_TRAINING` only moves the serving and scoring dates after the
  training period and does not change row counts (`START_YEAR_OFFSET` in `tpcxai-schema.xml`). The scoring seed is
  `1234 + SF`: 1235 for SF1, 1237 for SF3.
- **Meaning of SF**: here SF is the `-sf` value given to PDGF directly. The kit driver's `-sf` is a data volume in
  GB that the driver converts to a PDGF value (driver 1 -> 0.5, 3 -> 2.125, 10 -> 12.875; `get_estimated_sf_for_size`
  in `__main__.py`). The M2 SF1 is PDGF `-sf 1`, so it has 5,200,000 training orders, more than the specification's
  estimate of 3,676,955. M3 also uses PDGF values so that it stays comparable with M2.
- **Check**: running the container commands of `gen_data.sh` directly on x86 Linux with Temurin 8u432 gave SF1 files
  byte-identical (md5) to the 14 M2 SF1 files, and SF3 scoring had 520,000 orders over the same dates as SF1 scoring
  (2012-01-02 to 2013-12-29). The Docker part of `gen_data.sh` was not tested on x86.

Then run:

```bash
python run.py --data-dir <kit>/output/raw_data --sf 1 --mode shared --workers 4 --driver-memory 8g
```

- To give folders separately: `--train-dir`, `--serve-dir`, `--score-dir`.
- If the separator is not a comma, use `--sep '|'`. If column names differ, change only `SOURCE_SCHEMA` in
  `src/common/config.py`.

## Options

| Option | Default | Description |
| --- | --- | --- |
| `--mode` | shared | `separate`: UC03 and UC08 each join / `shared`: join once per folder, store as a Hive table, share it |
| `--master` | local | `yarn` runs on the Hadoop cluster (see [Hadoop cluster](#hadoop-cluster-docker-hdfs--yarn--hive)) |
| `--executors`, `--executor-cores`, `--executor-memory` | | YARN executor count, cores and memory |
| `--workers` | 2 | cores for Spark `local[N]` in local mode |
| `--driver-memory` | 4g | Spark driver memory |
| `--sf` | 1 | label used in run names and Hive database names (`sf1_clean` and so on) |
| `--workloads` | both | run only `uc03` or `uc08` |
| `--split-join-timing` | off | in shared mode, time the Order–Lineitem join and the Product join separately (adds an intermediate write) |
| `--fill-missing-weeks` | off | UC03: fill weeks without sales with 0 (the kit does not) |
| `--default-periods` | 52 | forecast weeks when store_dept has no `periods` |
| `--xgb-estimators` | 100 | UC08 trees (kit driver `--num-rounds 100`) |
| `--model-python` | current Python | Python for the model steps; a kit-version environment reproduces the kit's results |
| `--shuffle-partitions` | total cores × 4 (at least 8) | Spark shuffle partitions |
| `--warehouse`, `--runs-dir` | | Hive warehouse location and output folder |
| `--reingest` | off | reload from the raw files even if clean tables exist |
| `--run-id` | automatic | name of the output folder |

If clean tables already exist, loading is skipped and the data-quality results of that load are copied into the
new run's records.

## Outputs

```
runs/<run_id>/
  uc03/predictions.csv           serving predictions (store, department, date, weekly_sales)
  uc03/scoring_predictions.csv   scoring predictions (used for the score)
  uc08/predictions.csv           serving predictions (o_order_id, trip_type)
  uc08/scoring_predictions.csv   scoring predictions
  uc08/feature_columns.json      feature column order and dept_NNN -> department name
  metrics.json                   run settings, stage times, phase_seconds, shapes (rows and columns per stage)
  stages.csv                     stage times with pipeline and phase (easy to combine across runs)
  validation.json                every check (PASS / FAIL / INFO), including the scores
  spark-events/                  Spark event log (shuffle bytes, spill, task times)
```

Scores: `uc03.score.msle` (threshold ≤ 5.4) and `uc08.score.accuracy` (threshold ≥ 0.65), as in the kit's
`driver/dat/thresholds.yaml`.

## Data layers (Hive databases)

| Database | Tables | Unit |
| --- | --- | --- |
| `sf<N>_raw` | `{train,serve,score}_{order,lineitem,product,store_dept}` | external tables over the raw CSV (no copy) |
| `sf<N>_clean` | same names | typed Parquet with missing values and duplicate keys removed |
| `sf<N>_labels` | `train_order_labels`, `score_order_labels`, `score_store_dept_labels` | ground truth, kept apart from features |
| `sf<N>_joined` | `{split}_lineitem_joined` (+ `{split}_order_lineitem`) | one row per line item (shared mode) |
| `sf<N>_features` | `uc03_weekly_sales`, `uc03_models`, `uc08_{split}_order_features` | weekly sales / per-pair models / order features |

Check with `spark.sql("SHOW TABLES IN sf1_clean").show()`.

## Pipeline

```
train : raw CSV -ingest-> clean -join(Order ⋈ Lineitem ⋈ broadcast Product)-> joined
        joined -(store, department, Friday of the ISO week)-> weekly -ETS per pair-> uc03_models
        joined -(order_id)-> order features -XGBoost (hist)-> model
serve : store_dept (periods) + uc03_models -> uc03/predictions.csv
        serving order/lineitem/product -> features -> uc08/predictions.csv
score : same as serve on the scoring folder -> merge with the labels -> MSLE / accuracy
```

**UC08 memory**: the SF1 training matrix is 5.2 M orders × 77 columns with 37 classes, so the XGBoost gradient
buffer alone is about 1.5 GB. With the Spark JVM and XGBoost holding memory at the same time the process was killed
(OOM), so `run.py` (1) builds all feature tables with Spark, (2) stops Spark, and (3) a separate process in
`src/jobs/` reads the Parquet files with pyarrow and trains and predicts with a sparse matrix and `QuantileDMatrix`.
The algorithm and hyperparameters are the kit's. In cluster mode this process runs in the client container and
downloads the files from HDFS. The UC03 model runs in its own process while Spark is still up.

## Relation to the kit

The same as the kit:

- UC03: sum of quantity × price by store, department and ISO week, dated by the week's Friday; empty weeks are not
  filled. One `ExponentialSmoothing(seasonal="add", seasonal_periods=52)` per pair, forecasting `periods` weeks from
  the Friday after the pair's last week, negatives set to 0. Pairs without a model are skipped.
- UC08: scan_count, scan_count_abs, 7 one-hot weekdays, quantity sums for the kit's 68 departments in the kit's
  order. Trip type 14 is excluded and all labelled orders are used for training (no validation split).
  `XGBClassifier(tree_method="hist", objective="multi:softprob", n_estimators=100)`.
- Scoring: predictions and labels merged on the common key; MSLE (UC03) and accuracy (UC08).
- Check: compared with the kit's UC08 logic (`tools/kit_uc08_reference.py`), all 520,000 orders got the same
  prediction (agreement 1.0000).

Different from the kit:

- **ISO week year**: the kit puts late-December dates that belong to ISO week 1 into week 1 of the same year. We use
  the correct ISO week Friday and record the affected rows in `uc03.weekly.kit_year_bug_rows`.
- **Fallback when a seasonal fit fails**: the kit stops. We fall back to simple exponential smoothing, then to the
  last value, and record this in `uc03.train.model_kinds`.
- **Library versions**: the kit uses statsmodels 0.12.2, xgboost 1.7.3 and pandas 1.5.2. Results depend strongly on
  the versions, so the reported baseline uses the kit versions through `--model-python`; the default (current
  versions) is for comparison.
- **Engine**: the kit's Spark versions of UC03 and UC08 ship only as Scala jars (no source), so the Python
  implementation was reimplemented in PySpark.
- This is not an official TPCx-AI benchmark run, so no AIUCpm score is reported.

## Comparing runs

```bash
python tools/compare_runs.py runs/<separate run> runs/<shared run>   # phase totals, stage times, prediction match
python tools/compare_runs.py runs/*                                  # writes runs/all_stages.csv
python -m src.checks.outputs runs/<run_id>                           # recheck the outputs only
```

- Every stage has a pipeline (train/serve/score) and a phase (load/preprocess/train/predict/score/check). `check` is
  validation and is excluded from work time.
- For separate vs shared, the key values are the `train/preprocess`, `serve/preprocess` and `score/preprocess`
  totals. Loading is shared by both modes (0 when the clean tables are reused).
- In separate mode the join is inside the aggregation stages (`uc03_aggregate_weekly`, `uc08_features_*`) because
  Spark evaluates lazily.
- Runs with `--split-join-timing` add an intermediate write; use them only to time the two joins.
- Memory, spill and shuffle bytes: open `spark-events/` in the Spark History Server (`docker/history_server.sh`).
- `tools/compare_runs.py` reports predictions as `same` when UC08 classes match exactly and the largest absolute
  difference between UC03 forecasts is below 1e-6; missing files are skipped.

## Cautions

- **The Hive metastore is embedded in the driver (Derby)**, so only one process can use it at a time. Two runs in the
  same folder at once fail; measure one run at a time.
- The clean, joined and features tables of an SF are shared between runs and overwritten. Predictions and records
  stay in `runs/<run_id>`.
- The model libraries must be the kit versions: `run_cluster.sh` uses `/opt/kitenv`.
- Compare measurements only from the same machine under the same conditions. The same run took 1,181 s on a 2-core
  x86 machine and 292 s on the Mac cluster. Do not mix platforms either: with the same kit versions, UC03 forecasts
  differ between arm64 and x86 (MSLE 4.01 / 3.95).

## Development runs (cloud workspace)

x86, 2 cores, Spark `local[2]`. Results depend strongly on the model library versions, so both were run. Data
processing (Spark) is the same; only the model step differs. This machine differs from the cluster, so its times are
not comparable with the cluster's.

| | Kit versions (`--model-python`, baseline) | Current versions (default) |
| --- | --- | --- |
| Model libraries | Python 3.9, statsmodels 0.12.2, xgboost 1.7.3 | Python 3.13, statsmodels 0.15.0, xgboost 3.4.1 |
| UC03 MSLE (≤ 5.4) | **3.95** pass | 3.76 pass |
| UC03 failed seasonal fits | 0 pairs | 39 pairs (under 104 weeks -> simple exponential smoothing) |
| UC08 accuracy (≥ 0.65) | **0.693** pass | 0.567 fail |
| Work time shared / separate | 1,310 s / 1,181 s | 1,611 s / 1,498 s |
| Separate vs shared predictions | all 4 files identical | all 4 files identical |

- With the same features and hyperparameters, changing only the xgboost version changes 39% of the UC08 predictions
  (`tools/kit_versions_uc08.py`).
- Generated training rows: order 5,200,000 / lineitem 32,565,017 / product 1,000 / store_dept 748 (specification
  estimates 3,676,955 / 23,026,666 / 707 / 748). Serving and scoring: 520,000 orders and 3,261,300 line items each.
  The counts exceed the estimates because PDGF gets `-sf 1` directly (the kit driver's SF1 is PDGF `-sf 0.5`).
- With the same kit versions, UC03 MSLE differs slightly between x86 (3.95) and the Apple Silicon cluster (4.01),
  probably from floating-point differences; both pass.

### Limits of the UC03 scoring data

- Only 517 of the 748 requested pairs have training history: the generated Product table has 47 departments while
  store_dept requests 68. As in the kit, pairs without history are skipped, so 69% of the labels are scored.
- **The scoring labels (`store_dept_labels.csv`) are unrelated to the transactions.** The correlation of the log of
  per-pair median weekly sales with the training transactions is 0.00, and with the scoring transactions 0.00
  (517 pairs), because PDGF generates `order_weekly_sales` separately from orders and purchases. UC03 MSLE therefore
  reflects the generator's labels more than the model's quality.
- Empty-week experiment (`--fill-missing-weeks`, `tools/compare_uc03_fill.py`): filling the 110 empty weeks of 39
  pairs with 0 worsens MSLE from 3.76 to 3.94. Since the labels are unrelated to the transactions this is not a
  quality comparison, so the default follows the kit (no filling).

## Hadoop cluster (Docker, HDFS + YARN + Hive)

The same pipeline runs on the course's Hadoop tools. The code is the same; only `--master yarn` differs.

```
            ┌──────────── Docker network ───────────────┐
 client ──▶ │ namenode (HDFS)     resourcemanager (YARN) │
 run.py     │ worker1: DataNode + NodeManager            │
 (driver,   │ worker2: DataNode + NodeManager            │
  Hive metastore (Derby),                                │
  model jobs)└────────────────────────────────────────────┘
```

| Layer | Local mode | Cluster mode |
| --- | --- | --- |
| Storage | local disk | **HDFS** (2 DataNodes, replication 2) |
| Compute | Spark `local[N]` | **Spark on YARN** (2 executors, one per worker) |
| Catalog | embedded Hive metastore (Derby) | embedded Hive metastore (Derby, client container); warehouse on HDFS |
| Model step | separate process | same (downloads the HDFS files) |

### Running

You need Docker Desktop (Settings > Resources: at least 16 GB of memory; with the default, UC08 training is killed)
and the kit folder (`tpcx-ai-v2.0.0`). The image builds natively (arm64) on Apple Silicon. PDGF does not run on a
Mac, so prepare the data separately. Run everything from `M2/`.

```bash
# 1) data -> data/sf<SF>/{training,serving,scoring}
#    SF1: unpack sf1_data.tar.gz in M2/ (sha256 51366aeabf4ffeb4b57d30099c1ea14edc1d804a13cb8971879c9302d6e3c3aa)
#    other SFs: generate on x86 Linux with the PDGF commands above, then copy to data/sf<SF>/
docker/gen_data.sh ~/Downloads/tpcx-ai-v2.0.0 3     # x86 Linux with Docker only

# 2) build the image (first time, about 15 minutes) and start the cluster
docker compose build
docker compose up -d

# 3) load into HDFS (2-3 minutes for SF1)
docker compose exec client docker/load_hdfs.sh 1

# 4) run (shared, then separate; kit model libraries)
docker compose exec client docker/run_cluster.sh 1 2 3 4g    # [SF] [executors] [cores] [memory] [repeat]
```

- `run_cluster.sh` arguments: SF, executors, cores per executor, memory per executor, optional repeat number. A rerun
  with the same settings stops with `already exists`; give a repeat number, e.g. `docker/run_cluster.sh 1 2 3 4g 2`
  -> `..._r2_kit_shared`.
- SF1 (shared + separate) took about 12 minutes on a MacBook Pro (M4 Pro). Keep the laptop open while it runs.
- Results appear in `runs/sf1_yarn_e2c3_kit_shared/` and `runs/sf1_yarn_e2c3_kit_separate/` in the same format as
  local mode (the folder is shared with the host), followed by a comparison of the two runs. If the scores match
  `results/` (MSLE 4.01, accuracy 0.693), the environment is set up correctly.
- Web UIs: HDFS http://localhost:9870 (DataNodes, block locations), YARN http://localhost:8088 (applications,
  executor placement), Spark http://localhost:4040 (stages and shuffle while running).
- YARN resources per worker: `docker/hadoop-conf/yarn-site.xml` (6 GB, 4 vcores).
- Stop: `docker compose down` (keeps data); remove everything: `docker compose down -v`.
- Only Apple Silicon Macs were tested. The image is set up to build on x86 but this was not checked.
- **Data generation**: `docker/gen_data.sh` runs PDGF in an amd64 + Java 8 container. On Apple Silicon, PDGF hung
  during initialization under this emulation, so the M2 SF1 data was generated on x86 Linux with Java 8 using the
  commands above and copied to `data/sf1/`.

### Metastore

`docker-compose.yml` contains a PostgreSQL container (`metastore-db`) and a setting that uses it
(`TPCXAI_METASTORE_URL`), but it is left empty because the setup is experimental. The metastore is embedded in the
client's Spark driver as Derby. Table data is on HDFS, so results are not affected, but removing the client container
loses the table list and several runs cannot use the metastore at once.

### SF1 cluster results

2 executors × 3 cores × 4 GB, kit model libraries, one run each.

| Stage (s) | separate | shared |
| --- | --- | --- |
| Loading | 0 (clean tables reused) | 30 |
| Join and store | (inside aggregation) | 16 |
| UC03 aggregation + training | 13 | 10 |
| UC08 features | 43 | 53 |
| UC08 training | 212 | 221 |
| Prediction + scoring | 24 | 24 |
| Work time (validation excluded) | 292 | 354 |
| Total (validation 34 s / 17 s, Spark start-up and so on included) | 332 | 377 |

- Preprocessing totals were 52 s (separate) and 73 s (shared), so storing and reusing the join result did not pay
  off at SF1. The comparison was not under equal conditions: shared ran first and loaded the data from scratch, and
  each mode ran once. M3 repeats it with equal loading and cache conditions.
- UC08 training is about 60–70% of work time (separate 73%, shared 63%). It runs in a single process outside Spark;
  M3 measures how it behaves with more executors and more data.
