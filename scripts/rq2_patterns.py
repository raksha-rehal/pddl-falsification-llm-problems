"""RQ2 steps 3 and 5: rank the perturbation features by how much they cause failures, and mark
whether those failures are recoverable by replanning.

Input:  results/rq2/features.csv (steps 1-2) and results/rq2/replan.csv (step 4).
Output (results/rq2/):
  feature_table.{csv,tex}   one row per feature that caused at least one failure, ranked by the
                            number of failing answers it caused: share of all failures, the
                            categories it came from, the actions where the plan first failed,
                            how far into the plan it failed, and recoverable / unrecoverable /
                            unknown counts
  ineffective.csv           features that never caused a failure (changes that broke nothing)
  category_recovery.csv     recoverability per requested category and thinking mode
All valid answers from all runs are used, except those for the few-shot source (HELD_OUT). An answer whose failure has several causal changes
counts once for each of its causal features.

Usage: python scripts/rq2_patterns.py
"""
import csv
import statistics as st
from collections import Counter, defaultdict
from pathlib import Path

from pddl_utils import HELD_OUT

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "rq2"
STATUSES = ("recoverable", "unrecoverable", "unknown")


def main():
    feats = [f for f in csv.DictReader(open(OUT / "features.csv")) if f["instance"] != HELD_OUT]
    status = {(r["run"], r["job_id"]): r["status"] for r in csv.DictReader(open(OUT / "replan.csv"))}
    failing = {(f["run"], f["job_id"]) for f in feats if f["plan_fails"] == "True"}

    # ---- feature table -------------------------------------------------------------------------
    by = defaultdict(list)
    for f in feats:
        by[f["feature"]].append(f)
    table, ineffective = [], []
    for feat, rows in by.items():
        causal = [f for f in rows if f["causal"] == "True"]
        answers = {(f["run"], f["job_id"]): f for f in causal}
        if not answers:
            ineffective.append({"feature": feat, "n_changes": len(rows),
                                "categories": "; ".join(f"{k} {v}" for k, v in
                                                        Counter(f["category"] for f in rows).most_common())})
            continue
        rec = Counter(status[a] for a in answers)
        pos = [int(f["fail_step"]) / int(f["plan_len"]) for f in answers.values() if f["fail_step"]]
        acts = Counter(f["fail_action"].split()[0] for f in answers.values() if f["fail_action"])
        table.append({
            "feature": feat, "n_changes": len(rows), "causal_answers": len(answers),
            "share_of_failures": round(100 * len(answers) / len(failing), 1),
            "categories": "; ".join(f"{k} {v}" for k, v in Counter(f["category"] for f in answers.values()).most_common()),
            "fail_actions": "; ".join(f"{k} {v}" for k, v in acts.most_common(3)),
            "median_fail_position": round(st.median(pos), 2) if pos else "",
            **{s: rec[s] for s in STATUSES},
            "recoverable_pct": round(100 * rec["recoverable"] / (rec["recoverable"] + rec["unrecoverable"]))
            if rec["recoverable"] + rec["unrecoverable"] else ""})
    table.sort(key=lambda r: -r["causal_answers"])
    for name, rows in (("feature_table", table), ("ineffective", ineffective)):
        with open(OUT / f"{name}.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)

    # ---- recoverability per category -----------------------------------------------------------
    cat_rows = []
    per = defaultdict(Counter)
    for f in feats:
        key = (f["run"], f["job_id"])
        if key in failing:
            per[(f["category"], f["thinking"])][key] = status[key]
    for (cat, thinking), answers in sorted(per.items()):
        c = Counter(answers.values())
        cat_rows.append({"category": cat, "thinking": thinking, "failing_answers": len(answers),
                         **{s: c[s] for s in STATUSES}})
    with open(OUT / "category_recovery.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(cat_rows[0]))
        w.writeheader()
        w.writerows(cat_rows)

    # ---- LaTeX feature table -------------------------------------------------------------------
    tex = [r"\begin{tabular}{lrrlrrrr}", r"\toprule",
           r"Feature (initial-state change) & Fail. & \% & Plan first fails at & Pos. & Rec. & Unrec. & Unk. \\",
           r"\midrule"]
    for r in table:
        acts = r["fail_actions"].replace("_", r"\_")
        tex.append(f"{r['feature'].replace('_', r'\_')} & {r['causal_answers']} & {r['share_of_failures']:.0f} & "
                   f"{acts} & {r['median_fail_position']} & {r['recoverable']} & {r['unrecoverable']} & "
                   f"{r['unknown']} \\\\")
    tex += [r"\bottomrule", r"\end{tabular}"]
    (OUT / "feature_table.tex").write_text("\n".join(tex) + "\n")

    # ---- console -------------------------------------------------------------------------------
    print(f"{len(failing)} failing answers, {len(table)} causal features, {len(ineffective)} ineffective\n")
    print(f"{'feature':48s} {'fail':>4s} {'%':>5s} {'pos':>5s} {'rec':>4s} {'unrec':>5s} {'unk':>4s}  first fails at")
    for r in table:
        print(f"{r['feature']:48s} {r['causal_answers']:4d} {r['share_of_failures']:5.1f} "
              f"{r['median_fail_position']:5} {r['recoverable']:4d} {r['unrecoverable']:5d} {r['unknown']:4d}  "
              f"{r['fail_actions']}")
    print("\nnever caused a failure:")
    for r in ineffective:
        print(f"  {r['feature']:46s} {r['n_changes']:4d}  ({r['categories']})")
    print("\nrecoverability per category:")
    for r in cat_rows:
        print(f"  {r['category']:20s} thinking={r['thinking']:5s} {r['failing_answers']:4d}  "
              + "  ".join(f"{s} {r[s]}" for s in STATUSES))


if __name__ == "__main__":
    main()
