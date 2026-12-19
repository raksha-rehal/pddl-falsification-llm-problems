"""Every number in the final report that is not in a table file. Reads only CSV files and raw answers.

1. Paired differences between settings, with 95% cluster-bootstrap intervals (problems are resampled,
   because answers for the same problem are not independent).
2. Why answers miss: one reason per answer that is not a non-trivial failure.
3. RQ2 totals, and whether "the plan uses the removed fact" predicts failure.
4. Redundancy: does a spare resource in the nominal file predict that replanning works?
5. Which of the working edits the models pick, compared with chance (baseline_edits.csv).
Writes results/rq2/redundancy.csv.

Usage: python scripts/report_stats.py
"""
import csv
import random
import statistics as st
from collections import Counter, defaultdict
from pathlib import Path

import pddl_utils as pu
from score import DATA, NOMINAL

ROOT = Path(__file__).resolve().parent.parent
GEN, RQ1, RQ2 = ROOT / "results/generations", ROOT / "results/rq1", ROOT / "results/rq2"
Q, G = "qwen3.8-27b", "gemma-4-31b"
RUNS = [f"{Q}_nothinking_noplan", f"{Q}_nothinking", f"{Q}_thinking_noplan", f"{Q}_thinking",
        f"{G}_nothinking", f"{G}_thinking"]


def read(p):
    with open(p) as f:
        return list(csv.DictReader(f))


scored = {r: [a for a in read(GEN / r / "scored.csv") if a["instance"] != pu.HELD_OUT and a["eligible"] == "True"]
          for r in RUNS}
baseline = [{"instance": r["instance"], "w": float(r["nontrivial_rate"])} for r in read(RQ1 / "baseline_random.csv")]


def vals(run, variant=None):
    """{instance: [0/1 outcome per answer]}"""
    d = defaultdict(list)
    if run == "random":
        for r in baseline:
            d[r["instance"]].append(r["w"])
    else:
        for a in scored[run]:
            if variant in (None, a["variant"]):
                d[a["instance"]].append(a["nontrivial_failure"] == "True")
    return d


def boot(a, b, n=10000):
    """Difference in rates a-b in points, with a 95% interval from resampling problems."""
    rng, ids = random.Random(0), sorted(a)
    def diff(s):
        xa, xb = [v for i in s for v in a[i]], [v for i in s for v in b[i]]
        return 100 * (sum(xa) / len(xa) - sum(xb) / len(xb))
    ds = sorted(diff([rng.choice(ids) for _ in ids]) for _ in range(n))
    return diff(ids), ds[int(.025 * n)], ds[int(.975 * n)]


def part1():
    print("== 1. differences in non-trivial failure rate (points) [95% cluster bootstrap]")
    for name, x, y in [
            ("Qwen: thinking on - off, plan shown", vals(f"{Q}_thinking"), vals(f"{Q}_nothinking")),
            ("Qwen: thinking on - off, plan hidden", vals(f"{Q}_thinking_noplan"), vals(f"{Q}_nothinking_noplan")),
            ("Gemma: thinking on - off", vals(f"{G}_thinking"), vals(f"{G}_nothinking")),
            ("Qwen off: plan shown - hidden", vals(f"{Q}_nothinking"), vals(f"{Q}_nothinking_noplan")),
            ("Qwen on: plan shown - hidden", vals(f"{Q}_thinking"), vals(f"{Q}_thinking_noplan")),
            ("Gemma off - Qwen off", vals(f"{G}_nothinking"), vals(f"{Q}_nothinking"))]:
        print(f"  {name:40s} %+.1f [%+.1f, %+.1f]" % boot(x, y))
    for r in RUNS:
        print(f"  {r + ': few - zero shot':40s} %+.1f [%+.1f, %+.1f]" % boot(vals(r, "few_shot"), vals(r, "zero_shot")))
        print(f"  {r + ' - random edit':40s} %+.1f [%+.1f, %+.1f]" % boot(vals(r), vals("random")))


def reason(a):
    if a["finish_reason"] == "length":
        return "cut off at token limit"
    if a["valid_perturbation"] != "True":
        return "invalid file"
    if a["unchanged_file"] == "True":
        return "file unchanged"
    if a["plan_fails"] != "True":
        return "plan still works"
    if a["category_agree"] != "True":
        return "fails for another reason"
    return "too many changes"


def part2():
    print("\n== 2. reasons for misses")
    for r in RUNS:
        miss = [a for a in scored[r] if a["nontrivial_failure"] != "True"]
        print(f"  {r:34s} {len(miss):4d}/{len(scored[r])}", dict(Counter(map(reason, miss)).most_common()))
        print("      by category:", dict(Counter((a["category"], reason(a)) for a in miss).most_common(4)))
    allr = [a for r in RUNS for a in scored[r]]
    ch = [int(a["n_changes"]) for a in allr if a["valid_perturbation"] == "True" and a["n_changes"] != "0"]
    print(f"  valid answers that change something: {len(ch)}, with 1-3 changes: {sum(c <= 3 for c in ch)}")
    print("  by problem (thinking, plan shown / hidden):")
    for r in (f"{Q}_thinking", f"{Q}_thinking_noplan", f"{G}_thinking"):
        print("   ", r, {i[9:]: f"{sum(v)}/{len(v)}" for i, v in sorted(vals(r).items(), key=lambda x: int(x[0][9:]))})


# ---- RQ2 ----------------------------------------------------------------------------------------
def nominal(inst):
    return (pu.parse_problem((DATA / f"{inst}.pddl").read_text()), pu.plan_actions((NOMINAL / f"{inst}.plan").read_text()))


def spare(fact, p):
    """Is there a spare resource once `fact` is removed? Returns (group, True/False) or None."""
    facts = p["facts"] - {fact}
    if fact[0] == "can_traverse":                    # can the same rover still get there another way?
        _, r, a, b = fact
        seen, todo = {a}, [a]
        while todo:
            x = todo.pop()
            for f in facts:
                if f[0] == "can_traverse" and f[1] == r and f[2] == x and f[3] not in seen and ("visible", x, f[3]) in facts:
                    seen.add(f[3]); todo.append(f[3])
        return "path: same rover has a detour", b in seen
    if fact[0].startswith("equipped_for"):           # does another rover have the same instrument?
        return "equipment: another rover has it", any(f[0] == fact[0] for f in facts)
    if fact[0] == "on_board":                        # is a usable camera left on an imaging rover?
        cam = fact[1]
        modes = {f[2] for f in facts if f[0] == "supports" and f[1] == cam}
        def ok(m):
            return any(f[0] == "on_board" and ("equipped_for_imaging", f[2]) in facts
                       and ("supports", f[1], m) in facts for f in facts)
        need = {g[2] for g in p["goals"] if g[0] == "communicated_image_data"} & modes
        return "camera: another covers its modes", all(ok(m) for m in need)
    if fact[0] == "visible":                         # can another waypoint still reach the lander?
        lander = next(f[2] for f in facts if f[0] == "at_lander")
        if fact[2] == lander:
            return "link: another waypoint sees lander", any(f[0] == "visible" and f[2] == lander for f in facts)
    return None


def part3():
    feats = [f for f in read(RQ2 / "features.csv") if f["instance"] != pu.HELD_OUT]
    rep = {(r["run"], r["job_id"]): r["status"] for r in read(RQ2 / "replan.csv")
           if not r["job_id"].startswith(pu.HELD_OUT + "__")}
    by = defaultdict(list)
    for f in feats:
        by[f["run"], f["job_id"]].append(f)
    fail = [k for k, v in by.items() if v[0]["plan_fails"] == "True"]    # a list, so the order is fixed
    print("\n== 3. RQ2 totals")
    print("  answers:", len(RUNS) * 330, " valid changed answers:", len(by), " failing:", len(fail),
          " with a causal change:", sum(any(f["causal"] == "True" for f in by[k]) for k in fail))
    print("  files replanned:", len(rep), Counter(rep.values()))
    print("  replanning of failing answers:", Counter(rep[k] for k in fail))
    print("  causal changes per failing answer:", Counter(sum(f["causal"] == "True" for f in by[k]) for k in fail))
    one = [v[0] for v in by.values() if len(v) == 1]
    print("  single-change answers:", len(one))
    print("   removed facts (used by plan, fails):", Counter((f["used_by_plan"], f["plan_fails"]) for f in one if f["kind"] == "removed"))
    print("   energy (feature, fails):", Counter((f["feature"], f["plan_fails"])
                                                    for f in one if f["predicate"] == "energy"))
    print("  category shares of failing answers by setting:")
    for r in RUNS:
        c = Counter(by[k][0]["category"] for k in fail if k[0] == r)
        print(f"   {r:34s}", dict(c.most_common()))
    print("  top features by group (% of that group's failures):")
    for name, rs in (("Qwen shown", RUNS[1:4:2]), ("Qwen hidden", RUNS[0:3:2]), ("Gemma", RUNS[4:])):
        c, n = Counter(), 0
        for k in fail:
            if k[0] in rs:
                n += 1
                c.update(sorted({f["feature"] for f in by[k] if f["causal"] == "True"}))
        print(f"   {name:12s} n={n}", {f: round(100 * v / n) for f, v in c.most_common(8)})

    print("\n== 4. redundancy (failing answers with exactly one causal change)")
    tab, cache = defaultdict(Counter), {}
    distinct = defaultdict(dict)
    for k in fail:
        ca = [f for f in by[k] if f["causal"] == "True"]
        if len(ca) != 1:
            continue
        f = ca[0]
        p, _ = cache.setdefault(f["instance"], nominal(f["instance"]))
        if f["kind"] != "removed":
            continue
        s = spare(tuple(f["fact"].strip("()").split()), p)
        if s:
            tab[s][rep[k]] += 1
            distinct[s].setdefault((f["instance"], f["fact"]), set()).add(rep[k])
    rows = []
    for (g, ok), c in sorted(tab.items()):
        d = distinct[g, ok]
        rows.append({"resource": g, "spare_exists": ok, **{s: c[s] for s in ("recoverable", "unrecoverable", "unknown")},
                     "distinct_changes": len(d)})
        print("  ", rows[-1])
    with open(RQ2 / "redundancy.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def part5():
    """Do the models pick different working edits than chance? Compare with all working single edits."""
    feats = [f for f in read(RQ2 / "features.csv") if f["instance"] != pu.HELD_OUT and f["nontrivial_failure"] == "True"
             and f["causal"] == "True"]
    edits = [e for e in read(RQ1 / "baseline_edits.csv") if e["nontrivial"] == "True"]
    plen = {f["instance"]: int(f["plan_len"]) for f in feats}
    print("\n== 5. which working edits do the models pick? (median position of the first failure, 0-1)")
    for cat in sorted({e["category"] for e in edits}):
        # chance: every distinct fact counts once per instance; instances weighted equally
        ch = defaultdict(dict)
        for e in edits:
            if e["category"] == cat:
                ch[e["instance"]].setdefault(e["changed"], []).append(int(e["fail_step"]) / plen[e["instance"]])
        chance = [st.mean(st.mean(v) for v in d.values()) for d in ch.values()]
        ll = defaultdict(list)
        for f in feats:
            if f["category"] == cat:
                ll[f["instance"]].append(int(f["fail_step"]) / plen[f["instance"]])
        both = [(st.mean(ll[i]), st.mean(st.mean(v) for v in ch[i].values())) for i in ch if i in ll]
        first = [f for f in feats if f["category"] == cat]
        nfacts = {i: len(d) for i, d in ch.items()}
        used = {i: len({f["fact"] for f in first if f["instance"] == i}) for i in nfacts}
        print(f"  {cat:20s} mean position: models {st.mean(b[0] for b in both):.2f}, random working edit {st.mean(chance):.2f};"
              f" problems where models are earlier {sum(a < b for a, b in both)}/{len(both)};"
              f" facts that work {sum(nfacts.values())}, picked at least once {sum(used.values())}")
    allf = defaultdict(Counter)
    for f in feats:
        allf[f["instance"], f["category"]][f["fact"]] += 1
    top = [c.most_common(1)[0][1] / sum(c.values()) for c in allf.values()]
    print(f"  share of a pair's non-trivial answers that hit its most popular fact: median {st.median(top):.2f}")
    print("  distinct (instance, changed fact) among causal changes:", sum(len(c) for c in allf.values()))
    # energy levels and replanning
    rep = {(r["run"], r["job_id"]): r["status"] for r in read(RQ2 / "replan.csv")}
    en = defaultdict(Counter)
    for f in feats:
        if f["predicate"] == "energy":
            v = float(f["energy_new"])
            en["0" if v == 0 else "1-9" if v < 10 else "10-19" if v < 20 else "20+"][rep[f["run"], f["job_id"]]] += 1
    print("  energy left vs replanning:", {k: dict(v) for k, v in en.items()})
    # are the rovers' path graphs trees (so no detour can exist)?
    tree = total = 0
    for i in plen:
        p, _ = nominal(i)
        for r in [o for o, t in p["objects"].items() if t == "rover"]:
            e = {frozenset(f[2:]) for f in p["facts"] if f[0] == "can_traverse" and f[1] == r}
            n = len({w for x in e for w in x})
            total += 1
            tree += len(e) == n - 1
    print(f"  rovers whose path graph is a tree: {tree}/{total}")


if __name__ == "__main__":
    part1()
    part2()
    part3()
    part5()
