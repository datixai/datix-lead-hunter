"""Run a job's tasks with a pool of threads. Many processes (for example
several Claude subagents, or several PCs sharing a network drive) can run
`leadhunter work --job N` on the same database at the same time: each
task is claimed atomically, so no task runs twice.
"""

from __future__ import annotations

import os
import socket
import sys
import threading
import time
import traceback
from typing import Any, Callable

from . import db, enrich
from .net import Blocked
from .sources import gmaps, osm


def _runner(kind: str, opts: dict[str, Any]) -> Callable:
    if kind == "osm":
        return osm.run_task
    if kind == "gmaps":
        return lambda con, p, rq: gmaps.run_task(con, p, rq, headed=opts.get("headed", False), details=opts.get("details", False))
    if kind == "enrich":
        return enrich.enrich_one
    raise SystemExit(f"Unknown task kind {kind}")


def run_job(db_path: str, job_id: int, workers: int = 4, opts: dict[str, Any] | None = None,
            quiet: bool = False) -> dict[str, Any]:
    opts = opts or {}
    con = db.connect(db_path)
    job = con.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if job is None:
        raise SystemExit(f"No job {job_id}")
    db.reset_stale(con, job_id)
    stop = threading.Event()
    lock = threading.Lock()
    totals = {"done": 0, "failed": 0, "blocked": 0, "records": 0}
    base = f"{socket.gethostname()}:{os.getpid()}"

    def loop(n: int) -> None:
        wcon = db.connect(db_path)
        run = _runner(job["kind"], opts)
        try:
            while not stop.is_set():
                task = db.claim_task(wcon, job_id, f"{base}:{n}")
                if task is None:
                    return
                import json
                payload = json.loads(task["payload"])
                requeue = lambda p: db.add_tasks(wcon, job_id, task["kind"], [p])
                try:
                    count = run(wcon, payload, requeue)
                    db.finish_task(wcon, task["id"], "done", count)
                    with lock:
                        totals["done"] += 1
                        totals["records"] += count
                except Blocked as e:
                    db.finish_task(wcon, task["id"], "blocked", 0, str(e))
                    with lock:
                        totals["blocked"] += 1
                    if job["kind"] == "gmaps":
                        # Respect the block: stop every worker of this job.
                        stop.set()
                except SystemExit:
                    stop.set()
                    raise
                except Exception as e:
                    status = "pending" if task["attempts"] < 3 else "failed"
                    db.finish_task(wcon, task["id"], status, 0, f"{type(e).__name__}: {e}")
                    with lock:
                        totals["failed"] += status == "failed"
                    if os.environ.get("LEADHUNTER_DEBUG"):
                        traceback.print_exc()
                    time.sleep(2)
        finally:
            if job["kind"] == "gmaps":
                gmaps.close_current()
            wcon.close()

    threads = [threading.Thread(target=loop, args=(i,), daemon=True) for i in range(max(1, workers))]
    for t in threads:
        t.start()
    last = 0.0
    try:
        while any(t.is_alive() for t in threads):
            time.sleep(1)
            if not quiet and time.time() - last > 15:
                last = time.time()
                st = db.job_status(con, job_id)
                print(f"[job {job_id}] tasks {st['tasks']} records {st['records_seen']}", file=sys.stderr, flush=True)
    except KeyboardInterrupt:
        stop.set()
        print("Stopping after the current tasks finish...", file=sys.stderr)
        for t in threads:
            t.join(timeout=60)
    status = db.job_status(con, job_id)
    remaining = status["tasks"].get("pending", 0) + status["tasks"].get("running", 0)
    if not remaining:
        con.execute("UPDATE jobs SET status='done' WHERE id=?", (job_id,))
    status["this_run"] = totals
    if totals["blocked"] and job["kind"] == "gmaps":
        status["note"] = ("Google Maps blocked this machine. Workers stopped. Wait a few hours, then run "
                          f"'leadhunter retry --job {job_id}' and 'leadhunter work --job {job_id} --workers 1'.")
    return status
