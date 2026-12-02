"""Figures for the data-scaling axis and the two-axis summary (run from M3/ after summarize_axis2.py).

    python3 analysis/plot_axis2.py [path/to/summary_by_config.csv]

Writes figures/*.png. Axis 1 is resource scaling and axis 2 is data scaling. The resource-scaling summary is
read from resource_scaling/results/summary_by_config.csv unless another path is given.
"""
import csv
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

M3 = Path(__file__).resolve().parent.parent
RES, FIG = M3 / "results", M3 / "figures"
PRE, UC08, TOTAL, OTHER = "#257de0", "#f47230", "#00b894", "#b5b5b5"
SEP, SHR = "#257de0", "#f47230"
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
LIMIT_GIB = 15.84

plt.rcParams.update({
    "font.size": 11, "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2, "ytick.color": INK2,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.color": GRID,
    "grid.linewidth": 0.8, "axes.axisbelow": True, "legend.frameon": False, "savefig.dpi": 200,
    "savefig.bbox": "tight", "figure.facecolor": "white",
})


def read(path):
    with open(path) as f:
        return list(csv.DictReader(f))


def num(rows, key):
    return [float(r[key]) for r in rows]


def label_end(ax, x, y, text, color, dy=0):
    ax.annotate(text, (x, y), xytext=(6, dy), textcoords="offset points", va="center", color=INK, fontsize=10)
    ax.plot([x], [y], "o", color=color, ms=7, mec="white", mew=1.5, zorder=4)


def fig_scaling(sf):
    x = num(sf, "data_ratio")
    fig, ax = plt.subplots(figsize=(6.4, 4.4))
    ax.plot([1, 3], [1, 3], ls="--", lw=1.2, color=INK2, zorder=1)
    ax.text(2.35, 2.2, "linear (time ∝ data)", color=INK2, fontsize=9, rotation=0)
    series = [("uc08_train_s_ratio", "UC08 training", UC08, 0),
              ("work_seconds_ratio", "Total work", TOTAL, -2),
              ("preprocess_s_ratio", "Spark preprocessing", PRE, 0)]
    for key, name, color, dy in series:
        y = num(sf, key)
        ax.plot(x, y, "-o", lw=2, color=color, ms=7, mec="white", mew=1.5, label=name, zorder=3)
        label_end(ax, x[-1], y[-1], f"{name} {y[-1]:.2f}×", color, dy)
    ax.set_xticks(x, [f"SF{r['sf']}\n{float(r['data_ratio']):.2f}×" for r in sf])
    ax.set_xlim(0.85, 3.9)
    ax.set_ylim(0.8, 3.7)
    ax.set_xlabel("Training data relative to SF1 (orders)")
    ax.set_ylabel("Time relative to SF1")
    ax.legend(loc="upper left")
    ax.set_title("Data scaling: UC08 grows faster than the data", loc="left", fontsize=12, color=INK)
    save(fig, "axis2_01_scaling.png")


def fig_breakdown(sf):
    labels = [f"SF{r['sf']}" for r in sf]
    pre, uc, oth = num(sf, "preprocess_s_mean"), num(sf, "uc08_train_s_mean"), num(sf, "other_s_mean")
    fig, ax = plt.subplots(figsize=(6.4, 4.4))
    w = 0.55
    ax.bar(labels, pre, w, color=PRE, label="Spark preprocessing", edgecolor="white", lw=2)
    ax.bar(labels, uc, w, bottom=pre, color=UC08, label="UC08 training", edgecolor="white", lw=2)
    ax.bar(labels, oth, w, bottom=[a + b for a, b in zip(pre, uc)], color=OTHER,
           label="Other (UC03, predict, score)", edgecolor="white", lw=2)
    for i, r in enumerate(sf):
        tot = float(r["work_seconds_mean"])
        ax.text(i, tot + 25, f"{tot:.0f} s", ha="center", color=INK, fontsize=10)
        ax.text(i, pre[i] + uc[i] / 2, f"{float(r['uc08_share']) * 100:.0f}%", ha="center", va="center",
                color="white", fontsize=11, fontweight="bold")
    ax.set_ylabel("Work time (s, mean of 6 runs)")
    ax.set_ylim(0, 2150)
    ax.legend(loc="upper left")
    ax.set_title("Work time by stage (UC08 share inside the bar)", loc="left", fontsize=12, color=INK)
    save(fig, "axis2_02_breakdown.png")


def fig_modes(mode):
    sfs = sorted({int(r["sf"]) for r in mode})
    get = lambda s, m, k: float(next(r[k] for r in mode if int(r["sf"]) == s and r["mode"] == m))
    fig, ax = plt.subplots(figsize=(6.4, 4.4))
    w = 0.36
    for j, (m, color) in enumerate((("separate", SEP), ("shared", SHR))):
        xs = [i + (j - 0.5) * w for i in range(len(sfs))]
        ys = [get(s, m, "preprocess_s_mean") for s in sfs]
        es = [get(s, m, "preprocess_s_std") for s in sfs]
        ax.bar(xs, ys, w * 0.92, color=color, label=m, yerr=es, capsize=4, ecolor=INK2, error_kw={"lw": 1.2})
        for x, y, e in zip(xs, ys, es):
            ax.text(x, y + e + 4, f"{y:.0f}", ha="center", color=INK, fontsize=10)
    ax.set_xticks(range(len(sfs)), [f"SF{s}" for s in sfs])
    ax.set_ylabel("Spark preprocessing (s, mean ± std, n=3)")
    ax.set_ylim(0, 250)
    ax.legend(loc="upper left")
    ax.set_title("Separate vs shared: no consistent gain", loc="left", fontsize=12,
                 color=INK)
    save(fig, "axis2_03_modes.png")


def fig_memory(mem):
    x = num(mem, "data_ratio")
    client = num(mem, "client_peak_gib")
    worker = [max(a, b) for a, b in zip(num(mem, "worker1_peak_gib"), num(mem, "worker2_peak_gib"))]
    slope = (client[-1] - client[0]) / (x[-1] - x[0])
    x10, c10 = 4.743, client[0] + slope * (4.743 - x[0])
    fig, ax = plt.subplots(figsize=(6.4, 4.4))
    ax.axhline(LIMIT_GIB, color="#ec4647", lw=1.5, ls="--")
    ax.text(1.0, LIMIT_GIB + 0.4, f"Docker memory limit {LIMIT_GIB:.1f} GiB", color=INK, fontsize=9)
    ax.plot(x, client, "-o", color=UC08, lw=2, ms=7, mec="white", mew=1.5, label="client (Spark driver, UC08 model)")
    ax.plot([x[-1], x10], [client[-1], c10], ls=":", color=UC08, lw=2)
    ax.plot([x10], [c10], "o", ms=8, mfc="white", mec=UC08, mew=2)
    ax.annotate(f"SF10 (4.74×)\nlinear estimate ≈ {c10:.0f} GiB", (x10, c10), xytext=(-10, 10),
                textcoords="offset points", ha="right", color=INK, fontsize=9)
    ax.plot(x, worker, "-o", color=PRE, lw=2, ms=7, mec="white", mew=1.5, label="each worker (Spark executor)")
    for xi, yi in zip(x, client):
        ax.text(xi - 0.06, yi + 0.5, f"{yi:.1f}", ha="right", color=INK, fontsize=9)
    ax.set_xticks(x + [x10], [f"SF{r['sf']}\n{float(r['data_ratio']):.2f}×" for r in mem] + ["SF10\n4.74×"])
    ax.set_ylim(0, 20)
    ax.set_ylabel("Peak container memory (GiB)")
    ax.legend(loc="lower right")
    ax.set_title("Memory: only the UC08 client grows with data", loc="left", fontsize=12, color=INK)
    save(fig, "axis2_04_memory.png")


def draw_axis1(a1, axis1):
    so = [r for r in axis1 if r["series"] == "scale-out"]
    cores = num(so, "total_cores")
    a1.axhline(1, color=INK2, lw=1)
    for key, name, color in (("speedup_spark_preprocess", "Spark preprocessing", PRE),
                             ("speedup_work_total", "Total work", TOTAL)):
        y = num(so, key)
        a1.plot(cores, y, "-o", color=color, lw=2, ms=7, mec="white", mew=1.5, label=name)
        label_end(a1, cores[-1], y[-1], f"{y[-1]:.2f}×", color)
    uc = num(so, "uc08_train_mean")
    a1.plot(cores, [uc[0] / v for v in uc], "-o", color=UC08, lw=2, ms=7, mec="white", mew=1.5,
            label="UC08 training")
    label_end(a1, cores[-1], uc[0] / uc[-1], f"{uc[0] / uc[-1]:.2f}×", UC08, -6)
    a1.set_xticks(cores, [f"{int(c)}" for c in cores])
    a1.set_xlim(0.7, 4.8)
    a1.set_ylim(0.8, 2.2)
    a1.set_xlabel("Executor cores (scale-out, 1 core per executor)")
    a1.set_ylabel("Speedup vs 1 core (higher is better)")
    a1.set_title("Axis 1 · more resources, SF1 fixed", loc="left", fontsize=12, color=INK)
    a1.legend(loc="upper left")


def fig_axis1(axis1):
    fig, ax = plt.subplots(figsize=(6.4, 4.4))
    draw_axis1(ax, axis1)
    save(fig, "axis1_speedup.png")


def fig_two_axes(sf, axis1):
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.4))
    draw_axis1(a1, axis1)
    x = num(sf, "data_ratio")
    a2.plot([1, 3], [1, 3], ls="--", lw=1.2, color=INK2)
    a2.text(2.3, 2.12, "linear", color=INK2, fontsize=9)
    for key, name, color in (("preprocess_s_ratio", "Spark preprocessing", PRE),
                             ("work_seconds_ratio", "Total work", TOTAL),
                             ("uc08_train_s_ratio", "UC08 training", UC08)):
        y = num(sf, key)
        a2.plot(x, y, "-o", color=color, lw=2, ms=7, mec="white", mew=1.5, label=name)
        label_end(a2, x[-1], y[-1], f"{y[-1]:.2f}×", color)
    a2.set_xticks(x, [f"SF{r['sf']}\n{float(r['data_ratio']):.2f}×" for r in sf])
    a2.set_xlim(0.85, 3.5)
    a2.set_ylim(0.8, 3.7)
    a2.set_xlabel("Training data relative to SF1")
    a2.set_ylabel("Time relative to SF1 (lower is better)")
    a2.set_title("Axis 2 · more data, resources fixed", loc="left", fontsize=12, color=INK)
    a2.legend(loc="upper left")
    fig.tight_layout(w_pad=3)
    save(fig, "two_axes_summary.png")


def save(fig, name):
    FIG.mkdir(exist_ok=True)
    fig.savefig(FIG / name)
    plt.close(fig)
    print("wrote", (FIG / name).relative_to(M3))


def main():
    sf = read(RES / "axis2_summary_by_sf.csv")
    mode = read(RES / "axis2_summary_by_sf_mode.csv")
    fig_scaling(sf)
    fig_breakdown(sf)
    fig_modes(mode)
    if (RES / "axis2_memory_peak.csv").exists():
        fig_memory(read(RES / "axis2_memory_peak.csv"))
    axis1 = Path(sys.argv[1]) if len(sys.argv) > 1 else M3 / "resource_scaling" / "results" / "summary_by_config.csv"
    if axis1.exists():
        fig_axis1(read(axis1))
        fig_two_axes(sf, read(axis1))


if __name__ == "__main__":
    main()
