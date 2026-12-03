# M3 resource scaling

Runs **UC03 sales forecasting** and **UC08 shopping trip classification** at SF1. Both workloads use the
Order, Lineitem and Product join. `separate` mode joins in each workload; `shared` mode stores the join result
once and both workloads reuse it.

Resource scaling keeps the input at SF1 and changes the number of Spark executors, the cores per executor, or the
number of local threads. Data scaling is the other test (`M3/README.md`).

| Series | Settings | Purpose |
|---|---|---|
| Horizontal (scale-out) | 1, 2, 3, 4 executors × 1 core, 1 GB | effect of more executors of the same size |
| Vertical (scale-up) | 2 executors × 1, 2, 3, 4 cores, 2 GB | effect of more cores per executor |
| Local | one JVM, 1, 2, 4, 8 threads, 6 GB driver | single-process baseline without YARN |
| Join mode | 1 or 2 executors × 2 cores, 2 GB, both modes | separate vs shared at the same resources |
| Follow-up (3 GiB) | 1 executor × 2 cores, 3 GB, both modes | recheck shared, which was unstable at 2 GiB |

Thirteen settings ran in separate mode; two of them (1 and 2 executors × 2 cores) also ran in shared mode, which
gives 15 combinations of three runs each.

## Design decisions

- **Equal conditions for both modes.** M2's `run_cluster.sh` always ran shared first with `--reingest`, which made
  the M2 comparison unequal. `scripts/m3_resource.sh` reuses the clean tables in both modes, alternates the mode order
  by repeat (odd: separate first; even: shared first) and fixes shuffle partitions at 24, so that partitions do not
  change together with the resources (Spark's default here is total cores × 4).
- **One variable per series.** Horizontal keeps the executor size and changes the count; vertical keeps the count
  and changes the cores; local removes distribution. All three share total cores as the x-axis.
- **Join modes only where they matter.** UC08 training does not depend on the Spark setting, so running every
  setting in both modes would repeat the same minutes. Shared mode runs on the two join-mode settings only.
- **Executor memory fits a 16 GB laptop.** Docker gets 12 GB. After the daemons, the 3 GB driver and the YARN
  application master, about 4–5 GB remain for executors, and each executor also needs max(384 MB, 10%) overhead.
  Each series uses the largest size its biggest setting fits: 1 GB for horizontal (× 4) and 2 GB for vertical and
  the join-mode settings (× 2). The M2 setting of 4 GB × 2 does not fit on this machine. Spark spills instead of
  failing when memory is short, so spill is recorded.
- **Heterogeneous cores.** The M5 has 4 performance and 6 efficiency cores, and macOS decides where the Docker VM's
  threads run. Horizontal stops at 4 cores, where efficiency cores matter least; vertical and local go to 8 cores to
  show the bend. `powermetrics` records core-cluster activity instead of guessing.
- **Heat.** The laptop has no fan: a 120-second pause before each run, repeats in the outer loop, and the UC08
  training time watched as a heat indicator.
- **Expected result.** With UC08 training at 63–73% of work time in M2, Amdahl's law limits the whole-job speedup to
  about 1.4–1.6, and UC08 training should stay the same in every setting (a sanity check).

## Running the resource-scaling runs

Keep the team's `sf1_data.tar.gz` outside the repository and point `TARBALL` at it. On an Apple Silicon MacBook Air
(M5, 16 GB), Docker Desktop was set to 8 CPUs, 12 GB of memory and 2 GB of swap. The setup script makes a separate
working copy, checks out M2 at `2239421`, then checks, loads and warms up the data.

```bash
cd M3/resource_scaling
export WORK="$HOME/m3work"
export TARBALL="/path/to/sf1_data.tar.gz"
bash scripts/01_setup.sh
bash scripts/02_smoke_test.sh
bash scripts/03_run_night1.sh
bash scripts/04_run_night2.sh
bash scripts/05_collect.sh  # 41 analysed runs before the follow-up
```

Each of the two memory test runs must report `checks failed: 0`. Runs go one at a time. `07_rerun.sh` is the
follow-up: it remeasures the three runs in which an executor had been replaced and adds the third local repeat and
the P/E core observation. It needs the earlier results and macOS administrator rights.

```bash
bash scripts/07_rerun.sh
python3 -m pip install -r requirements.txt
REPORT_STABILITY=1 bash scripts/10_prepare_results.sh  # keep all 45 runs and summarize timing
python3 scripts/13_summarize_power.py \
  results/powermetrics_r7.log results/powermetrics_windows.csv results/power_summary.csv
```

### P/E core observation

`RERUN_PHASE=timing` runs only the replacement and third local repeats, and `RERUN_PHASE=power` runs only the P/E
core observation; run them in that order. `power_summary.csv` holds host-wide core-cluster activity during the r7
run windows, excluding the waits.

Spark preprocessing and total work time are compared separately. Work time includes model training, prediction and
scoring and excludes validation and the initial data load. Timing analysis excludes the local preparation run (r0),
the P/E core observation (r7) and the memory test (r9).

The SF1 archive, the raw data, the raw Spark event logs and the powermetrics logs are not in the repository.

Even after remeasurement, executor replacement recurred in e1c2 shared r2 and r3, so those two runs are left out of
the timing averages. 45 runs were recorded and 43 are timing samples; the `timing_eligible` column of the Spark
summary CSV records which.

[P/E core observation](power-analysis.md) · [observations per setting](results/power_summary.csv)

## Follow-up: 3 GiB executor heap

Targets the SF1 shared setting (1 executor, 2 cores) in which executor replacement recurred at 2 GiB. Docker memory
12 GiB, a 3 GiB driver and 24 shuffle partitions are unchanged. Once a shared trial run (r10) passes validation with
no executor replacement and no failed task, r11–r13 measure both modes, alternating per repeat. r10–r13 are kept
apart from the main timing summary.

Run from `M3/resource_scaling` with the SF1 cluster already prepared:

```bash
python3 -m pip install -r requirements.txt
bash scripts/14_memory_followup.sh
python3 scripts/15_summarize_memory.py \
  --runs "${WORK:-$HOME/m3work}/yonsei-tpcx-ai-sales-forecasting/M2/runs" \
  --output results/memory_followup
```

[3 GiB follow-up results](results/memory_followup/README.md)

## Spark event-log metrics

The resource-growth metrics planned in Milestone 1 (per-worker time, CPU, network transfer) and the separate-vs-shared items
(peak memory, temporary storage, correctness) are summarized from each run's Spark event log and `validation.json`.
Unpacking the compressed logs needs the `zstd` command.

```bash
python3 scripts/16_event_metrics.py \
  --runs "${WORK:-$HOME/m3work}/yonsei-tpcx-ai-sales-forecasting/M2/runs" \
  --output results/event_metrics
```

`run_metrics.csv` has one row per run, `worker_metrics.csv` one row per run and worker, `validation_summary.csv`
the validation results and model scores, and `summary_by_config.csv` the per-setting means of runs without a
replacement. The metrics cover Spark tasks only; UC08 training, which runs in a separate Python process, is not
included. The data-scaling analysis (`M3/analysis/event_metrics_axis2.py`) reuses this script.

## Scope and limits

The timing analysis uses 43 of the 45 runs, leaving out the two with executor replacement. The 8 P/E observation
runs and the 7 runs of the 3 GiB follow-up are reported separately.

The separate and shared runs of `e2c2m2g r1` were compared with M2's `tools/compare_runs.py`: all four prediction
files (UC03 and UC08, serving and scoring) were `same`. This comparison covers that pair of runs only.

Peak container memory of the client and workers was not recorded per setting. The executor memory metrics in the
Spark events are not the memory of a whole container. The follow-up runs in which UC08 was slower ran one after
another in the same batch with a 120-second wait before each run. The thermal-state log showed no warning, but clock
reduction or other programs during a run cannot be ruled out.
