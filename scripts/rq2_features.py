"""RQ2 steps 1-2: describe every change the LLM made as a feature, and test which changes caused
the failure.

Input: results/generations/<run>/scored.csv (RQ1 scoring) and the perturbed problem files.
Output: results/rq2/features.csv, one row per changed fact or number, with:
  kind            removed / added / numeric
  predicate, fact the changed fact, e.g. can_traverse, (can_traverse rover0 waypoint3 waypoint1)
  used_by_plan    a removed fact is a precondition of some step of the nominal plan
                  (for in_sun: the plan recharges there; for energy: see below)
  first_use_step  first plan step that needs the removed fact
  energy_old/new, energy_need   for energy changes: the least starting energy the nominal plan
                  needs for that rover (worked out by stepping through the plan)
  feature         a readable label used for grouping, e.g. "remove can_traverse used by plan",
                  "lower energy below plan need", "remove visible not used by plan"
  alone_breaks    step 2: applying ONLY this change to the nominal problem makes the plan fail
  revert_fixes    step 2: undoing ONLY this change (keeping the others) makes the plan valid again
  causal          alone_breaks or revert_fixes: this change explains the failure
plus the answer's RQ1 columns (category, variant, plan_fails, nontrivial_failure, fail step, ...).

Usage: python scripts/rq2_features.py
"""
import csv
import re
import subprocess
import tempfile
from pathlib import Path

import pddl_utils as pu
from rq2_progress import Progress

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "rovers-numeric"
DOMAIN = DATA / "domain.pddl"
NOMINAL = ROOT / "results" / "nominal"
GEN = ROOT / "results" / "generations"
VAL = ROOT / "tools" / "VAL" / "build" / "bin" / "Validate"
OUT = ROOT / "results" / "rq2"
STEP = "Steps 1-2: features + causal check"


# ---- domain: grounded preconditions and energy effects of each plan step ------------------------
def load_actions():
    """{action: (param_names, precondition_items, effect_items)} from the domain file."""
    tree = pu.parse_sexpr(DOMAIN.read_text())
    actions = {}
    for part in tree[1:]:
        if isinstance(part, list) and part and part[0] == ":action":
            name, fields = part[1], dict(zip(part[2::2], part[3::2]))
            params = [p for p in fields[":parameters"] if p.startswith("?")]
            actions[name] = (params, pu._flatten_and(fields[":precondition"]),
                             pu._flatten_and(fields[":effect"]))
    return actions


ACTIONS = load_actions()


def ground(expr, binding):
    if isinstance(expr, list):
        return [ground(e, binding) for e in expr]
    return binding.get(expr, expr)


def step_info(step):
    """For one plan step: its precondition facts, energy checks and energy change."""
    params, pre, eff = ACTIONS[step[0]]
    b = dict(zip(params, step[1:]))
    facts, checks, delta = [], [], {}
    for p in ground(pre, b):
        if p[0] in (">=", "<=", ">", "<"):
            if isinstance(p[1], list) and p[1][0] == "energy":
                checks.append((p[0], p[1][1], float(p[2])))
        else:
            facts.append(tuple(p))
    for e in ground(eff, b):
        if e[0] in ("increase", "decrease") and e[1][0] == "energy":
            delta[e[1][1]] = delta.get(e[1][1], 0) + (float(e[2]) if e[0] == "increase" else -float(e[2]))
    return facts, checks, delta


def plan_profile(plan):
    """first_use[fact] = first step needing it; need[rover] = least starting energy the plan needs."""
    first_use, need, offset = {}, {}, {}
    for i, step in enumerate(plan):
        facts, checks, delta = step_info(step)
        for f in facts:
            first_use.setdefault(f, i)
        for op, rover, c in checks:
            if op in (">=", ">"):                       # start + offset >= c
                need[rover] = max(need.get(rover, 0.0), c - offset.get(rover, 0.0))
        for rover, d in delta.items():
            offset[rover] = offset.get(rover, 0.0) + d
    return first_use, need


# ---- writing a problem with a modified :init ---------------------------------------------------
def with_init(nominal_text, facts, fluents):
    """The nominal problem text with its (:init ...) section replaced."""
    start = nominal_text.lower().index("(:init")
    depth, i = 0, start
    while True:
        depth += {"(": 1, ")": -1}.get(nominal_text[i], 0)
        i += 1
        if depth == 0:
            break
    body = "\n".join(["(:init"] + [f"\t{pu.fmt_fact(f)}" for f in sorted(facts)] +
                     [f"\t(= {pu.fmt_fact(k)} {v:g})" for k, v in sorted(fluents.items())] + [")"])
    return nominal_text[:start] + body + nominal_text[i:]


def plan_valid(problem_text, plan_path) -> bool:
    with tempfile.NamedTemporaryFile("w", suffix=".pddl", delete=False) as f:
        f.write(problem_text)
    out = subprocess.run([str(VAL), str(DOMAIN), f.name, str(plan_path)], capture_output=True, text=True).stdout
    Path(f.name).unlink()
    return "Plan valid" in out


def apply(nom, changes):
    """Apply a list of changes to the nominal facts/fluents."""
    facts, fluents = set(nom["facts"]), dict(nom["fluents"])
    for kind, key, _old, new in changes:
        if kind == "removed":
            facts.discard(key)
        elif kind == "added":
            facts.add(key)
        elif new is None:
            fluents.pop(key, None)
        else:
            fluents[key] = new
    return facts, fluents


# ---- one feature label per change --------------------------------------------------------------
def label(kind, key, old, new, plan, first_use, need):
    pred = key[0]
    if kind == "numeric":
        if pred == "energy" and old is not None and new is not None:
            if new < old:
                return "lower energy below plan need" if new < need.get(key[1], 0) else "lower energy, still enough"
            return "raise energy"
        return f"change {pred}"
    if kind == "added":
        return f"add {pred}"
    if pred == "in_sun":
        used = any(s[0] == "recharge" and s[2] == key[1] for s in plan)
        return "remove in_sun where plan recharges" if used else "remove in_sun not used by plan"
    if key not in first_use:
        return f"remove {pred} not used by plan"
    if pred == "visible":
        users = {s[0] for s in plan if key in step_info(s)[0]}
        return ("remove visible used by communicate" if any(u.startswith("communicate") for u in users)
                else "remove visible used by navigate")
    return f"remove {pred} used by plan"


def main():
    rows_in = []
    for run_dir in sorted(GEN.glob("*")):
        if run_dir.name.startswith("_") or not (run_dir / "scored.csv").exists():
            continue
        for r in csv.DictReader(open(run_dir / "scored.csv")):
            r["run"] = run_dir.name
            rows_in.append(r)

    prog = Progress("answers", total=len(rows_in), step=STEP)
    cache, out, n_causal = {}, [], 0
    for n, r in enumerate(rows_in, 1):
        inst = r["instance"]
        if inst not in cache:
            text = (DATA / f"{inst}.pddl").read_text()
            plan = pu.plan_actions((NOMINAL / f"{inst}.plan").read_text())
            cache[inst] = (text, pu.parse_problem(text), plan, *plan_profile(plan))
        nom_text, nom, plan, first_use, need = cache[inst]
        plan_path = NOMINAL / f"{inst}.plan"
        prob = GEN / r["run"] / "problems" / f"{r['job_id']}.pddl"
        if r["valid_perturbation"] != "True" or not prob.exists():
            continue
        d = pu.diff_problems(nom, pu.parse_problem(prob.read_text()))
        changes = ([("removed", f, None, None) for f in d["removed"]] +
                   [("added", f, None, None) for f in d["added"]] +
                   [("numeric", k, a, b) for k, a, b in d["fluents_changed"]])
        for c in changes:
            kind, key, old, new = c
            alone = not plan_valid(with_init(nom_text, *apply(nom, [c])), plan_path)
            others = [x for x in changes if x is not c]
            revert = (r["plan_fails"] == "True" and
                      plan_valid(with_init(nom_text, *apply(nom, others)), plan_path))
            causal = r["plan_fails"] == "True" and (alone or revert)
            n_causal += causal
            out.append({
                "run": r["run"], "job_id": r["job_id"], "instance": inst, "category": r["category"],
                "variant": r["variant"], "thinking": r["thinking"], "eligible": r["eligible"],
                "n_changes": len(changes), "kind": kind, "predicate": key[0], "fact": pu.fmt_fact(key),
                "used_by_plan": (key in first_use) if kind == "removed" else "",
                "first_use_step": first_use.get(key, "") if kind == "removed" else "",
                "plan_len": len(plan),
                "energy_old": "" if old is None else old, "energy_new": "" if new is None else new,
                "energy_need": need.get(key[1], "") if key[0] == "energy" else "",
                "feature": label(kind, key, old, new, plan, first_use, need),
                "alone_breaks": alone, "revert_fixes": revert, "causal": causal,
                "plan_fails": r["plan_fails"], "nontrivial_failure": r["nontrivial_failure"],
                "fail_step": r["fail_step"], "fail_action": r["fail_action"],
                "observed_category": r["observed_category"]})
        prog.update(n, counts={"changes": len(out), "causal": n_causal},
                    note=f"last: {r['run'].split('_')[-1]}/{r['job_id']}")
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "features.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)
    prog.finish(note=f"{len(out)} changes -> results/rq2/features.csv")
    print(f"{len(out)} changes from {len(rows_in)} answers, {n_causal} causal -> {OUT / 'features.csv'}")


if __name__ == "__main__":
    main()
