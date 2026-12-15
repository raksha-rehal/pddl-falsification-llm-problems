"""Shared progress file for the RQ2 scripts, read by scripts/status_rq2.py (Claude status bar).

Each RQ2 script calls:
    p = Progress("replan", total=480, step="Step 4: recoverability")
    p.update(done, note="...", counts={"recoverable": 3, ...})
    p.finish()
and the status bar shows the current stage, done/total, a bar, the counts and an ETA.
"""
import json
import os
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROGRESS_DIR = ROOT / "results" / "rq2"            # one _progress_<name>.json per running job


class Progress:
    def __init__(self, stage: str, total: int, step: str = "", max_seconds: float = None,
                 parallel: int = None, job_limit: float = None, name: str = "main", unit: str = None):
        self.path = PROGRESS_DIR / f"_progress_{name}.json"
        # max_seconds: a hard upper bound on how long this stage can take (e.g. the time limit when
        # every job runs in parallel); the status bar never shows an ETA beyond it.
        self.state = {"deadline": time.time() + max_seconds if max_seconds else None, "stage": stage, "step": step, "total": total, "done": 0, "note": "",
                      "counts": {}, "started": time.time(), "updated": time.time(),
                      "finished": False, "pid": os.getpid(), "parallel": parallel, "job_limit": job_limit, "unit": unit}
        self._write()

    def update(self, done: int, note: str = "", counts: dict = None, total: int = None):
        self.state.update(done=done, note=note, updated=time.time())
        if counts is not None:
            self.state["counts"] = counts
        if total is not None:
            self.state["total"] = total
        self._write()

    def finish(self, note: str = "done"):
        self.state.update(done=self.state["total"], note=note, finished=True, updated=time.time())
        self._write()

    def _write(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state))
        tmp.replace(self.path)                     # atomic: the status bar never reads half a file
