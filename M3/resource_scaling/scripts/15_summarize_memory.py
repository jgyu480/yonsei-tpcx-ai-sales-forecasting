"""Report the isolated SF1 3 GiB experiment without changing the original results."""
import argparse
import csv
import json
import runpy
from pathlib import Path
from statistics import mean, stdev

ROOT = Path(__file__).resolve().parents[1]
EVENTS = runpy.run_path(str(ROOT / "scripts/06_spark_event_summary.py"))


def load_run(runs, repeat, mode):
    path = runs / f"m3_sf1_yarn_e1c2m3g_r{repeat}_{mode}"
    event = EVENTS["summarize_run"](path)
    validation = json.loads((path / "validation.json").read_text())
    if validation["run_id"] != path.name:
        raise ValueError(f"Validation does not match {path.name}")
    with (path / "stages.csv").open(newline="") as f:
        work = [r for r in csv.DictReader(f) if r["kind"] == "work"]
    if not work or {r["run_id"] for r in work} != {path.name}:
        raise ValueError(f"Missing or mismatched stage times: {path.name}")
    return {
        "run_id": path.name,
        "repeat": repeat,
        "mode": mode,
        "validation_failed": validation["failed"],
        "executors_added": event["executors_added"],
        "peak_active_executors": event["peak_active_executors"],
        "failed_tasks": event["failed_tasks"],
        "eligible": int(validation["failed"] == 0 and event["failed_tasks"] == 0
                        and event["executors_added"] == event["peak_active_executors"] == 1),
        "spark_preprocess_s": round(sum(float(r["seconds"]) for r in work if r["phase"] == "preprocess"), 3),
        "work_s": round(sum(float(r["seconds"]) for r in work), 3),
        "spill_disk_MiB": event["spill_disk_MB"],
    }


def format_stat(rows, metric):
    values = [r[metric] for r in rows]
    if len(values) > 1:
        return f"{mean(values):.1f} ± {stdev(values):.1f}"
    return f"{values[0]:.1f}" if values else "—"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    pilot = load_run(args.runs, 10, "shared")
    formal = [load_run(args.runs, rep, mode) for rep in (11, 12, 13)
              for mode in ("separate", "shared")] if pilot["eligible"] else []
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / "runs.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(pilot))
        writer.writeheader()
        writer.writerows([pilot, *formal])

    contents = [
        "# SF1 follow-up: 3 GiB executor heap",
        "",
        "Docker 12 GiB, 1 executor × 2 cores, a 3 GiB driver and 24 shuffle partitions were kept.",
        f"The shared trial run {'passed' if pilot['eligible'] else 'did not pass'}: "
        f"{pilot['executors_added']} executor(s) registered, peak {pilot['peak_active_executors']}, "
        f"{pilot['failed_tasks']} failed task(s) and {pilot['validation_failed']} failed validation check(s).",
        "",
    ]
    if formal:
        contents.extend([
            "The trial run is left out of the averages. Values are mean ± sample standard deviation of runs that passed validation and the executor and task checks.",
            "",
            "| Mode | Completed | Passed validation | Replacements | Valid runs | Spark preprocessing (s) | Work (s) | Disk spill (MiB) |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ])
        for mode in ("separate", "shared"):
            observations = [r for r in formal if r["mode"] == mode]
            good = [r for r in observations if r["eligible"]]
            validation_passed = sum(r["validation_failed"] == 0 for r in observations)
            replacements = sum(r["executors_added"] > r["peak_active_executors"] for r in observations)
            stats = " | ".join(format_stat(good, key) for key in ("spark_preprocess_s", "work_s", "spill_disk_MiB"))
            contents.append(f"| {mode} | {len(observations)} | {validation_passed} | {replacements} | {len(good)} | {stats} |")
        contents.extend(["", "| Repeat | Work time, shared − separate (s) |",
                         "|---|---:|"])
        for rep in (11, 12, 13):
            paired = {r["mode"]: r for r in formal if r["repeat"] == rep and r["eligible"]}
            delta = f"{paired['shared']['work_s'] - paired['separate']['work_s']:+.1f}" if len(paired) == 2 else "not compared"
            contents.append(f"| {rep} | {delta} |")
    else:
        contents.append("The trial run did not meet the preset criteria, so the main runs were not made.")
    contents.extend(["", "These runs were made at a different time from the 2 GiB runs, so the difference is not read as an effect of the added memory alone. "
                     "The follow-up runs are not merged into the main timing summary or the P/E observation.", ""])
    (args.output / "README.md").write_text("\n".join(contents), encoding="utf-8")


if __name__ == "__main__":
    main()
