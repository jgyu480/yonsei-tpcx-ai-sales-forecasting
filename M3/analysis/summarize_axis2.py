"""Summarize the data-scaling runs (run from M3/).

    python3 analysis/summarize_axis2.py

Inputs:  results/axis2_runs.csv (one row per run, written by record_run.py)
         results/docker_stats.csv (container memory sampled every 5 s by docker/m3_queue.sh)
Outputs: results/axis2_summary_by_sf.csv       mean and sample std per SF, both modes pooled, ratio to SF1
         results/axis2_summary_by_sf_mode.csv  the same per SF and mode
         results/axis2_memory_peak.csv         peak container memory per SF

Only timing-eligible runs from protocol v2 (rep >= 11) are used.
"""
import csv
import datetime as dt
import statistics as st
from collections import defaultdict
from pathlib import Path

M3 = Path(__file__).resolve().parent.parent
RES = M3 / "results"
STATS = RES / "docker_stats.csv"   # copied from runs/docker_stats.csv after the queue finished
TRAIN_ORDERS = {1: 5_200_000, 3: 9_006_664, 9: 15_600_000}
METRICS = ["work_seconds", "preprocess_s", "uc08_train_s", "train_s", "predict_s", "score_s"]


def eligible_runs():
    with open(RES / "axis2_runs.csv") as f:
        rows = [r for r in csv.DictReader(f)
                if r["timing_eligible"] == "yes" and r["rep"] and int(r["rep"]) >= 11]
    for r in rows:
        r["sf"] = int(r["sf"])
        for k in METRICS:
            r[k] = float(r[k])
        r["other_s"] = r["work_seconds"] - r["preprocess_s"] - r["uc08_train_s"]
    return rows


def summarize(groups, base=None):
    out = []
    for key, rs in sorted(groups.items()):
        sf = key[0]
        row = {"sf": sf, "train_orders": TRAIN_ORDERS[sf], "data_ratio": round(TRAIN_ORDERS[sf] / TRAIN_ORDERS[1], 3)}
        if len(key) > 1:
            row["mode"] = key[1]
        row["n"] = len(rs)
        for k in METRICS + ["other_s"]:
            v = [r[k] for r in rs]
            row[f"{k}_mean"] = round(st.mean(v), 2)
            row[f"{k}_std"] = round(st.stdev(v), 2) if len(v) > 1 else ""
        row["uc08_share"] = round(row["uc08_train_s_mean"] / row["work_seconds_mean"], 3)
        if base is not None:
            for k in ("work_seconds", "preprocess_s", "uc08_train_s"):
                row[f"{k}_ratio"] = round(row[f"{k}_mean"] / base[k], 3)
        out.append(row)
    return out


def write(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print("wrote", path.relative_to(M3))


def memory_peaks(rows):
    """Peak memory per container over each SF's run windows, plus the peak of the all-container sum."""
    to_ts = lambda s: dt.datetime.fromisoformat(s).replace(tzinfo=dt.timezone.utc).timestamp()
    windows = defaultdict(list)
    for r in rows:
        windows[r["sf"]].append((to_ts(r["started_at"]), to_ts(r["finished_at"])))

    def gib(text):
        text = text.strip()
        num = float("".join(c for c in text if c in "0123456789."))
        return num / 1024 if "MiB" in text else num / 1024 ** 2 if ("kB" in text or "KiB" in text) else num

    peak = defaultdict(lambda: defaultdict(float))
    total = defaultdict(lambda: defaultdict(float))
    with open(STATS) as f:
        for line in f:
            p = line.strip().split(",")
            if len(p) < 4:
                continue
            t, name, mem = int(p[0]), p[1].replace("tpcxai-", "").rsplit("-", 1)[0], gib(p[2].split("/")[0])
            for sf, ws in windows.items():
                if any(s <= t <= e for s, e in ws):
                    peak[sf][name] = max(peak[sf][name], mem)
                    total[sf][t] += mem
    out = []
    for sf in sorted(peak):
        row = {"sf": sf, "data_ratio": round(TRAIN_ORDERS[sf] / TRAIN_ORDERS[1], 3)}
        row.update({f"{k}_peak_gib": round(v, 2) for k, v in sorted(peak[sf].items())})
        row["all_containers_peak_gib"] = round(max(total[sf].values()), 2)
        out.append(row)
    return out


def main():
    rows = eligible_runs()
    by_sf, by_mode = defaultdict(list), defaultdict(list)
    for r in rows:
        by_sf[(r["sf"],)].append(r)
        by_mode[(r["sf"], r["mode"])].append(r)
    base = {k: st.mean(r[k] for r in by_sf[(1,)]) for k in ("work_seconds", "preprocess_s", "uc08_train_s")}
    write(RES / "axis2_summary_by_sf.csv", summarize(by_sf, base))
    write(RES / "axis2_summary_by_sf_mode.csv", summarize(by_mode))
    if STATS.exists():
        write(RES / "axis2_memory_peak.csv", memory_peaks(rows))
    else:
        print("results/docker_stats.csv not found: kept results/axis2_memory_peak.csv as is")


if __name__ == "__main__":
    main()
