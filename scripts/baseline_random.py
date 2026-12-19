"""RQ1 baseline without an LLM: one random edit of the right kind.

For each eligible (instance, category) pair, list every possible single edit of that category:
  displaced_object    move one soil/rock sample to any other waypoint
  blocked_path        remove one can_traverse fact
  power_loss          lower one rover's energy to 0..(old-1), or remove one in_sun fact
  communication_loss  remove one visible fact that points to the lander's waypoint
  equipment_fault     remove one equipped_for_*, on_board, calibration_target or supports fact
and score it like an LLM answer. The baseline's rate for a pair is the chance that a uniformly random
edit is a non-trivial failure (for power loss: pick a rover's energy or an in_sun fact at random, then
a random new value). It knows the right predicates but ignores the plan. No sampling noise: every edit
is tested with VAL. Writes results/rq1/baseline_random.csv (one row per pair) and baseline_edits.csv
(one row per edit, with the step where the plan first fails).

Usage: python scripts/baseline_random.py
"""
import csv
import os
import tempfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pddl_utils as pu
from generate import nominal_instances
from rq2_features import with_init
from score import CATEGORY_PREDICATES, DATA, NOMINAL, category_of_predicate, is_eligible, run_val

OUT = Path(__file__).resolve().parent.parent / "results" / "rq1" / "baseline_random.csv"
EQUIPMENT = ("equipped_for_soil_analysis", "equipped_for_rock_analysis", "equipped_for_imaging",
             "on_board", "calibration_target", "supports")


def edits(p, cat):
    """Yield (choice, facts, fluents): edits with the same choice share that choice's probability."""
    facts, fl = p["facts"], p["fluents"]   # sorted below, so the output order is fixed
    waypoints = [o for o, t in p["objects"].items() if t == "waypoint"]
    if cat == "displaced_object":
        for f in sorted(facts):
            if f[0] in ("at_soil_sample", "at_rock_sample"):
                for w in waypoints:
                    if w != f[1]:
                        yield f, (facts - {f}) | {(f[0], w)}, fl
    elif cat == "power_loss":
        for k, v in fl.items():
            if k[0] == "energy":
                for new in range(int(v)):
                    yield k, facts, {**fl, k: float(new)}
        for f in sorted(facts):
            if f[0] == "in_sun":
                yield f, facts - {f}, fl
    else:
        lander = next(f[2] for f in facts if f[0] == "at_lander")
        for f in sorted(facts):
            if (cat == "blocked_path" and f[0] == "can_traverse"
                    or cat == "communication_loss" and f[0] == "visible" and f[2] == lander
                    or cat == "equipment_fault" and f[0] in EQUIPMENT):
                yield f, facts - {f}, fl


def test(job):
    """(is it a non-trivial failure, first failing step)"""
    inst, cat, facts, fl = job
    text = with_init((DATA / f"instance-{inst}.pddl").read_text(), facts, fl)
    fd, path = tempfile.mkstemp(suffix=".pddl")
    with os.fdopen(fd, "w") as f:
        f.write(text)
    v = run_val(Path(path), NOMINAL / f"instance-{inst}.plan")
    os.unlink(path)
    assert v["val_wellformed"], (inst, cat)
    if v["plan_valid"] or v["failure_type"] != "precondition":
        return False, ""
    act = v["fail_action"].split()[0]
    return cat in [category_of_predicate(u.split()[0], act) for u in v["unsat"]], v["fail_step"]


def main():
    rows, each = [], []
    with ThreadPoolExecutor(32) as pool:
        for inst in nominal_instances():
            p = pu.parse_problem((DATA / f"instance-{inst}.pddl").read_text())
            for cat in CATEGORY_PREDICATES:
                if not is_eligible(f"instance-{inst}", cat):
                    continue
                es = list(edits(p, cat))
                ok = list(pool.map(test, [(inst, cat, f, fl) for _, f, fl in es]))
                by = defaultdict(list)
                for (choice, _, _), (o, step) in zip(es, ok):
                    by[choice].append(o)
                    each.append({"instance": f"instance-{inst}", "category": cat, "changed": pu.fmt_fact(choice),
                                 "nontrivial": o, "fail_step": step})
                rate = sum(sum(v) / len(v) for v in by.values()) / len(by)
                rows.append({"instance": f"instance-{inst}", "category": cat, "edits_tested": len(es),
                             "nontrivial_rate": round(rate, 4)})
    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    with open(OUT.with_name("baseline_edits.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(each[0]))
        w.writeheader()
        w.writerows(each)
    print(f"{len(rows)} eligible pairs, {sum(r['edits_tested'] for r in rows)} edits tested")
    for cat in [*CATEGORY_PREDICATES, None]:
        v = [r["nontrivial_rate"] for r in rows if cat in (None, r["category"])]
        print(f"{cat or 'all':20s} {100 * sum(v) / len(v):5.1f}%")


if __name__ == "__main__":
    main()
