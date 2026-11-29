"""The web app: `jobpilot ui` serves it on http://localhost:8765.

People sign up with Google or email. Each account has its own workspace (profile,
resume, jobs database, application history, browser login), and every API call only
ever touches the signed-in person's workspace.

The browser work (searching, applying) runs as the normal `jobpilot` command in a
background process with JOBPILOT_HOME set to that person's workspace, one task per
person at a time. That process has no terminal, so top-tier companies are never applied
to from a run: they wait in "Waiting for your OK" until the person approves them."""

from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import sys
import threading
from pathlib import Path
from typing import Literal
from urllib.parse import urlencode

import httpx
import yaml
from fastapi import Depends, FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.sessions import SessionMiddleware

from jobpilot.accounts import AccountError, Accounts, User
from jobpilot.config import ROOT, load
from jobpilot.db import Tracker
from jobpilot.match import is_top_tier, my_skills, resume_text
from jobpilot.resume_parse import parse as parse_resume

WEB_DIR = Path(__file__).parent / "web"
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


class Runner:
    """Runs one jobpilot command at a time and keeps its output."""

    def __init__(self, command: list[str] | None = None, env: dict[str, str] | None = None):
        self.command = command or [sys.executable, "-m", "jobpilot.cli"]
        self.extra_env = env or {}
        self.lines: list[str] = []
        self.task: str | None = None
        self.exit_code: int | None = None
        self.proc: subprocess.Popen | None = None
        self.lock = threading.Lock()

    @property
    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def start(self, label: str, args: list[str]) -> None:
        with self.lock:
            if self.running:
                raise RuntimeError(f"busy: {self.task}")
            self.lines, self.task, self.exit_code = [], label, None
            env = {**os.environ, "PYTHONUNBUFFERED": "1", "NO_COLOR": "1", "COLUMNS": "120",
                   "TERM": "dumb", "PYTHONIOENCODING": "utf-8", **self.extra_env}
            self.proc = subprocess.Popen(
                [*self.command, *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                env=env, bufsize=1,
            )
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        assert self.proc and self.proc.stdout
        for line in self.proc.stdout:
            self.lines.append(ANSI.sub("", line.rstrip("\n")))
        self.exit_code = self.proc.wait()

    def stop(self) -> None:
        if self.running and self.proc:
            self.proc.terminate()

    def state(self, since: int = 0) -> dict:
        return {"running": self.running, "task": self.task, "exit_code": self.exit_code,
                "lines": self.lines[since:], "next": len(self.lines)}


class RunRequest(BaseModel):
    action: Literal["search", "apply", "dry_run", "apply_job", "open_job", "login",
                    "schedule_on", "schedule_off"]
    site: Literal["naukri", "glassdoor", "indeed"] = "naukri"  # for login
    at: str = Field("10:30", pattern=r"^([01]?\d|2[0-3]):[0-5]\d$")  # for schedule_on
    sources: list[str] = Field(default_factory=lambda: ["naukri", "linkedin", "bigtech", "companies"])
    limit: int = Field(10, ge=1, le=45)
    key: str | None = None  # for apply_job / open_job


class StatusRequest(BaseModel):
    status: Literal["applied", "skipped"]


class ProfileUpdate(BaseModel):
    name: str | None = Field(None, max_length=100)
    phone: str | None = Field(None, max_length=40)
    location: str | None = Field(None, max_length=80)
    linkedin: str | None = Field(None, max_length=200)
    github: str | None = Field(None, max_length=200)
    portfolio: str | None = Field(None, max_length=200)
    highest_qualification: str | None = Field(None, max_length=60)
    degree: str | None = Field(None, max_length=150)
    college: str | None = Field(None, max_length=150)
    graduation_year: int | None = Field(None, ge=1970, le=2100)
    cgpa: float | None = Field(None, ge=0, le=10)
    current_ctc_lpa: float | None = None
    expected_ctc_lpa: float | None = None
    notice_period_days: int | None = None
    experience_years: float | None = Field(None, ge=0, le=50)
    experience_months: int | None = Field(None, ge=0, le=600)
    min_score: int | None = Field(None, ge=0, le=100)
    max_per_run: int | None = Field(None, ge=1, le=45)


# Editable fields -> their key in profile.yaml (nested keys are written under their section).
PROFILE_KEYS = {"name": None, "phone": None, "location": None, "linkedin": None, "github": None,
                "portfolio": None, "highest_qualification": None, "degree": None, "college": None,
                "graduation_year": None, "cgpa": None, "current_ctc_lpa": None,
                "expected_ctc_lpa": None, "notice_period_days": None, "experience_years": None,
                "experience_months": None, "min_score": "match", "max_per_run": "apply"}
# These always need a value: blank means "leave as is".
REQUIRED_FIELDS = ("name", "location", "experience_years", "experience_months", "min_score",
                   "max_per_run")
# Details read from a resume that the profile page shows and lets you edit.
RESUME_FIELDS = ("name", "phone", "location", "linkedin", "github", "portfolio",
                 "experience_months", "highest_qualification", "degree", "college",
                 "graduation_year", "cgpa")


def set_yaml_scalar(text: str, key: str, value, section: str | None = None) -> str:
    """Change one `key: value` line in place, keeping the file's comments and layout."""
    rendered = "null" if value is None else yaml.safe_dump(value).strip().removesuffix("...").strip()
    indent = "  " if section else ""
    pattern = re.compile(rf"^({indent}{re.escape(key)}:[ \t]*)([^#\n]*?)([ \t]*#.*)?$", re.M)
    if section:  # only inside that section's block
        start = re.search(rf"^{re.escape(section)}:\s*$", text, re.M)
        if not start:
            return text + f"\n{section}:\n  {key}: {rendered}\n"
        end = re.search(r"^\S", text[start.end():], re.M)
        stop = start.end() + end.start() if end else len(text)
        block = text[start.end():stop]
        if pattern.search(block):
            block = pattern.sub(lambda m: f"{m.group(1)}{rendered}{m.group(3) or ''}", block, 1)
        else:
            block = f"\n  {key}: {rendered}" + block
        return text[:start.end()] + block + text[stop:]
    if pattern.search(text):
        return pattern.sub(lambda m: f"{m.group(1)}{rendered}{m.group(3) or ''}", text, 1)
    return text.rstrip("\n") + f"\n{key}: {rendered}\n"


class Credentials(BaseModel):
    email: str
    password: str
    name: str = ""


class Onboarding(BaseModel):
    name: str = Field(min_length=1)
    phone: str = ""
    location: str = Field(min_length=1)
    linkedin: str = ""
    github: str = ""
    portfolio: str = ""
    experience_years: float | None = Field(None, ge=0, le=50)
    experience_months: int | None = Field(None, ge=0, le=600)  # wins over years when given
    highest_qualification: str = ""
    degree: str = ""
    college: str = ""
    graduation_year: int | None = Field(None, ge=1970, le=2100)
    cgpa: float | None = Field(None, ge=0, le=10)
    current_ctc_lpa: float | None = None
    expected_ctc_lpa: float | None = None
    notice_period_days: int | None = None
    keywords: list[str] = Field(min_length=1)
    locations: list[str] = Field(min_length=1)


GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO = "https://openidconnect.googleapis.com/v1/userinfo"
ALL_SOURCES = ["naukri", "linkedin", "glassdoor", "amazon", "google", "microsoft",
               "greenhouse", "lever", "ashby", "smartrecruiters"]
ALL_TYPES = ["naukri", "external", "glassdoor_easy", "linkedin", "company_site",
             "greenhouse", "lever", "ashby", "smartrecruiters"]


def session_secret(data_dir: Path) -> str:
    """JOBPILOT_SECRET, or a random key created once and kept in data/secret.key."""
    if os.environ.get("JOBPILOT_SECRET"):
        return os.environ["JOBPILOT_SECRET"]
    path = data_dir / "secret.key"
    if not path.exists():
        data_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_hex(32), encoding="utf-8")
        path.chmod(0o600)
    return path.read_text(encoding="utf-8").strip()


def new_profile(user: User, body: Onboarding) -> str:
    """A complete profile.yaml for a new account, from the example plus their answers."""
    data = yaml.safe_load((ROOT / "profile.example.yaml").read_text(encoding="utf-8"))
    first, _, last = body.name.strip().partition(" ")
    months = body.experience_months
    if months is None:
        months = round((body.experience_years or 0) * 12)
    data.update(
        name=body.name.strip(), first_name=first, last_name=last or first, email=user.email,
        phone=body.phone, location=body.location, linkedin=body.linkedin, github=body.github,
        portfolio=body.portfolio, resume_pdf=str(user.home / "resume.pdf"), current_company="",
        current_title="", experience_years=round(months / 12, 2), experience_months=months,
        highest_qualification=body.highest_qualification or data.get("highest_qualification", ""),
        degree=body.degree or data.get("degree", ""), college=body.college,
        graduation_year=body.graduation_year or data.get("graduation_year"), cgpa=body.cgpa,
        current_ctc_lpa=body.current_ctc_lpa, expected_ctc_lpa=body.expected_ctc_lpa,
        notice_period_days=body.notice_period_days,
    )
    data["search"]["keywords"] = [k.strip() for k in body.keywords if k.strip()]
    data["search"]["locations"] = [x.strip().lower() for x in body.locations if x.strip()]
    data["match"]["locations"] = sorted(
        {*data["match"]["locations"], *(x.strip().lower() for x in body.locations if x.strip())})
    header = (f"# jobpilot profile for {body.name.strip()} ({user.email}).\n"
              "# Created in the web app. Edit freely; see profile.example.yaml for every option.\n\n")
    return header + yaml.safe_dump(data, sort_keys=False, allow_unicode=True)


def create_app(
    data_dir: Path | None = None,
    owner: tuple[str, Path] | None = None,
    runner_factory=None,
    google: dict | None = None,
    http: httpx.Client | None = None,
    secure_cookies: bool = False,
    demo: bool = False,
) -> FastAPI:
    """data_dir: holds accounts.db, secret.key and users/<id>/ workspaces.
    owner: (email, folder) of the person who already uses jobpilot from the CLI.
    google: {"client_id", "client_secret", "redirect_uri"}, or None if not set up.
    demo: public read-only demo (see demo.py): one sample account, no sign-ups, no changes."""
    data_dir = data_dir or ROOT / "data"
    accounts = Accounts(data_dir / "accounts.db", data_dir / "users", owner)
    demo_user = None
    if demo:
        from jobpilot.demo import ensure_demo_account

        demo_user = ensure_demo_account(accounts)
        google = None
    runners: dict[str, Runner] = {}
    make_runner = runner_factory or (lambda user: Runner(env={"JOBPILOT_HOME": str(user.home)}))
    http = http or httpx.Client(timeout=20)

    app = FastAPI(title="jobpilot")
    app.add_middleware(SessionMiddleware, secret_key=session_secret(data_dir),
                       session_cookie="jobpilot_session", max_age=30 * 24 * 3600,
                       same_site="lax", https_only=secure_cookies)

    # -- who is asking -----------------------------------------------------------

    def current_user(request: Request) -> User:
        user = accounts.get(request.session.get("uid"))
        if not user:
            raise HTTPException(401, "Please sign in.")
        return user

    def onboarded_user(user: User = Depends(current_user)) -> User:
        if not user.onboarded:
            raise HTTPException(409, "Finish setting up your profile first.")
        return user

    def writable() -> None:
        """Every endpoint that changes something depends on this."""
        if demo:
            from jobpilot.demo import READ_ONLY

            raise HTTPException(403, READ_ONLY)

    def runner_for(user: User) -> Runner:
        if user.id not in runners:
            runners[user.id] = make_runner(user)
        return runners[user.id]

    # -- pages -------------------------------------------------------------------

    @app.get("/", include_in_schema=False)
    def index(request: Request):
        if not accounts.get(request.session.get("uid")):
            return RedirectResponse("/login", status_code=303)
        return FileResponse(WEB_DIR / "index.html")

    @app.get("/login", include_in_schema=False)
    def login_page(request: Request):
        if accounts.get(request.session.get("uid")):
            return RedirectResponse("/", status_code=303)
        return FileResponse(WEB_DIR / "login.html")

    # -- accounts ----------------------------------------------------------------

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict:
        return {"ok": True}

    @app.get("/auth/config")
    def auth_config() -> dict:
        return {"google": bool(google), "demo": demo}

    @app.post("/auth/demo")
    def demo_login(request: Request) -> dict:
        if not demo_user:
            raise HTTPException(404, "There is no demo on this server.")
        request.session.clear()
        request.session["uid"] = demo_user.id
        return {"ok": True}

    @app.post("/auth/signup", dependencies=[Depends(writable)])
    def signup(body: Credentials, request: Request) -> dict:
        try:
            user = accounts.sign_up(body.email, body.name, body.password)
        except AccountError as exc:
            raise HTTPException(400, str(exc)) from exc
        request.session.clear()
        request.session["uid"] = user.id
        return {"ok": True}

    @app.post("/auth/login", dependencies=[Depends(writable)])
    def login(body: Credentials, request: Request) -> dict:
        try:
            user = accounts.sign_in(body.email, body.password)
        except AccountError as exc:
            raise HTTPException(400, str(exc)) from exc
        request.session.clear()
        request.session["uid"] = user.id
        return {"ok": True}

    @app.post("/auth/logout")
    def logout(request: Request) -> dict:
        request.session.clear()
        return {"ok": True}

    @app.get("/auth/google")
    def google_start(request: Request):
        if not google:
            return RedirectResponse("/login?error=google_not_configured", status_code=303)
        state = secrets.token_urlsafe(24)
        request.session["oauth_state"] = state
        params = {
            "client_id": google["client_id"], "redirect_uri": google["redirect_uri"],
            "response_type": "code", "scope": "openid email profile", "state": state,
            "prompt": "select_account",
        }
        return RedirectResponse(f"{GOOGLE_AUTH}?{urlencode(params)}", status_code=303)

    @app.get("/auth/google/callback")
    def google_callback(request: Request, code: str = "", state: str = "", error: str = ""):
        expected = request.session.pop("oauth_state", None)
        if error or not code or not expected or not secrets.compare_digest(state, expected):
            return RedirectResponse("/login?error=google_cancelled", status_code=303)
        try:
            token = http.post(GOOGLE_TOKEN, data={
                "code": code, "client_id": google["client_id"],
                "client_secret": google["client_secret"],
                "redirect_uri": google["redirect_uri"], "grant_type": "authorization_code",
            }).raise_for_status().json()
            info = http.get(GOOGLE_USERINFO, headers={
                "Authorization": f"Bearer {token['access_token']}"}).raise_for_status().json()
        except (httpx.HTTPError, KeyError):
            return RedirectResponse("/login?error=google_failed", status_code=303)
        if not info.get("email_verified"):
            return RedirectResponse("/login?error=google_unverified", status_code=303)
        user = accounts.google(info["sub"], info["email"], info.get("name", ""), info.get("picture"))
        request.session.clear()
        request.session["uid"] = user.id
        return RedirectResponse("/", status_code=303)

    @app.get("/api/me")
    def me(user: User = Depends(current_user)) -> dict:
        return {"id": user.id, "email": user.email, "name": user.name,
                "picture": user.picture, "onboarded": user.onboarded, "demo": demo}

    @app.post("/api/onboarding", dependencies=[Depends(writable)])
    def onboarding(body: Onboarding, user: User = Depends(current_user)) -> dict:
        user.profile_path.write_text(new_profile(user, body), encoding="utf-8")
        load(user.profile_path)  # must be a valid profile
        return {"ok": True}

    @app.post("/api/resume", dependencies=[Depends(writable)])
    async def upload_resume(file: UploadFile, user: User = Depends(current_user)) -> dict:
        content = await file.read()
        if not content.startswith(b"%PDF") or len(content) > 10 * 1024 * 1024:
            raise HTTPException(400, "Please upload your resume as a PDF under 10 MB.")
        (user.home / "resume.pdf").write_bytes(content)
        if user.onboarded:  # point the profile at the uploaded file
            text = set_yaml_scalar(user.profile_path.read_text(encoding="utf-8"), "resume_pdf",
                                   str(user.home / "resume.pdf"))
            user.profile_path.write_text(text, encoding="utf-8")
        # What the resume says, so the page can fill the form. Nothing is saved from it
        # until the person checks it and presses Save.
        found = parse_resume(resume_text(user.home / "resume.pdf"))
        found.pop("email", None)  # the account's email is the one used
        return {"ok": True, "bytes": len(content), "found": found}

    # -- this person's jobs ------------------------------------------------------

    @app.get("/api/summary")
    def summary(user: User = Depends(onboarded_user)) -> dict:
        profile = load(user.profile_path)
        t = Tracker(user.db_path)
        counts = {s: t.count_status(s) for s in
                  ("applied", "ask_you", "needs_manual", "external", "failed", "skipped")}
        pending = len(t.candidates(ALL_SOURCES, ALL_TYPES, profile.match.min_score))
        total = t.conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        return {"name": profile.name, "counts": counts, "pending": pending, "total": total,
                "applied_today": t.applied_today("naukri"), "min_score": profile.match.min_score,
                "missing": profile.missing_for_apply()}

    @app.get("/api/jobs")
    def jobs(status: str = "matches", source: str = "", q: str = "", limit: int = 200,
             user: User = Depends(onboarded_user)) -> dict:
        profile = load(user.profile_path)
        rows = []
        for r in Tracker(user.db_path).rows():
            st = r["status"] or "pending"
            if status == "matches":
                if r["rejected"] or r["score"] < profile.match.min_score or st in (
                        "applied", "skipped"):
                    continue
            elif status == "rejected":
                if not r["rejected"]:
                    continue
            elif status != "all" and st != status:
                continue
            if source and r["source"] != source:
                continue
            if q and q.lower() not in f"{r['title']} {r['company']}".lower():
                continue
            rows.append({
                "key": r["key"], "title": r["title"], "company": r["company"],
                "source": r["source"], "apply_type": r["apply_type"], "score": r["score"],
                "reasons": r["reasons"], "rejected": r["rejected"], "status": st,
                "detail": r["detail"], "at": r["status_at"], "url": r["url"],
                "apply_url": r["apply_url"], "top_tier": is_top_tier(r["company"], profile),
                "locations": json.loads(r["job_json"]).get("locations", []),
            })
            if len(rows) >= limit:
                break
        return {"jobs": rows}

    @app.post("/api/jobs/{key:path}/status", dependencies=[Depends(writable)])
    def set_status(key: str, body: StatusRequest, user: User = Depends(onboarded_user)) -> dict:
        t = Tracker(user.db_path)
        if not t.conn.execute("SELECT 1 FROM jobs WHERE key=?", (key,)).fetchone():
            raise HTTPException(404, "unknown job")
        t.record(key, body.status, "marked in the web interface")
        return {"ok": True}

    @app.post("/api/run", dependencies=[Depends(writable)])
    def run(body: RunRequest, user: User = Depends(onboarded_user)) -> dict:
        if body.action == "search":
            args = ["search", "--sources", ",".join(body.sources)]
            label = "Searching " + ", ".join(body.sources)
        elif body.action == "schedule_on":
            args = ["schedule", "--at", body.at, "--email", user.email]
            label = f"Turning on the daily run at {body.at}"
        elif body.action == "schedule_off":
            args = ["schedule", "--off", "--email", user.email]
            label = "Turning off the daily run"
        elif body.action == "login":
            # Opens Chrome with this person's own saved browser profile.
            args = ["login", body.site]
            label = f"Logging in to {body.site.capitalize()}"
        elif body.action in ("apply", "dry_run"):
            args = ["apply", "--limit", str(body.limit), "--no-show"]
            if body.action == "dry_run":
                args.append("--dry-run")
            label = ("Dry run" if body.action == "dry_run" else "Applying") + " on Naukri"
        else:
            if not body.key:
                raise HTTPException(400, "key is required")
            # The person clicked Approve/Open for this job: that is their OK for top-tier ones.
            args = ["apply-job", body.key, "--approved"]
            if body.action == "open_job":
                args.append("--open-only")
            label = ("Opening " if body.action == "open_job" else "Applying to ") + body.key
        runner = runner_for(user)
        try:
            runner.start(label, args)
        except RuntimeError as exc:
            raise HTTPException(409, str(exc)) from exc
        return runner.state()

    @app.get("/api/run")
    def run_state(since: int = 0, user: User = Depends(current_user)) -> dict:
        return runner_for(user).state(since)

    @app.post("/api/run/stop", dependencies=[Depends(writable)])
    def run_stop(user: User = Depends(current_user)) -> dict:
        runner = runner_for(user)
        runner.stop()
        return runner.state()

    @app.get("/api/profile")
    def profile(user: User = Depends(onboarded_user)) -> dict:
        p = load(user.profile_path)
        return {
            **{f: getattr(p, f) for f in RESUME_FIELDS}, "email": p.email,
            "resume": str(p.resume_pdf), "resume_uploaded": p.resume_pdf.exists(),
            "current_ctc_lpa": p.current_ctc_lpa,
            "expected_ctc_lpa": p.expected_ctc_lpa, "notice_period_days": p.notice_period_days,
            "experience_years": p.experience_years, "experience_text": p.experience_text,
            "min_score": p.match.min_score,
            "max_per_run": p.apply.max_per_run, "keywords": p.search.keywords,
            "locations": p.search.locations, "ask_first": p.ask_first,
            "companies": [c.name for c in p.companies], "skills": sorted(my_skills(p)),
            "missing": p.missing_for_apply(),
        }

    @app.post("/api/profile", dependencies=[Depends(writable)])
    def update_profile(body: ProfileUpdate, user: User = Depends(onboarded_user)) -> dict:
        text = user.profile_path.read_text(encoding="utf-8")
        changes = body.model_dump(exclude_unset=True)
        for field, value in list(changes.items()):
            if isinstance(value, str):
                changes[field] = value = value.strip()
            if field in REQUIRED_FIELDS and value in (None, ""):
                del changes[field]  # these always need a value; blank means "leave as is"
            elif value is None and field in ("phone", "linkedin", "github", "portfolio",
                                             "highest_qualification", "degree", "college"):
                changes[field] = ""
        # Years and months are one fact: months win, and both are written so they agree.
        if changes.get("experience_months") is not None:
            changes["experience_years"] = round(changes["experience_months"] / 12, 2)
        elif changes.get("experience_years") is not None:
            changes["experience_months"] = round(changes["experience_years"] * 12)
        if changes.get("name"):
            first, _, last = changes["name"].partition(" ")
            changes.update(first_name=first, last_name=last.strip() or first)
        for field, value in changes.items():
            text = set_yaml_scalar(text, field, value, PROFILE_KEYS.get(field))
        load_check = user.profile_path.with_suffix(".check.yaml")
        load_check.write_text(text, encoding="utf-8")
        try:
            load(load_check)  # validate before replacing the real file
        finally:
            load_check.unlink(missing_ok=True)
        user.profile_path.write_text(text, encoding="utf-8")
        return profile(user)

    app.mount("/assets", StaticFiles(directory=WEB_DIR), name="assets")
    return app
