"""Pipeline step 0, extension: add the plans found by extend_nominal.py to results/nominal/.

Copies each kept plan, checks it with VAL again and adds (or replaces) its row in summary.csv.
Rows for other instances are not changed.

Usage: python scripts/add_nominal.py
"""
import csv

from extend_nominal import OUT as FOUND
from make_nominal import DATA, OUT, problem_stats, run_val

with open(OUT / "summary.csv") as f:
    rows = {r["problem"]: r for r in csv.DictReader(f)}
fields = list(next(iter(rows.values())))
with open(FOUND / "results.csv") as f:
    results = list(csv.DictReader(f))

for r in results:
    name = f"instance-{r['instance']}"
    problem = DATA / f"{name}.pddl"
    row = dict.fromkeys(fields, "")
    row.update(problem=name, **problem_stats(problem.read_text()), planner_s=r["seconds"])
    if r["status"] == "plan":
        text = (FOUND / f"i{r['instance']}_s{r['setting']}.plan").read_text()
        path = OUT / f"{name}.plan"
        path.write_text(text)
        valid, log = run_val(problem, path)
        (OUT / f"{name}.val.log").write_text(log)
        plan = text.split("\n")
        row.update(planner_status="ok", plan_len=r["plan_len"], val_valid=valid,
                   n_navigate=sum(a.startswith("(navigate") for a in plan),
                   n_recharge=sum(a.startswith("(recharge") for a in plan))
    else:
        row.update(planner_status=r["status"])
    rows[name] = row
    print(name, row["planner_status"], row["plan_len"], row["val_valid"])

with open(OUT / "summary.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=fields)
    w.writeheader()
    w.writerows(sorted(rows.values(), key=lambda r: int(r["problem"].split("-")[1])))
