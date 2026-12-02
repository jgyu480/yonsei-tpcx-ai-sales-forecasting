# SF1 follow-up: 3 GiB executor heap

Docker 12 GiB, 1 executor × 2 cores, a 3 GiB driver and 24 shuffle partitions were kept.
The shared trial run (r10) passed: 1 executor registered, peak 1, 0 failed tasks and 0 failed validation checks.

The trial run is left out of the averages. Values are mean ± sample standard deviation of runs that passed validation
and the executor and task checks.

| Mode | Completed | Passed validation | Replacements | Valid runs | Spark preprocessing (s) | UC08 training (s) | Work (s) | Disk spill (MiB) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| separate | 3 | 3 | 0 | 3 | 89.8 ± 5.0 | 333.2 ± 10.9 | 457.7 ± 12.1 | 230.8 ± 0.0 |
| shared | 3 | 3 | 0 | 3 | 91.0 ± 3.3 | 330.9 ± 19.4 | 456.9 ± 23.9 | 582.3 ± 30.9 |

| Repeat | Work time, shared − separate (s) |
|---|---:|
| 11 | -4.9 |
| 12 | -15.9 |
| 13 | +18.4 |

## UC08 training time drifted upward

In run order, UC08 training kept getting longer over the seven runs, while Spark preprocessing stayed at 86–95 s.

| Order | r10 shared | r11 separate | r11 shared | r12 separate | r12 shared | r13 separate | r13 shared |
|---|---:|---:|---:|---:|---:|---:|---:|
| UC08 training (s) | 291.2 | 322.2 | 315.4 | 333.5 | 324.6 | 343.9 | 352.6 |
| Spark preprocessing (s) | 88.6 | 87.9 | 89.4 | 95.4 | 88.8 | 86.0 | 94.8 |

- Almost all of the difference between the 3 GiB work time (about 457 s) and the 2 GiB single-executor separate runs
  (383.1 s) is UC08 training. Spark preprocessing was similar: 89.8 s and 88.5 s.
- The changing sign of the per-repeat mode difference also seems to come from this drift, so the modes are compared
  by Spark preprocessing time (91.0 s against 89.8 s, within one standard deviation).
- The cause was not identified. It matches the earlier batch effect in which only UC08 training became longer.

## Memory and spill (Spark event logs)

| Setting | Mode | Peak execution memory (MiB) | Estimated execution memory limit (MiB) | Disk spill (MiB) | Spark preprocessing (s) |
|---|---|---:|---:|---:|---:|
| 2 GiB | separate | 765 | 1,049 | 1,210.9 | 88.5 |
| 2 GiB | shared (n=1) | 928 | 1,049 | 866.5 | 81.0 |
| 3 GiB | separate | 1,248 | 1,663 | 230.8 | 89.8 |
| 3 GiB | shared | 1,472 | 1,663 | 582.3 | 91.0 |

The limit is the unified execution and storage memory under Spark's defaults (300 MiB reserved,
`spark.memory.fraction` 0.6). At 3 GiB, separate spilled about a fifth as much, but preprocessing time did not
change, so spill did not limit preprocessing at this size. Shared mode, which had repeated replacements at 2 GiB,
finished all four runs at 3 GiB (including the trial) without a replacement. This is consistent with the memory limit
causing the replacements, but the runs were made at a different time, so it is not established as an effect of the
added memory alone.

The follow-up runs are not merged into the main timing summary or the P/E observation. The `metrics.json`,
`stages.csv` and `validation.json` of each run are in [runs/](runs/).
