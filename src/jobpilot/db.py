"""SQLite tracker: every job seen and every application attempt, so nothing is applied
to twice and you can see what happened."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from jobpilot.match import Job, Score

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    key TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    title TEXT NOT NULL,
    company TEXT NOT NULL,
    url TEXT NOT NULL,
    apply_type TEXT NOT NULL,
    apply_url TEXT,
    score INTEGER NOT NULL,
    rejected TEXT,
    reasons TEXT NOT NULL,
    job_json TEXT NOT NULL,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL REFERENCES jobs(key),
    status TEXT NOT NULL,   -- applied | needs_manual | external | failed | skipped | ask_you
    detail TEXT,
    at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS applications_key ON applications(key);
"""

# Once a job reaches one of these, it is never attempted again automatically.
FINAL = ("applied", "needs_manual", "external", "skipped")


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Tracker:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def save_job(self, job: Job, s: Score, commit: bool = True) -> None:
        reasons = "; ".join(s.reasons)
        self.conn.execute(
            """INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(key) DO UPDATE SET score=excluded.score, rejected=excluded.rejected,
               reasons=excluded.reasons, job_json=excluded.job_json, last_seen=excluded.last_seen""",
            (job.key, job.source, job.title, job.company, job.url, job.apply_type, job.apply_url,
             s.value, s.rejected, reasons, json.dumps(asdict(job)), now(), now()),
        )
        if commit:
            self.conn.commit()

    def all_jobs(self) -> list[Job]:
        return [Job(**json.loads(r["job_json"]))
                for r in self.conn.execute("SELECT job_json FROM jobs")]

    def record(self, key: str, status: str, detail: str = "") -> None:
        self.conn.execute(
            "INSERT INTO applications (key, status, detail, at) VALUES (?,?,?,?)",
            (key, status, detail, now()),
        )
        self.conn.commit()

    def status(self, key: str) -> str | None:
        row = self.conn.execute(
            "SELECT status FROM applications WHERE key=? ORDER BY id DESC LIMIT 1", (key,)
        ).fetchone()
        return row["status"] if row else None

    def done(self, key: str) -> bool:
        return self.status(key) in FINAL

    def count_status(self, status: str) -> int:
        """Jobs whose latest status is `status`."""
        return self.conn.execute(
            """SELECT COUNT(*) FROM jobs j WHERE (SELECT status FROM applications a
               WHERE a.key=j.key ORDER BY id DESC LIMIT 1) = ?""", (status,)).fetchone()[0]

    def applied_today(self, source: str) -> int:
        return self.conn.execute(
            """SELECT COUNT(*) FROM applications a JOIN jobs j ON j.key=a.key
               WHERE j.source=? AND a.status='applied' AND date(a.at)=date('now','localtime')""",
            (source,),
        ).fetchone()[0]

    def candidates(self, sources: list[str], apply_types: list[str], min_score: int) -> list[Job]:
        """Matching jobs not yet attempted, best first."""
        marks = ",".join("?" * len(sources))
        types = ",".join("?" * len(apply_types))
        rows = self.conn.execute(
            f"""SELECT key, job_json FROM jobs WHERE source IN ({marks})
                AND apply_type IN ({types}) AND rejected IS NULL AND score >= ?
                ORDER BY score DESC, last_seen DESC""",
            (*sources, *apply_types, min_score),
        ).fetchall()
        return [Job(**json.loads(r["job_json"])) for r in rows if not self.done(r["key"])]

    def rows(self) -> list[sqlite3.Row]:
        return self.conn.execute(
            """SELECT j.*, (SELECT status FROM applications a WHERE a.key=j.key
                            ORDER BY id DESC LIMIT 1) AS status,
                      (SELECT detail FROM applications a WHERE a.key=j.key
                            ORDER BY id DESC LIMIT 1) AS detail,
                      (SELECT at FROM applications a WHERE a.key=j.key
                            ORDER BY id DESC LIMIT 1) AS status_at
               FROM jobs j ORDER BY COALESCE(status='applied', 0) DESC, score DESC"""
        ).fetchall()
