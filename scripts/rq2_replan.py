"""RQ2 step 4: recoverability. Can the planner find a NEW plan for each perturbed problem?

For every perturbed problem file from RQ1 (results/generations/<run>/problems/*.pddl):
  - recoverable:   Metric-FF finds a plan, and VAL confirms it on the perturbed problem;
  - unrecoverable: Metric-FF proves that no plan exists (the goal is unreachable even in its
                   relaxed check, or its complete search runs out of states);
  - unknown:       no answer within the time limit with any search setting tried.

Search settings are tried in tiers: problems still "unknown" after one tier go to the next.
  tier 1: -s 0  EHC with helpful actions, then complete best-first search (no cost minimization)
  tier 2: -s 3  weighted A* (a different complete search; also proves unsolvability when exhausted)
All problems of a tier run in parallel. Writes results/rq2/replan.csv and the new plans to
results/rq2/replans/<run>/<job_id>.plan. Progress is shown in the Claude status bar.

Resume mode (--resume) re-runs only the problems still "unknown" in replan.csv, with every setting in
--settings at the same time; the first conclusive answer wins.

Add mode (--add) keeps the answers already in replan.csv and only runs problems not in it yet.

Memory: the container is killed above 64 GB, so when all searches together pass --mem-gb, the largest
one is stopped and noted as "out of memory" (status unknown).

Usage: python scripts/rq2_replan.py [--timeout 300] [--add]
       python scripts/rq2_replan.py --resume --settings 1 2 4 5 --timeout 1800
"""
import argparse
import csv
import re
import os
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from rq2_progress import Progress

ROOT = Path(__file__).resolve().parent.parent
DOMAIN = ROOT / "data" / "rovers-numeric" / "domain.pddl"
FF = ROOT / "tools" / "Metric-FF-v2.1-fixed" / "ff"   # one-line memory fix, see metric-ff-metric-fix.patch
VAL = ROOT / "tools" / "VAL" / "build" / "bin" / "Validate"
GEN = ROOT / "results" / "generations"
OUT = ROOT / "results" / "rq2"
SETTING_NAMES = {"0": "EHC+H then BFS", "1": "BFS", "2": "BFS+H", "3": "weighted A*",
                 "4": "A*epsilon", "5": "EHC+H then A*epsilon"}
TIERS = [["0"], ["3"]]          # default run: one setting per tier, unknowns go to the next tier

# -s 2 searches only "helpful" actions, so an empty search space there does NOT prove that no
# plan exists; its plans are still real (and checked with VAL). Every other setting is complete.
INCOMPLETE = {"2"}

UNSOLVABLE = ("goal can be simplified to FALSE", "problem proven unsolvable",
              "search space empty", "Problem unsolvable")


RUNNING = {}            # running searches: pid -> Popen
OOM = set()             # pids stopped by the memory guard
LOCK = threading.Lock()


def memory_guard(cap_gb: float):
    page = os.sysconf("SC_PAGE_SIZE")
    while True:
        time.sleep(0.5)
        with LOCK:
            mem = {}
            for pid in RUNNING:
                try:
                    with open(f"/proc/{pid}/statm") as f:
                        mem[pid] = int(f.read().split()[1]) * page / 1e9
                except (OSError, IndexError):
                    pass
            while mem and sum(mem.values()) > cap_gb:
                pid = max(mem, key=mem.get)
                mem.pop(pid)
                OOM.add(pid)
                RUNNING[pid].kill()


def run_ff(problem: Path, setting: str, timeout: int):
    """Returns (status, plan_lines, seconds, note)."""
    t0 = time.time()
    with LOCK:
        p = subprocess.Popen([str(FF), "-s", setting, "-o", str(DOMAIN), "-f", str(problem)],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors="replace")
        RUNNING[p.pid] = p
    try:
        out = p.communicate(timeout=timeout)[0]
    except subprocess.TimeoutExpired:
        p.kill()
        p.communicate()
        return "unknown", None, timeout, f"timeout {timeout}s"
    finally:
        with LOCK:
            RUNNING.pop(p.pid, None)
            oom = p.pid in OOM
            OOM.discard(p.pid)
    if oom:
        return "unknown", None, time.time() - t0, "out of memory"
    secs = time.time() - t0
    if "found legal plan" in out:
        steps = re.findall(r"^\s*(?:step\s+)?\d+:\s+(.+)$", out.split("found legal plan", 1)[1], re.M)
        return "plan", [f"({s.strip().lower()})" for s in steps], secs, ""
    if "goal can be simplified to TRUE" in out:
        return "plan", [], secs, "empty plan"
    for msg in UNSOLVABLE:
        if msg in out:
            if setting in INCOMPLETE and msg != "goal can be simplified to FALSE":
                return "unknown", None, secs, f"-s {setting} search space empty (not a proof)"
            return "unrecoverable", None, secs, msg
    last = next((l.strip() for l in reversed(out.splitlines()) if l.strip()), "")
    return "unknown", None, secs, f"ff stopped: {last[:80]}"


def val_ok(problem: Path, plan: Path) -> bool:
    out = subprocess.run([str(VAL), str(DOMAIN), str(problem), str(plan)],
                         capture_output=True, text=True).stdout
    return "Plan valid" in out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeout", type=int, default=300, help="seconds per problem per tier")
    ap.add_argument("--workers", type=int, default=60, help="parallel planner runs")
    ap.add_argument("--mem-gb", type=float, default=48, help="memory cap for all searches together")
    ap.add_argument("--add", action="store_true", help="keep replan.csv, only run problems not in it")
    ap.add_argument("--resume", action="store_true", help="only re-run unknowns from replan.csv")
    ap.add_argument("--settings", nargs="*", default=["1", "2", "4", "5"], help="settings for --resume")
    args = ap.parse_args()
    threading.Thread(target=memory_guard, args=(args.mem_gb,), daemon=True).start()

    problems = sorted(p for p in GEN.glob("*/problems/*.pddl") if not p.parent.parent.name.startswith("_"))
    rows = {p: {"run": p.parent.parent.name, "job_id": p.stem, "status": "unknown", "setting": "",
                "plan_len": "", "seconds": 0.0, "val_valid": "", "note": "not run"} for p in problems}
    total_jobs = len(problems)
    tiers = TIERS
    if args.resume or args.add:
        old = {(r["run"], r["job_id"]): r for r in csv.DictReader(open(OUT / "replan.csv"))}
        for p, r in rows.items():
            r.update(old.get((r["run"], r["job_id"]), {}))
            r["seconds"] = float(r["seconds"] or 0)
        new = {p for p, r in rows.items() if (r["run"], r["job_id"]) not in old}
    if args.resume:
        tiers = [args.settings]

    def counts():
        c = {"recoverable": 0, "unrecoverable": 0, "unknown": 0}
        for r in rows.values():
            c[r["status"] if r["status"] in c else "unknown"] += 1
        return c

    todo = [p for p in problems if rows[p]["status"] == "unknown" and (not args.add or p in new)]
    for tier, settings in enumerate(tiers, 1):
        if not todo:
            break
        jobs = [(p, s) for p in todo for s in settings]
        names = ", ".join(f"-s {s} ({SETTING_NAMES[s]})" for s in settings)
        prog = Progress(f"{'resume' if args.resume else f'tier {tier}/{len(tiers)}'}: {len(todo)} problems x "
                        f"[{names}], {args.timeout}s limit",
                        total=len(jobs), step="Step 4: recoverability (replanning)",
                        max_seconds=args.timeout * -(-len(jobs) // args.workers) + 30,
                        parallel=args.workers, job_limit=args.timeout)
        prog.update(0, counts=counts(), note=f"{len(jobs)} planner runs queued")
        done = 0
        with ThreadPoolExecutor(args.workers) as pool:
            futs = {pool.submit(run_ff, p, s, args.timeout): (p, s) for p, s in jobs}
            for fut in as_completed(futs):
                p, setting = futs[fut]
                status, plan, secs, note = fut.result()
                r = rows[p]
                done += 1
                if r["status"] != "unknown":           # another setting already settled it
                    prog.update(done, counts=counts(), note=f"last: {p.stem} -s {setting} (already settled)")
                    continue
                r["seconds"] = round(r["seconds"] + secs, 2)
                r.update(setting=setting, note=note)
                if status == "plan":
                    plan_path = OUT / "replans" / r["run"] / f"{p.stem}.plan"
                    plan_path.parent.mkdir(parents=True, exist_ok=True)
                    plan_path.write_text("\n".join(plan) + "\n")
                    ok = val_ok(p, plan_path)
                    r.update(status="recoverable" if ok else "unknown", plan_len=len(plan), val_valid=ok,
                             note=note if ok else "planner plan rejected by VAL")
                else:
                    r["status"] = status
                prog.update(done, counts=counts(), note=f"last: {p.stem} -s {setting} -> {r['status']}")
        todo = [p for p in todo if rows[p]["status"] == "unknown"]
        prog.finish(note=f"{len(todo)} still unknown")

    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "replan.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(next(iter(rows.values()))))
        w.writeheader()
        w.writerows(rows[p] for p in problems)
    c = counts()
    final = Progress("all tiers done", total=total_jobs, step="Step 4: recoverability (replanning)")
    final.update(total_jobs, counts=c)
    final.finish(note="results/rq2/replan.csv written")
    print(f"{total_jobs} problems: {c}  -> {OUT / 'replan.csv'}")


if __name__ == "__main__":
    main()
