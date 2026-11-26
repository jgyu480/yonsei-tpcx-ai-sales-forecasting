"""2번 축 실행 기록 (Mac에서, M3/ 에서 실행).

    python3 analysis/record_run.py m3_sf1_yarn_e2c3m4g_r1_separate [더 많은 run_id ...]

실행마다:
  1. runs/<id>/{metrics.json, stages.csv, validation.json} -> results/<id>/  (M3_PLAN.md 5.7절)
  2. 이벤트 로그(.zstd)에서 SparkListenerExecutorAdded 수를 Mac의 zstd로 센다(컨테이너에 zstd 없음, 5.6절)
  3. results/axis2_runs.csv 에 한 줄 추가(같은 run_id가 있으면 갱신)
"""
import csv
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
        "checks_failed", "executors_added", "timing_eligible", "total_seconds", "work_seconds",
        "load_s", "preprocess_s", "train_s", "predict_s", "score_s", "uc08_train_s",
        "uc03_msle", "uc08_accuracy", "scores"]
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
    else:
        row["exit_ok"] = "no"
    exp = int(row["executors"] or 2)
    row["timing_eligible"] = "yes" if (row["exit_ok"] == "yes" and row["checks_failed"] == 0
                                       and isinstance(ex, int) and ex == exp) else "no"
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
              f"msle={r['uc03_msle']} acc={r['uc08_accuracy']} eligible={r['timing_eligible']}")
    with open(TABLE, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(sorted(rows.values(), key=lambda r: (int(r["sf"] or 0), int(r["rep"] or 0), r["run_id"])))


if __name__ == "__main__":
    main(sys.argv[1:])
