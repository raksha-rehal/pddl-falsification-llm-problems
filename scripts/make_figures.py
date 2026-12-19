"""Figures of the final report, drawn from the result tables. Writes results/figures/*.pdf.

Usage: python scripts/make_figures.py   (needs matplotlib)
"""
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "figures"
BLUE, ORANGE, GRAY, INK, MUTED = "#257de0", "#f47230", "#c4c4c4", "#191919", "#666666"
plt.rcParams.update({"font.family": "sans-serif", "font.size": 8, "axes.edgecolor": MUTED, "text.color": INK,
                     "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK, "pdf.fonttype": 42})


def read(p):
    with open(ROOT / "results" / p) as f:
        return list(csv.DictReader(f))


def clean(ax):
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(length=0)
    ax.set_axisbelow(True)
    ax.grid(axis="x", color="#e6e6e6", lw=0.6)


def rates():
    rows = {(r["run"], r["variant"]): r for r in read("rq1/main_table.csv")}
    base = [float(r["nontrivial_rate"]) for r in read("rq1/baseline_random.csv")]
    base = 100 * sum(base) / len(base)
    runs = [("qwen3.8-27b_thinking", "Qwen, thinking"), ("gemma-4-31b_thinking", "Gemma, thinking"),
            ("qwen3.8-27b_thinking_noplan", "Qwen, thinking,\nplan hidden"),
            ("gemma-4-31b_nothinking", "Gemma, no thinking"), ("qwen3.8-27b_nothinking", "Qwen, no thinking"),
            ("qwen3.8-27b_nothinking_noplan", "Qwen, no thinking,\nplan hidden")]
    fig, ax = plt.subplots(figsize=(3.45, 2.45))
    for var, color, dy, marker, name in (("zero_shot", BLUE, -.16, "o", "Zero-shot"), ("few_shot", ORANGE, .16, "s", "Few-shot")):
        for y, (run, _) in enumerate(runs):
            r = rows[run, var]
            p, lo, hi = float(r["nontrivial_failure"]), float(r["ci_lo"]), float(r["ci_hi"])
            ax.plot([lo, hi], [y + dy] * 2, color=color, lw=1.5, solid_capstyle="round")
            ax.plot(p, y + dy, marker, color=color, ms=5, mec="white", mew=.6, label=name if y == 0 else None)
    ax.axvline(base, color=MUTED, lw=1, ls=(0, (4, 2)))
    ax.text(base - 1, -0.62, f"random edit {base:.0f}%", color=MUTED, fontsize=7, ha="right", va="center")
    ax.set_yticks(range(len(runs)), [n for _, n in runs])
    ax.set_ylim(len(runs) - .5, -.9)
    ax.set_xlim(20, 101)
    ax.set_xlabel("Non-trivial failure rate (%)")
    clean(ax)
    ax.legend(frameon=False, loc="lower right", bbox_to_anchor=(1.0, 1.0), ncol=2, fontsize=7, handletextpad=.3,
              borderaxespad=0, columnspacing=1)
    fig.savefig(OUT / "rq1_rates.pdf", bbox_inches="tight", pad_inches=.02)


def recovery():
    names = {"remove visible used by communicate": "Lander link removed", "remove in_sun where plan recharges": "Recharge point in shadow",
             "lower energy below plan need": "Energy below plan need", "remove on_board used by plan": "Camera removed",
             "remove equipped_for_imaging used by plan": "Imaging ability removed", "remove equipped_for_soil_analysis used by plan": "Soil instrument removed",
             "remove can_traverse used by plan": "Path link removed", "remove equipped_for_rock_analysis used by plan": "Rock instrument removed",
             "remove at_soil_sample used by plan": "Soil sample moved", "remove at_rock_sample used by plan": "Rock sample moved"}
    rows = [r for r in read("rq2/feature_table.csv") if r["feature"] in names]
    assert len(rows) == len(names)
    rows.sort(key=lambda r: (-int(r["recoverable"]) / int(r["causal_answers"]), -int(r["causal_answers"])))
    fig, ax = plt.subplots(figsize=(3.45, 2.5))
    for y, r in enumerate(rows):
        left, n = 0, int(r["causal_answers"])
        for key, color in (("recoverable", BLUE), ("unrecoverable", ORANGE), ("unknown", GRAY)):
            w = 100 * int(r[key]) / n
            ax.barh(y, w, left=left, color=color, height=.62, edgecolor="white", lw=1, label=key.capitalize() if y == 0 else None)
            if w >= 14:
                ax.text(left + w / 2, y, f"{w:.0f}", ha="center", va="center", fontsize=6.5, color=INK if color == GRAY else "white")
            left += w
    ax.set_yticks(range(len(rows)), [f"{names[r['feature']]} ({r['causal_answers']})" for r in rows])
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.set_xlabel("Share of failing answers (%)")
    clean(ax)
    h = [plt.Rectangle((0, 0), 1, 1, color=c) for c in (BLUE, ORANGE, GRAY)]
    ax.legend(h, ["Recoverable", "Unrecoverable", "Unknown"], frameon=False, ncol=3, fontsize=7, loc="lower right",
              bbox_to_anchor=(1.0, 1.0), borderaxespad=0, handlelength=1, columnspacing=1, handletextpad=.4)
    fig.savefig(OUT / "rq2_recovery.pdf", bbox_inches="tight", pad_inches=.02)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    rates()
    recovery()
    print("wrote", *sorted(p.name for p in OUT.glob("*.pdf")))
