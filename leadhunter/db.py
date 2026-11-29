"""SQLite store: businesses, intent signals, jobs and a task queue.

The database runs in WAL mode so several worker processes (or Claude
subagents) can claim tasks from the same job at the same time.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import time
import unicodedata
from pathlib import Path
from typing import Any, Iterable

DEFAULT_DB = os.environ.get("LEADHUNTER_DB", str(Path("leadhunter-data") / "leads.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS businesses (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    norm_name TEXT,
    category TEXT,
    address TEXT,
    city TEXT,
    region TEXT,
    country TEXT,
    lat REAL,
    lng REAL,
    cell TEXT,
    phone TEXT,
    norm_phone TEXT,
    website TEXT,
    email TEXT,
    emails TEXT DEFAULT '[]',
    email_status TEXT,
    socials TEXT DEFAULT '{}',
    tech TEXT DEFAULT '{}',
    rating REAL,
    reviews INTEGER,
    opening_hours TEXT,
    osm_id TEXT UNIQUE,
    gmaps_id TEXT UNIQUE,
    sources TEXT DEFAULT '[]',
    query TEXT,
    score INTEGER,
    score_reasons TEXT,
    enriched_at REAL,
    created_at REAL,
    updated_at REAL
);
CREATE INDEX IF NOT EXISTS ix_biz_cell ON businesses(norm_name, cell);
CREATE INDEX IF NOT EXISTS ix_biz_phone ON businesses(norm_phone);
CREATE INDEX IF NOT EXISTS ix_biz_score ON businesses(score);

CREATE TABLE IF NOT EXISTS signals (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    external_id TEXT NOT NULL,
    query TEXT,
    title TEXT,
    url TEXT,
    author TEXT,
    community TEXT,
    text TEXT,
    links TEXT DEFAULT '[]',
    emails TEXT DEFAULT '[]',
    metrics TEXT DEFAULT '{}',
    intent_score INTEGER,
    intent_reasons TEXT,
    posted_at REAL,
    created_at REAL,
    UNIQUE(source, external_id)
);

CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    title TEXT,
    params TEXT,
    status TEXT DEFAULT 'open',
    created_at REAL
);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY,
    job_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL,
    status TEXT DEFAULT 'pending',
    attempts INTEGER DEFAULT 0,
    worker TEXT,
    result_count INTEGER,
    error TEXT,
    updated_at REAL
);
CREATE INDEX IF NOT EXISTS ix_tasks_job ON tasks(job_id, status);
"""

# Fields a later source may fill in when an earlier one left them empty.
MERGE_FIELDS = [
    "category", "address", "city", "region", "country", "lat", "lng", "phone",
    "website", "rating", "reviews", "opening_hours", "osm_id", "gmaps_id", "query", "maps_url", "closed",
]

# Columns added after v0.1.0; created on first connect of an older database.
LATER_COLUMNS = {"maps_url": "TEXT", "other_phones": "TEXT DEFAULT '[]'", "closed": "TEXT"}


def connect(path: str | None = None) -> sqlite3.Connection:
    path = path or DEFAULT_DB
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=60, isolation_level=None, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA busy_timeout=60000")
    con.execute("PRAGMA synchronous=NORMAL")
    con.executescript(SCHEMA)
    have = {r["name"] for r in con.execute("PRAGMA table_info(businesses)")}
    for col, typ in LATER_COLUMNS.items():
        if col not in have:
            con.execute(f"ALTER TABLE businesses ADD COLUMN {col} {typ}")
    return con


# ---------------------------------------------------------------- helpers

def norm_name(name: str) -> str:
    text = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def norm_phone(phone: str | None) -> str | None:
    if not phone:
        return None
    digits = re.sub(r"\D", "", phone)
    return digits[-9:] if len(digits) >= 7 else None


def cell(lat: float | None, lng: float | None) -> str | None:
    """About 300 m grid cell, used to match the same place from two sources."""
    if lat is None or lng is None:
        return None
    return f"{round(lat * 333)}:{round(lng * 333)}"


def _now() -> float:
    return time.time()


# ---------------------------------------------------------------- businesses

def find_existing(con: sqlite3.Connection, rec: dict[str, Any]) -> sqlite3.Row | None:
    if rec.get("gmaps_id"):
        row = con.execute("SELECT * FROM businesses WHERE gmaps_id=?", (rec["gmaps_id"],)).fetchone()
        if row:
            return row
    if rec.get("osm_id"):
        row = con.execute("SELECT * FROM businesses WHERE osm_id=?", (rec["osm_id"],)).fetchone()
        if row:
            return row
    nn, c = norm_name(rec.get("name", "")), cell(rec.get("lat"), rec.get("lng"))
    if nn and c:
        row = con.execute("SELECT * FROM businesses WHERE norm_name=? AND cell=?", (nn, c)).fetchone()
        if row:
            return row
    np_ = norm_phone(rec.get("phone"))
    if nn and np_:
        row = con.execute("SELECT * FROM businesses WHERE norm_phone=? AND norm_name=?", (np_, nn)).fetchone()
        if row:
            return row
    return None


def upsert_business(con: sqlite3.Connection, rec: dict[str, Any], source: str) -> tuple[int, bool]:
    """Insert or merge one business. Returns (id, created)."""
    if not rec.get("name"):
        raise ValueError("business record needs a name")
    con.execute("BEGIN IMMEDIATE")
    try:
        row = find_existing(con, rec)
        now = _now()
        if row is None:
            data = {k: rec.get(k) for k in MERGE_FIELDS}
            data.update(
                name=rec["name"], norm_name=norm_name(rec["name"]), cell=cell(rec.get("lat"), rec.get("lng")),
                norm_phone=norm_phone(rec.get("phone")), sources=json.dumps([source]),
                created_at=now, updated_at=now,
            )
            cols = ",".join(data)
            cur = con.execute(f"INSERT INTO businesses ({cols}) VALUES ({','.join('?' * len(data))})", list(data.values()))
            con.execute("COMMIT")
            return cur.lastrowid, True
        updates: dict[str, Any] = {}
        for k in MERGE_FIELDS:
            new = rec.get(k)
            if new in (None, ""):
                continue
            old = row[k]
            # Google Maps ratings and review counts are fresher than OSM data.
            if old in (None, "") or (k in ("rating", "reviews") and source == "gmaps"):
                updates[k] = new
        sources = set(json.loads(row["sources"] or "[]")) | {source}
        updates["sources"] = json.dumps(sorted(sources))
        if "phone" in updates:
            updates["norm_phone"] = norm_phone(updates["phone"])
        if "lat" in updates or "lng" in updates:
            updates["cell"] = cell(updates.get("lat", row["lat"]), updates.get("lng", row["lng"]))
        updates["updated_at"] = now
        sets = ",".join(f"{k}=?" for k in updates)
        con.execute(f"UPDATE businesses SET {sets} WHERE id=?", [*updates.values(), row["id"]])
        con.execute("COMMIT")
        return row["id"], False
    except Exception:
        con.execute("ROLLBACK")
        raise


def update_business(con: sqlite3.Connection, biz_id: int, **fields: Any) -> None:
    if not fields:
        return
    for k in ("emails", "socials", "tech", "other_phones"):
        if k in fields and not isinstance(fields[k], str):
            fields[k] = json.dumps(fields[k])
    fields["updated_at"] = _now()
    sets = ",".join(f"{k}=?" for k in fields)
    con.execute(f"UPDATE businesses SET {sets} WHERE id=?", [*fields.values(), biz_id])


# ---------------------------------------------------------------- signals

def upsert_signal(con: sqlite3.Connection, rec: dict[str, Any]) -> bool:
    data = dict(rec)
    for k in ("links", "emails", "metrics"):
        if k in data and not isinstance(data[k], str):
            data[k] = json.dumps(data[k])
    data["created_at"] = _now()
    cols = ",".join(data)
    cur = con.execute(
        f"INSERT OR IGNORE INTO signals ({cols}) VALUES ({','.join('?' * len(data))})", list(data.values())
    )
    return cur.rowcount == 1


# ---------------------------------------------------------------- jobs and tasks

def create_job(con: sqlite3.Connection, kind: str, title: str, params: dict[str, Any]) -> int:
    cur = con.execute(
        "INSERT INTO jobs (kind, title, params, created_at) VALUES (?,?,?,?)",
        (kind, title, json.dumps(params), _now()),
    )
    return cur.lastrowid


def add_tasks(con: sqlite3.Connection, job_id: int, kind: str, payloads: Iterable[dict[str, Any]]) -> int:
    rows = [(job_id, kind, json.dumps(p), _now()) for p in payloads]
    con.execute("BEGIN IMMEDIATE")
    con.executemany("INSERT INTO tasks (job_id, kind, payload, updated_at) VALUES (?,?,?,?)", rows)
    con.execute("COMMIT")
    return len(rows)


def claim_task(con: sqlite3.Connection, job_id: int, worker: str, max_attempts: int = 3) -> sqlite3.Row | None:
    """Atomically take the next pending task. Safe across processes."""
    con.execute("BEGIN IMMEDIATE")
    try:
        row = con.execute(
            "SELECT * FROM tasks WHERE job_id=? AND status='pending' AND attempts<? ORDER BY id LIMIT 1",
            (job_id, max_attempts),
        ).fetchone()
        if row is None:
            con.execute("COMMIT")
            return None
        con.execute(
            "UPDATE tasks SET status='running', worker=?, attempts=attempts+1, updated_at=? WHERE id=?",
            (worker, _now(), row["id"]),
        )
        con.execute("COMMIT")
        return row
    except Exception:
        con.execute("ROLLBACK")
        raise


def finish_task(con: sqlite3.Connection, task_id: int, status: str, result_count: int = 0, error: str | None = None) -> None:
    con.execute(
        "UPDATE tasks SET status=?, result_count=?, error=?, updated_at=? WHERE id=?",
        (status, result_count, (error or "")[:500] or None, _now(), task_id),
    )


def reset_stale(con: sqlite3.Connection, job_id: int, older_than_s: float = 900) -> int:
    """Put tasks left 'running' by a crashed worker back in the queue."""
    cur = con.execute(
        "UPDATE tasks SET status='pending' WHERE job_id=? AND status='running' AND updated_at<?",
        (job_id, _now() - older_than_s),
    )
    return cur.rowcount


def retry_failed(con: sqlite3.Connection, job_id: int) -> int:
    cur = con.execute(
        "UPDATE tasks SET status='pending', attempts=0 WHERE job_id=? AND status IN ('failed','blocked')", (job_id,)
    )
    return cur.rowcount


def job_status(con: sqlite3.Connection, job_id: int) -> dict[str, Any]:
    job = con.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if job is None:
        raise SystemExit(f"No job {job_id}")
    counts = {r["status"]: r["n"] for r in con.execute(
        "SELECT status, COUNT(*) n FROM tasks WHERE job_id=? GROUP BY status", (job_id,))}
    found = con.execute("SELECT COALESCE(SUM(result_count),0) FROM tasks WHERE job_id=?", (job_id,)).fetchone()[0]
    return {"job": job_id, "kind": job["kind"], "title": job["title"], "tasks": counts, "records_seen": found}
