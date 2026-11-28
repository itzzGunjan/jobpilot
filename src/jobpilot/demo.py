"""The public demo: one read-only account filled with sample data.

Run with JOBPILOT_DEMO=1. Visitors click "Explore the live demo" and see a real dashboard
(jobs from a real search, with sample application statuses). Nothing can be changed, nobody
can sign up, and no browser is ever started, because applying only works on your own
computer."""

from __future__ import annotations

import json
import secrets
from pathlib import Path

from jobpilot.accounts import Accounts, User
from jobpilot.db import Tracker
from jobpilot.match import Job, Score

DEMO_EMAIL = "demo@jobpilot.example"
DEMO_DIR = Path(__file__).parent / "demo_data"
READ_ONLY = (
    "This is a read-only demo with sample data. To search and apply for real, "
    "run jobpilot on your own computer: github.com/itzzGunjan/jobpilot"
)


def ensure_demo_account(accounts: Accounts) -> User:
    """Create the demo account and its sample data once (idempotent)."""
    user = accounts.by_email(DEMO_EMAIL)
    if not user:
        user = accounts.sign_up(DEMO_EMAIL, "Demo Candidate", secrets.token_urlsafe(24))
    if not user.profile_path.exists():
        resume = user.home / "resume.pdf"
        resume.write_bytes((DEMO_DIR / "resume.pdf").read_bytes())
        profile = (DEMO_DIR / "profile.yaml").read_text(encoding="utf-8")
        user.profile_path.write_text(
            profile.replace("/nonexistent/demo-resume.pdf", str(resume)), encoding="utf-8"
        )
    tracker = Tracker(user.db_path)
    if not tracker.conn.execute("SELECT 1 FROM jobs LIMIT 1").fetchone():
        for item in json.loads((DEMO_DIR / "jobs.json").read_text(encoding="utf-8")):
            job = Job(**item["job"])
            tracker.save_job(
                job, Score(item["score"], item["reasons"], rejected=item["rejected"]), commit=False
            )
            if item.get("status"):
                status, detail = item["status"]
                hours_ago = secrets.randbelow(72)  # spread over the last three days
                tracker.conn.execute(
                    "INSERT INTO applications (key, status, detail, at) "
                    "VALUES (?, ?, ?, datetime('now', 'localtime', ?))",
                    (job.key, status, detail, f"-{hours_ago} hours"),
                )
        tracker.conn.commit()
    return user
