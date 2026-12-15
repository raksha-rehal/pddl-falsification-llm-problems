#!/usr/bin/env python3
"""Claude Code status line for RQ2: what is running right now, and its ETA. Nothing else.

Reads results/rq2/_progress.json (written by scripts/rq2_progress.py). Examples:
  RQ2 ▶ Step 4: recoverability · 16/112 runs █░░░░░░░░░ · ETA ≤29m40s
  RQ2 · idle
"""
import json
import os
import sys
import time
from pathlib import Path

PROGRESS_DIR = Path(__file__).resolve().parent.parent / "results" / "rq2"
BAR = 10


def fmt(secs: float) -> str:
    secs = int(max(secs, 0))
    if secs < 60:
        return f"{secs}s"
    if secs < 3600:
        return f"{secs // 60}m{secs % 60:02d}s"
    return f"{secs // 3600}h{secs % 3600 // 60:02d}m"


def alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except Exception:
        return False


def main():
    try:
        sys.stdin.read()                      # Claude Code sends session JSON; not needed
    except Exception:
        pass
    lines = []
    for f in sorted(PROGRESS_DIR.glob("_progress_*.json")):
        try:
            s = json.loads(f.read_text())
        except Exception:
            continue
        if not s.get("finished") and alive(s.get("pid")):
            lines.append(describe(s))
    print(" | ".join(lines) if lines else "idle")


def describe(s) -> str:
    done, total = s.get("done", 0), max(s.get("total", 0), 1)
    bar = "█" * round(BAR * done / total) + "░" * (BAR - round(BAR * done / total))
    task = s.get("step", "RQ2").split(" (")[0]          # "Step 4: recoverability (replanning)" -> "Step 4: recoverability"
    unit = s.get("unit") or ("runs" if s.get("job_limit") else "items")

    now = time.time()
    elapsed = now - s.get("started", now)
    remaining = total - done
    if s.get("deadline") and s.get("parallel") and remaining <= s["parallel"]:
        eta = f"≤{fmt(s['deadline'] - now)}"     # everything left is already running; time limit bounds it
    elif done:
        e = elapsed / done * remaining
        if s.get("deadline"):
            e = min(e, s["deadline"] - now)
        eta = fmt(e)
    else:
        eta = f"≤{fmt(s['deadline'] - now)}" if s.get("deadline") else "…"
    return f"▶ {task} · {done}/{total} {unit} {bar} · ETA {eta}"


if __name__ == "__main__":
    main()
