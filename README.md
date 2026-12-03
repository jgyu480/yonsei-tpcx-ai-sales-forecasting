# TPCx-AI UC03 Sales Forecasting + UC08 Trip Classification on Hadoop and Spark

Team 7 project for the 2026 Fall Big Data course at Yonsei University. We built an end-to-end pipeline for two
TPCx-AI workloads on HDFS, YARN, Hive and Spark, and measured how it scales.

| Milestone | Deliverable | In this repository |
|---|---|---|
| M1 — Target Data + Workload Analysis | report | workload description below |
| M2 — System Architecture Design & Build | report + presentation | [`M2/`](M2/README.md): pipeline code and Docker cluster |
| M3 — Performance Analysis with Scalability Test | report + presentation | [`M3/`](M3/README.md): scaling tests, results and analysis |

Results in this repository are course measurements, not an official TPCx-AI benchmark result or AIUCpm score.

## Workloads

Both workloads come from the [TPCx-AI v2.0.0 specification](https://www.tpc.org/TPC_Documents_Current_Versions/pdf/TPCx-AI_v2.0.0.pdf)
and its Python reference implementation (TPCx-AI Tools v2.0.0, `UseCase03.py` and `UseCase08.py`).

| | UC03 Sales Forecasting | UC08 Trip Classification |
|---|---|---|
| Task | forecast weekly sales per store and department, up to 52 weeks ahead | classify the shopping trip type of each order |
| Unit of output | one row per store, department and week | one row per order |
| Model (kit) | one `ExponentialSmoothing` per store–department pair, additive seasonality, 52-week period | `XGBClassifier(tree_method="hist", objective="multi:softprob", n_estimators=100)` |
| Quality threshold | MSLE ≤ 5.4 | accuracy ≥ 0.65 |

### Input data

| File / table | Main columns | Role | SF1 rows (spec estimate / generated) |
|---|---|---|---:|
| `order.csv` / Order | `o_order_id`, `date`, `store`, `weekday`, `trip_type` | date and store of an order; UC08 label | 3,676,955 / 5,200,000 |
| `lineitem.csv` / Lineitem | `li_order_id`, `li_product_id`, `quantity`, `price` | products, quantities and prices per order | 23,026,666 / 32,565,017 |
| `product.csv` / Product | `p_product_id`, `department` | department of each product | 707 / 1,000 |
| `store_dept.csv` / Store_dept | `store`, `department`, `periods` | UC03 forecast requests (pairs and number of weeks) | 748 / 748 |

A line item has no date, store or department, so both workloads first join every line item with its order
(`Order.o_order_id = Lineitem.li_order_id`) and its product (`Lineitem.li_product_id = Product.p_product_id`).
Store_dept is not joined during training; it only lists the pairs to forecast. The generated SF1 data is larger than
the specification's estimate because the team gives PDGF `-sf 1` directly (see [`M2/README.md`](M2/README.md)).

### Processing

- **UC03**: compute `quantity × price` per line item, sum by store, department and ISO week (dated by the week's
  Friday), fit one exponential smoothing model per pair, forecast `periods` weeks from the week after the pair's
  last week, and clip negative forecasts to zero.
- **UC08**: group line items by order into 77 features (sum of quantities, sum of absolute quantities, 7 weekday
  indicators, quantities for each of the kit's 68 departments), drop trip type 14 from training as the kit does,
  and train XGBoost. The label `trip_type` is kept apart from the features.
- **Phases**: models are trained on the training folder, applied to the serving folder, and scored on the scoring
  folder against the generator's labels.

### Notes on the sources

- The specification's UC03 description names SARIMA and its quality table lists "forecast accuracy ≤ 5.4"; the
  kit's Python code fits `ExponentialSmoothing` and the TPCx-AI paper (Brücke et al., PVLDB 2023) reports MSLE. We
  follow the kit code and use MSLE.
- The kit's Spark versions of UC03 and UC08 ship only as compiled Scala classes, so the pipeline reimplements the
  Python logic in PySpark. Differences from the kit (ISO week fix, fallback when a seasonal fit fails) are listed in
  [`M2/README.md`](M2/README.md#relation-to-the-kit).

Specification pages: tables and columns (p. 20), row estimates per SF (p. 23), UC03 (p. 25), UC08 (p. 28),
quality thresholds (p. 43), UC03 and UC08 run settings (pp. 71, 73).

## Architecture

```
PDGF CSV ──> Spark on YARN (2 workers) ─────────────────────────────> client (single Python processes)
             load & clean ─> join Order⋈Lineitem⋈Product ─> features    UC03 ExponentialSmoothing
             Hive tables on HDFS between steps                          UC08 XGBoost (after Spark stops)
                                                                        ─> predictions, MSLE / accuracy
```

- **Storage**: HDFS (NameNode, two DataNodes, replication 2). **Compute**: Spark 4.0 on YARN. **Catalog**: Hive
  metastore (embedded Derby). Five Hive databases per scale factor: `sf<N>_raw`, `sf<N>_clean`, `sf<N>_labels`,
  `sf<N>_joined`, `sf<N>_features`.
- **Join modes**: `separate` (each workload joins on its own) or `shared` (join once, store the result as a Hive
  table, both workloads read it).
- UC08 training runs in a separate process after the Spark JVM stops, because the Spark driver and XGBoost together
  exceeded the memory at SF1.

## Quick start

Everything runs in Docker on one machine (Docker Desktop with at least 16 GB of memory). The TPCx-AI data is
licensed by the TPC and is not in the repository; generate it with the kit's PDGF generator on x86 Linux with
Java 8 (commands in [`M2/README.md`](M2/README.md#real-data-tpcx-ai-kit-pdgf)) and place it in `M2/data/sf1/`.

```bash
cd M2
docker compose build                                         # first time, about 15 minutes
docker compose up -d                                         # start HDFS, YARN and the client
docker compose exec client docker/load_hdfs.sh 1             # load SF1 into HDFS
docker compose exec client docker/run_cluster.sh 1 2 3 4g    # shared and separate runs, kit model libraries
```

Arguments of `run_cluster.sh`: scale factor, executors, cores per executor, memory per executor, optional repeat
number. Results go to `M2/runs/<run_id>/`. Web UIs: HDFS http://localhost:9870, YARN http://localhost:8088,
Spark http://localhost:4040. Local mode without the cluster and all `run.py` options are in [`M2/README.md`](M2/README.md).

The M3 scalability tests are described in [`M3/README.md`](M3/README.md) (data scaling) and
[`M3/resource_scaling/README.md`](M3/resource_scaling/README.md) (resource scaling).

## Main results

| | Result |
|---|---|
| M2, SF1 on the Docker cluster | UC03 MSLE 4.01, UC08 accuracy 0.693 (both pass); UC08 training is 63–73% of work time |
| M3 resource scaling (SF1) | Spark preprocessing up to 1.93× faster with more executors; whole job at most 1.18×, because UC08 training stays at about 265–300 s |
| M3 data scaling (SF1 → SF9, 3× orders) | Spark preprocessing 1.96×, UC03 training 1.14×, UC08 training 3.43× longer; UC08 share of work time 75% → 85%; client memory 3.9 → 11.4 GiB |
| M3 separate vs shared | shared cuts network shuffle by about 60% but not the time; separate stays the default |

The bottleneck of the pipeline is UC08 training, which runs in a single process outside Spark.

## Repository layout

```
README.md      this file
M2/            pipeline code (run.py, src/), Docker cluster, tools, M2 run records
M3/            scalability tests: resource_scaling/, data generation, data-scaling runs, analysis, results
```
