# M2 run records (SF1)

Run summaries behind the numbers in the M2 report. Prediction CSVs, model files and Spark event logs are not
included because of their size and the data license. Each folder holds `metrics.json` (run settings and stage
times), `stages.csv` and `validation.json` (checks and scores).

| Folder | Environment | Model libraries | Mode | Work time (s) | UC03 MSLE | UC08 accuracy | Failed checks |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `sf1_yarn_e2c3_kit_shared` | Docker cluster (YARN, 2 executors × 3 cores) | kit versions | shared | 354.249 | 4.0136 | 0.6934 | 0 |
| `sf1_yarn_e2c3_kit_separate` | same | kit versions | separate | 291.594 | 4.0136 | 0.6934 | 0 |
| `sf1_kit_shared_w2` | x86 2 cores, Spark local[2] | kit versions | shared | 1310.476 | 3.9526 | 0.6934 | 0 |
| `sf1_kit_separate_w2` | same | kit versions | separate | 1181.089 | 3.9526 | 0.6934 | 0 |
| `sf1_shared_w2` | same | current versions | shared | 1611.480 | 3.76 | 0.5668 | 1 (UC08 below threshold) |
| `sf1_separate_w2` | same | current versions | separate | 1497.694 | 3.76 | 0.5668 | 1 (UC08 below threshold) |
| `sf1_uc03_fill` | same | current versions | UC03 only, empty weeks filled with 0 | 78.974 | 3.9372 | - | 0 |

- `sf1_yarn_e2c3_kit_*.log`: console logs of the two cluster runs (2026-11-06).
- `compare_cluster_separate_vs_shared.txt`: output of `tools/compare_runs.py` for the two cluster runs. All four
  prediction files are `same` (UC08 classes identical, largest absolute difference of UC03 forecasts below 1e-6).
- UC03 seasonal models: with the kit versions all 517 pairs were fitted; with the current versions 39 pairs fell back
  to simple exponential smoothing (`uc03.train.model_kinds` in `validation.json`).
- Paths inside `metrics.json` of the x86 runs are from the development workspace and have been generalized.
