"""Create a report-ready Markdown table from a verified settings summary."""
import argparse
import csv
from pathlib import Path


def make_table(summary, report_stability_limit=False):
    with summary.open(newline="") as f:
        rows = list(csv.DictReader(f))
    yield "# Table 1. Work time and spill per SF1 setting"
    if any(int(row["n"]) != 3 for row in rows):
        yield ""
        if report_stability_limit:
            yield "**Stability limit.** Runs with a confirmed executor replacement are left out of the averages. n is the number of valid repeats per setting; no standard deviation is shown for n=1."
        else:
            yield "**Provisional.** Some settings have fewer than 3 repeats; no standard deviation is shown for n=1."
    yield ""
    yield "Times are in seconds and spill in MiB, as mean ± sample standard deviation."
    yield "Speedup is the mean time of the series baseline divided by the mean time of the setting."
    yield ""
    yield "| Series | Setting | Mode | Cores | n | Spark preprocessing (s) | UC08 training (s) | Work (s) | Preprocessing speedup | Work speedup | Disk spill (MiB) |"
    yield "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"
    for row in rows:
        def interval(metric):
            average = float(row[f"{metric}_mean"])
            spread = row[f"{metric}_std"]
            return f"{average:.1f} ± {float(spread):.1f}" if spread else f"{average:.1f}"
        yield (f"| {row['series']} | {row['config']} | {row['mode']} | {row['total_cores']} "
               f"| {row['n']} | {interval('spark_preprocess')} | {interval('uc08_train')} "
               f"| {interval('work_total')} | {float(row['speedup_spark_preprocess']):.2f}× "
               f"| {float(row['speedup_work_total']):.2f}× | {interval('spill_disk_MiB')} |")
    yield ""
    yield "The baseline is 1 core for scale-out and local and 2 cores for scale-up. The join-mode comparison uses 1 executor, separate, as its baseline."
    yield "The 2-executor separate setting of the join-mode comparison and the 4-core scale-up setting are the same runs."


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--report-stability-limit", action="store_true")
    args = parser.parse_args()
    args.output.write_text("\n".join(make_table(args.summary, args.report_stability_limit)) + "\n", encoding="utf-8")
