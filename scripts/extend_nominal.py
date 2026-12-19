"""Pipeline step 0, extension: look for nominal plans on harder Rovers instances.

For each instance, all 6 Metric-FF search settings run at the same time, for at most 60 minutes.
The IPC problem files are not changed, and every plan is checked with VAL.

Which plan is kept: the default setting (-s 5, the one used for instances 1-10) if it finds a plan
in the first 5 minutes; otherwise the first VAL-valid plan from any setting. Once a plan is kept,
the instance's other searches are stopped.

The planner is Metric-FF v2.1 with a one-line memory fix (scripts/metric-ff-metric-fix.patch). Without
it, Metric-FF quits or crashes on instances 13-20 while reading the metric. The search is unchanged:
the fixed copy gives identical plans on instances 1-5, 7, 8 and 10-12.

Output goes to results/_extend_nominal/ (plans, logs, results.csv), not to results/nominal/.

Memory: this container is killed above 64 GB, so only 2 instances (12 searches) run at a time. If all
searches together pass 48 GB, the largest one is stopped and recorded as "out of memory".

Results for instances that are not re-run are kept in results.csv.

Usage: python scripts/extend_nominal.py [instance ...]   (default 11 to 20)
"""
import csv
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from make_nominal import DATA, DOMAIN, ROOT, run_val
from rq2_progress import Progress

LIMIT_S, DEFAULT_FIRST_S, DEFAULT = 3600, 300, "5"
SLOTS = 2                                          # instances searched at the same time
MEM_CAP_GB = float(os.environ.get("MEM_CAP_GB", 48))  # for all searches together
OUT = Path(os.environ.get("OUT_DIR", ROOT / "results" / "_extend_nominal"))
FF = ROOT / "tools" / "Metric-FF-v2.1-fixed" / "ff"


def rss_gb(pid):
    """Memory a running search uses now, in GB (0 if it has ended)."""
    try:
        with open(f"/proc/{pid}/statm") as f:
            return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 1e9
    except (OSError, IndexError):
        return 0.0


def stop(p):
    if p.poll() is None:
        p.kill()
        p.wait()


def main():
    ids = [int(a) for a in sys.argv[1:]] or list(range(11, 21))
    OUT.mkdir(parents=True, exist_ok=True)
    old = {}
    if (OUT / "results.csv").exists():
        with open(OUT / "results.csv") as f:
            old = {int(r[0]): r[1:] for r in list(csv.reader(f))[1:] if int(r[0]) not in ids}
    waiting, start, procs, done = list(ids), {}, {}, {}
    found, ended = {i: {} for i in ids}, {}
    batches = -(-len(ids) // SLOTS)
    prog = Progress("nominal", total=len(ids), step="Planning instances " + ", ".join(map(str, ids)),
                    max_seconds=LIMIT_S * batches, parallel=len(ids), name="extend_nominal", unit="instances")
    while len(done) < len(ids):
        # Start waiting instances while there is a free slot.
        while waiting and len(start) - len(done) < SLOTS:
            i = waiting.pop(0)
            start[i] = time.time()
            for s in "012345":
                with open(OUT / f"i{i}_s{s}.out", "w") as f:
                    procs[i, s] = subprocess.Popen(
                        [str(FF), "-o", str(DOMAIN), "-f", str(DATA / f"instance-{i}.pddl"), "-s", s],
                        stdout=f, stderr=subprocess.STDOUT)
            print(f"instance-{i}: started", flush=True)

        # Memory guard: stop the largest search while the total is above the cap.
        mem = {k: rss_gb(p.pid) for k, p in procs.items() if p.poll() is None}
        while mem and sum(mem.values()) > MEM_CAP_GB:
            k = max(mem, key=mem.get)
            stop(procs[k])
            ended[k] = f"out of memory at {mem.pop(k):.1f} GB after {time.time() - start[k[0]]:.0f}s"
            print(f"instance-{k[0]} -s {k[1]}: {ended[k]}", flush=True)

        # Collect searches that ended by themselves.
        for (i, s), p in procs.items():
            if i in done or (i, s) in ended or p.poll() is None:
                continue
            text = (OUT / f"i{i}_s{s}.out").read_text(errors="replace")
            ended[i, s] = f"exit {p.returncode}"
            if "found legal plan" in text:
                steps = re.findall(r"^\s*(?:step\s+)?\d+:\s+(.+)$", text.split("found legal plan", 1)[1], re.M)
                plan = OUT / f"i{i}_s{s}.plan"
                plan.write_text("\n".join(f"({x.strip().lower()})" for x in steps) + "\n")
                ok, log = run_val(DATA / f"instance-{i}.pddl", plan)
                (OUT / f"i{i}_s{s}.val.log").write_text(log)
                ended[i, s] = "valid plan" if ok else "plan rejected by VAL"
                if ok:
                    found[i][s] = (round(time.time() - start[i]), len(steps))

        # Decide each running instance.
        for i in list(start):
            if i in done:
                continue
            t = time.time() - start[i]
            notes = "; ".join(f"-s {s} {ended.get((i, s), 'timeout')}" for s in "012345")
            if found[i] and (DEFAULT in found[i] or (i, DEFAULT) in ended or t > DEFAULT_FIRST_S):
                s = DEFAULT if DEFAULT in found[i] else min(found[i], key=lambda k: found[i][k])
                done[i] = ("plan", s, *found[i][s])
            elif t > LIMIT_S or all((i, s) in ended for s in "012345"):
                done[i] = ("no plan: " + notes, "", round(t), "")
            else:
                continue
            for s in "012345":
                stop(procs[i, s])
            print(f"instance-{i}:", *done[i], flush=True)
            rows = {**old, **done}
            with open(OUT / "results.csv", "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["instance", "status", "setting", "seconds", "plan_len"])
                w.writerows([k, *rows[k]] for k in sorted(rows))
        prog.update(len(done), counts={"mem_gb": round(sum(mem.values()), 1)})
        time.sleep(2)
    prog.finish()


if __name__ == "__main__":
    main()
