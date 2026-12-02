# Team 7 M3: Performance Analysis with Scalability Tests

Scalability tests of the M2 pipeline (TPCx-AI UC03 sales forecasting and UC08 shopping trip classification on
HDFS, YARN, Hive and Spark). The pipeline code is the M2 code in `M2/` and is not changed here; M3 adds run
scripts, run records and analysis.

| Test | Held fixed | Changed | Folder |
|---|---|---|---|
| Resource scaling (axis 1) | SF1 data | executors (horizontal), cores per executor (vertical), local threads | `resource_scaling/` |
| Data scaling (axis 2) | cluster: 2 executors × 3 cores × 4 GB | data: SF1, SF3, SF9 | `datagen/`, `docker/`, `analysis/`, `results/` |

Both tests run separate and shared join modes, three repeats per setting, with mode order alternating and both modes
reusing the same cleaned tables.

## Folders

```
M3/
  README.md
  requirements.txt     Python packages for the analysis scripts
  resource_scaling/    resource-scaling runs, results and figures (see its README)
  datagen/             PDGF generation and validation scripts for SF1, SF3, SF9, SF10 and their records
  docker/              data-scaling runs: compose override, HDFS loading, run functions, run queue
  analysis/            data-scaling recording, summaries and figures
  results/             data-scaling run records and summaries (committed)
  figures/             data-scaling figures and the two-test summary
  m3data/  runs/       local data and raw run outputs (not in git)
```

The generated data is licensed by the TPC and is not in the repository. Raw run folders (`runs/`, with Spark
event logs) stay local; for every analysed run, `results/<run_id>/` keeps `metrics.json`, `stages.csv` and
`validation.json`.

## Data scaling: how to run

1. Generate the data with `datagen/gen_sf.sh <SF>` (see `datagen/README.md`) and place it in `M3/m3data/sf<SF>/`.
2. Start the M2 cluster with the M3 mount, from `M2/`:

   ```bash
   export COMPOSE_FILE=docker-compose.yml:../M3/docker/compose.m3.yml
   docker compose build && docker compose up -d
   ```

3. Run the queue on the host. It loads each SF into HDFS (`docker/m3_load.sh`), builds the clean tables once
   (`m3warm`), and runs SF1, SF3 and SF9 with repeats r11–r13, waiting 900 s before each run. Each run is recorded
   with `analysis/record_run.py` into `results/axis2_runs.csv` and `results/<run_id>/`, and container memory is
   sampled every 5 s into `runs/docker_stats.csv`.

   ```bash
   M3/docker/m3_queue.sh          # DRY=1 to list the steps, STOP_AT=HH:MM to stop in time
   ```

   Single runs can also be started inside the client container: `source /m3/docker/m3_env.sh`, then
   `m3run <SF> 2 <repeat> <mode first>`.

4. Summarize and plot, from `M3/`:

   ```bash
   python3 -m pip install -r requirements.txt
   cp runs/docker_stats.csv results/          # after the queue finishes
   python3 analysis/summarize_axis2.py        # summaries by SF and by SF and mode, peak memory
   python3 analysis/event_metrics_axis2.py    # Spark event-log metrics (needs runs/<run_id>/spark-events)
   python3 analysis/plot_axis2.py             # figures/
   ```

`summarize_axis2.py` and `plot_axis2.py` run from the committed files alone. `event_metrics_axis2.py` reads the
raw Spark event logs, which stay on the measurement machine; its outputs are committed.

## Results files

| File | Content |
|---|---|
| `results/axis2_runs.csv` | one row per data-scaling run: timing, scores, executor check, exclusion reason |
| `results/excluded_runs.csv` | runs excluded by hand (battery low-power mode) |
| `results/axis2_summary_by_sf.csv`, `results/axis2_summary_by_sf_mode.csv` | stage times (mean, sample std) and ratios to SF1 |
| `results/axis2_memory_peak.csv`, `results/docker_stats.csv` | peak container memory per SF and the raw 5-second samples |
| `results/axis2_event_metrics.csv`, `results/axis2_event_metrics_by_sf.csv` | executor CPU, remote shuffle, shuffle write, spill, tasks |
| `results/inputs/hdfs_sf<SF>.txt` | input size on HDFS per SF |
| `resource_scaling/results/` | resource-scaling summaries (see `resource_scaling/README.md`) |

Only protocol v2 runs (r11–r13) are used for timing. The first runs (r1–r3) started back to back and were slowed
by thermal throttling on the fanless laptop; they are kept in `axis2_runs.csv` with `timing_eligible = no`.
