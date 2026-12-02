# P/E core observation

On the Apple M5 host, `powermetrics cpu_power` was sampled every 5 seconds from 20:54 to 22:11 KST on November 21.
The YARN scale-up series (2 executors × 2 GB with 1–4 cores per executor: e2c1m2g–e2c4m2g) and local mode with 1, 2,
4 and 8 threads ran once each, all in separate mode, 8 runs in total. Only samples entirely inside a run window are
used. In the CSV, E is the cluster of 6 efficiency cores and S is the log's label for the other cluster of 4
performance cores observed on this Mac. Cluster active-time share and frequency while active are sample means.

| Setting | Cores/threads | Samples | E active (%) | S active (%) | S frequency while active (MHz) |
|---|---:|---:|---:|---:|---:|
| YARN e2c1m2g | 2 | 88 | 68.65 | 99.48 | 3814.0 |
| YARN e2c2m2g | 4 | 81 | 76.34 | 99.75 | 3575.3 |
| YARN e2c3m2g | 6 | 82 | 81.94 | 99.86 | 3536.4 |
| YARN e2c4m2g | 8 | 85 | 83.48 | 99.74 | 3405.0 |
| Local | 1 | 106 | 59.48 | 99.79 | 3741.8 |
| Local | 2 | 97 | 66.80 | 99.85 | 3513.1 |
| Local | 4 | 92 | 76.72 | 99.78 | 3270.2 |
| Local | 8 | 91 | 81.61 | 99.84 | 3215.5 |

From 4 to 8 cores or threads, S stayed about 100% active, and the mean E active share rose from 76.34% to 83.48%
under YARN and from 76.72% to 81.61% in local mode. Over the same range, the mean S frequency while active fell in
both modes. This is consistent with the smaller preprocessing gains beyond 4 cores.

These values are host-wide, not per Spark task, and include UC08 training and background work. Active shares cannot
show which core a task ran on, and they do not establish that the lower frequency caused the bottleneck. The r7
observation runs are separate from the 43 timing samples.
