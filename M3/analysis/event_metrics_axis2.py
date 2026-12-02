"""M1 Table 5 engine metrics for the data-scaling runs (run from M3/).

    python3 analysis/event_metrics_axis2.py [resource_scaling/scripts/16_event_metrics.py]

Reuses summarize() and validation() from the resource-scaling extractor
(resource_scaling/scripts/16_event_metrics.py) so that both scaling tests report
the same columns: tasks, executor CPU time, remote shuffle (network), shuffle/input/output
bytes, disk spill, and engine peak memory.

Reads runs/<run_id>/spark-events (local only, not in git) for the timing-eligible v2 runs, so it can only be
rerun on the measurement machine; its outputs are committed.
Writes results/axis2_event_metrics.csv (one row per run) and
results/axis2_event_metrics_by_sf.csv (mean and sample std per SF and mode).
"""
import csv
import importlib.util
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

M3 = Path(__file__).resolve().parent.parent
RUNS, RES = M3 / "runs", M3 / "results"
KEYS = ["executor_cpu_s", "network_remote_shuffle_MiB", "shuffle_write_MiB", "input_MiB", "output_MiB",
        "spill_disk_MiB", "peak_exec_mem_MiB_max", "peak_heap_MiB_max", "tasks", "failed_tasks"]


def load_extractor(path):
    spec = importlib.util.spec_from_file_location("event_metrics", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(extractor):
    ex = load_extractor(extractor)
    with open(RES / "axis2_runs.csv") as f:
        runs = [r for r in csv.DictReader(f)
                if r["timing_eligible"] == "yes" and r["rep"] and int(r["rep"]) >= 11]
    rows = []
    for r in runs:
        metrics, _ = ex.summarize(RUNS / r["run_id"])
        if metrics is None:
            print("no event log:", r["run_id"])
            continue
        v = ex.validation(RUNS / r["run_id"]) or {}
        rows.append({"run_id": r["run_id"], "sf": int(r["sf"]), "mode": r["mode"], "rep": int(r["rep"]),
                     **metrics, "checks": v.get("checks"), "checks_failed": v.get("fail")})
    with open(RES / "axis2_event_metrics.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    groups = defaultdict(list)
    for r in rows:
        groups[(r["sf"], r["mode"])].append(r)
    out = []
    for (sf, mode), rs in sorted(groups.items()):
        row = {"sf": sf, "mode": mode, "n": len(rs)}
        for k in KEYS:
            vals = [float(x[k]) for x in rs]
            row[f"{k}_mean"] = round(st.mean(vals), 1)
            row[f"{k}_std"] = round(st.stdev(vals), 1) if len(vals) > 1 else ""
        out.append(row)
    with open(RES / "axis2_event_metrics_by_sf.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)
    print("wrote results/axis2_event_metrics.csv and results/axis2_event_metrics_by_sf.csv")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else M3 / "resource_scaling" / "scripts" / "16_event_metrics.py")
