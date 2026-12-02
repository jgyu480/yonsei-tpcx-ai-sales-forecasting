"""Record data-scaling runs (on the host, run from M3/).

    python3 analysis/record_run.py m3_sf1_yarn_e2c3m4g_r1_separate [more run_ids ...]

For each run:
  1. copy runs/<id>/{metrics.json, stages.csv, validation.json} -> results/<id>/
  2. count SparkListenerExecutorAdded events in the event log (.zstd) with the host's zstd
     (the container has no zstd); more executors than requested means one was replaced
  3. add one row to results/axis2_runs.csv (or update the row with the same run_id)
"""
import csv
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

M3 = Path(__file__).resolve().parent.parent
RUNS, RES = M3 / "runs", M3 / "results"
TABLE = RES / "axis2_runs.csv"
COLS = ["run_id", "sf", "mode", "rep", "executors", "started_at", "finished_at", "exit_ok",
        "checks_failed", "executors_added", "timing_eligible", "excluded_reason", "sleep_events", "battery", "total_seconds", "work_seconds",
        "load_s", "preprocess_s", "train_s", "predict_s", "score_s", "uc08_train_s",
        "uc03_msle", "uc08_accuracy", "scores"]
EXCLUDED = RES / "excluded_runs.csv"   # run_id,reason: runs excluded by hand (e.g. battery low-power mode)
_PM = None


def pm_events():
    """pmset -g log -> [(epoch, 'sleep'|'ac'|'batt')]. 'Entering Sleep/DarkWake' = the Mac slept (including a closed lid)."""
    global _PM
    if _PM is None:
        out = subprocess.run(["pmset", "-g", "log"], capture_output=True, text=True).stdout
        _PM = []
        for line in out.splitlines():
            try:
                t = dt.datetime.strptime(line[:25], "%Y-%m-%d %H:%M:%S %z").timestamp()
            except ValueError:
                continue
            if re.search(r"Entering (Sleep|DarkWake) state", line):
                _PM.append((t, "sleep"))
            m = re.search(r"Using (AC|Batt|BATT)", line)
            if m:
                _PM.append((t, "ac" if m[1] == "AC" else "batt"))
    return _PM


def power_check(started_at, finished_at):
    """Sleep events and battery use during a run window (naive UTC ISO times), including the state just before it."""
    s = dt.datetime.fromisoformat(started_at).replace(tzinfo=dt.timezone.utc).timestamp()
    e = dt.datetime.fromisoformat(finished_at).replace(tzinfo=dt.timezone.utc).timestamp()
    ev = pm_events()
    sleeps = sum(1 for t, k in ev if s <= t <= e and k == "sleep")
    before = [k for t, k in ev if t < s and k in ("ac", "batt")]
    batt = (before[-1:] == ["batt"]) or any(k == "batt" for t, k in ev if s <= t <= e)
    return sleeps, "yes" if batt else "no"


NAME = re.compile(r"m3_sf(?P<sf>\d+)_yarn_e(?P<ex>\d+)c\d+m\d+g_r(?P<rep>\d+)_(?P<mode>separate|shared)$")


def executors_added(run: Path):
    files = [f for f in (run / "spark-events").rglob("events_*") if f.is_file()]
    if not files:
        return ""
    n = 0
    for f in files:
        data = subprocess.run(["zstd", "-dc", str(f)], capture_output=True).stdout if f.suffix in (".zstd", ".zst") \
            else f.read_bytes()
        n += data.count(b'"Event":"SparkListenerExecutorAdded"')
    return n


def record(run_id: str) -> dict:
    run = RUNS / run_id
    out = RES / run_id
    out.mkdir(parents=True, exist_ok=True)
    for f in ("metrics.json", "stages.csv", "validation.json"):
        if (run / f).exists():
            shutil.copy2(run / f, out / f)
    row = dict.fromkeys(COLS, "")
    row["run_id"] = run_id
    m_name = NAME.match(run_id)
    if m_name:
        row.update(sf=m_name["sf"], mode=m_name["mode"], rep=m_name["rep"], executors=m_name["ex"])
    log = (RUNS / f"{run_id}.log").read_text(errors="replace") if (RUNS / f"{run_id}.log").exists() else ""
    scores = dict(re.findall(r"\[(?:ok|--|FAIL)\]\s+(uc0[38]\.score\.\w+)\s*=\s*([-\d.]+)", log))
    row["scores"] = ";".join(f"{k}={v}" for k, v in sorted(scores.items()))
    row["uc03_msle"] = scores.get("uc03.score.msle", "")
    row["uc08_accuracy"] = next((v for k, v in scores.items() if k.startswith("uc08") and "acc" in k), "")
    ex = executors_added(run)
    row["executors_added"] = ex
    mj = run / "metrics.json"
    if mj.exists():
        m = json.loads(mj.read_text())
        r = m["run"]
        ph = r.get("phase_seconds", {})
        tot = lambda key: round(sum(v for k, v in ph.items() if k.endswith("/" + key)), 3)
        row.update(started_at=r.get("started_at"), finished_at=r.get("finished_at"), exit_ok="yes",
                   checks_failed=r.get("checks_failed"), total_seconds=r.get("total_seconds"),
                   work_seconds=r.get("work_seconds"), load_s=tot("load"), preprocess_s=tot("preprocess"),
                   train_s=tot("train"), predict_s=tot("predict"), score_s=tot("score"))
        row["sf"] = row["sf"] or r.get("sf")
        row["uc08_train_s"] = round(sum(s["seconds"] for s in m["stages"]
                                        if s.get("stage", "").startswith("uc08") and s.get("phase") == "train"), 3)
        row["sleep_events"], row["battery"] = power_check(r["started_at"], r["finished_at"])
    else:
        row["exit_ok"] = "no"
    exp = int(row["executors"] or 2)
    reasons = []
    if EXCLUDED.exists():
        with open(EXCLUDED) as f:
            reasons += [x["reason"] for x in csv.DictReader(f) if x["run_id"] == run_id]
    if row["exit_ok"] != "yes":
        reasons.append("failed")
    elif row["checks_failed"] != 0:
        reasons.append("checks failed")
    if not (isinstance(ex, int) and ex == exp):
        reasons.append(f"executors_added={ex} (replaced)")
    if row["sleep_events"]:
        reasons.append(f"Mac sleep x{row['sleep_events']}")
    if row["battery"] == "yes":
        reasons.append("battery (low power mode)")
    reasons = list(dict.fromkeys(reasons))
    row["excluded_reason"] = "; ".join(reasons)
    row["timing_eligible"] = "no" if reasons else "yes"
    return row


def main(ids):
    RES.mkdir(exist_ok=True)
    rows = {}
    if TABLE.exists():
        with open(TABLE) as f:
            rows = {r["run_id"]: r for r in csv.DictReader(f)}
    for i in ids:
        rows[i] = record(i)
        r = rows[i]
        print(f"{i}: exit_ok={r['exit_ok']} checks_failed={r['checks_failed']} executors_added={r['executors_added']} "
              f"total={r['total_seconds']} preprocess={r['preprocess_s']} uc08_train={r['uc08_train_s']} "
              f"msle={r['uc03_msle']} acc={r['uc08_accuracy']} eligible={r['timing_eligible']} {r['excluded_reason']}")
    with open(TABLE, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(sorted(rows.values(), key=lambda r: (int(r["sf"] or 0), int(r["rep"] or 0), r["run_id"])))


if __name__ == "__main__":
    main(sys.argv[1:])
