"""jobpilot command line.

    jobpilot login naukri        log in once in the Chrome window jobpilot opens
    jobpilot search              find jobs on Naukri, LinkedIn, Glassdoor, big tech and
                                 company career pages, and score them against your resume
    jobpilot list                see the best matches
    jobpilot apply               apply on Naukri (fully automatic)
    jobpilot apply --source companies / glassdoor   fill forms; you check and submit
    jobpilot review              decide on top-tier (FAANG) jobs and jobs you apply to yourself
    jobpilot report              open the HTML report
    jobpilot ui                  the web interface on http://localhost:8765
    jobpilot run                 search + apply on Naukri (what the daily schedule runs)

Top-tier companies (profile.yaml: ask_first) are never applied to without asking you.
"""

from __future__ import annotations

import hashlib
import json
import os
import plistlib
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from jobpilot import applier, forms
from jobpilot.browser import chrome, page_of, pause, snapshot
from jobpilot.config import DATA, HOME, PROFILE_PATH, ROOT, Profile, load
from jobpilot.db import Tracker
from jobpilot.match import Job, is_top_tier, my_skills, score
from jobpilot.sources import ats, bigtech, glassdoor, linkedin, naukri

app = typer.Typer(help="Find jobs that match your resume and apply to them.",
                  no_args_is_help=True, add_completion=False)
console = Console()
DB_PATH = DATA / "jobpilot.db"

LOGIN_URLS = {
    "naukri": "https://www.naukri.com/nlogin/login",
    "glassdoor": "https://www.glassdoor.co.in/profile/login_input.htm",
    "indeed": "https://secure.indeed.com/auth",
}
ATS = ["greenhouse", "lever", "ashby", "smartrecruiters"]
FORM_SOURCES = {"companies": (ATS, ATS), "glassdoor": (["glassdoor"], ["glassdoor_easy"])}
ALL_SOURCES = ["naukri", "linkedin", "glassdoor", "amazon", "google", "microsoft", *ATS]
ALL_TYPES = ["naukri", "external", "glassdoor_easy", "linkedin", "company_site", *ATS]
# Jobs that a person has to apply to: jobpilot only finds them and opens them for you.
HUMAN_TYPES = ["external", "linkedin", "company_site"]


def _setup() -> tuple[Profile, set[str], Tracker]:
    profile = load()
    return profile, my_skills(profile), Tracker(DB_PATH)


@app.command()
def init() -> None:
    """Create profile.yaml (your details) from the example."""
    if PROFILE_PATH.exists():
        console.print(f"{PROFILE_PATH} already exists.")
    else:
        shutil.copy(ROOT / "profile.example.yaml", PROFILE_PATH)
        console.print(f"Created {PROFILE_PATH}. Fill in your details, then run `jobpilot check`.")


@app.command()
def check() -> None:
    """Check profile.yaml and show the skills read from your resume."""
    profile, mine, _ = _setup()
    console.print(f"[bold]{profile.name}[/] · {profile.experience_years:g} yrs · {profile.location}")
    console.print(f"Skills found in your resume ({len(mine)}): " + ", ".join(sorted(mine)))
    missing = profile.missing_for_apply()
    if missing:
        console.print("[yellow]Fill these in profile.yaml before applying:[/] " + ", ".join(missing))
    else:
        console.print("[green]Profile is ready for applying.")


@app.command()
def login(
    site: str = typer.Argument("naukri", help="naukri | glassdoor | indeed"),
    wait_minutes: int = typer.Option(10, help="without a terminal: how long to wait for you"),
) -> None:
    """Open Chrome so you can log in once. jobpilot remembers the login.

    From a terminal you press Enter when done. From the web app (no terminal) jobpilot
    notices the login by itself, or when you close the Chrome window."""
    if site not in LOGIN_URLS:
        raise typer.BadParameter(f"site must be one of {', '.join(LOGIN_URLS)}")
    with chrome(visible=True) as ctx:
        page = page_of(ctx)
        page.goto(LOGIN_URLS[site])
        console.print(f"Log in to {site} in the Chrome window that just opened "
                      "(OTP or captcha is fine).")
        if sys.stdin.isatty():
            input("When you're logged in, press Enter here... ")
        else:
            console.print("Waiting for you to log in. Close the Chrome window when you're done.")
            _wait_for_login(page, site, wait_minutes)
    if site == "naukri":  # check with a fresh browser: the window may have been closed
        with chrome(visible=False) as ctx:
            ok = naukri.is_logged_in(page_of(ctx))
        console.print("Logged in to Naukri. jobpilot will remember it." if ok else
                      "Naukri still shows you as logged out. Try again.")
    else:
        console.print(f"Saved. jobpilot will reuse your {site} login.")


def _wait_for_login(page, site: str, minutes: int) -> None:
    """Return when the site shows a logged-in page, the window is closed, or time is up."""
    logged_in_url = {"naukri": "/mnjuser/", "glassdoor": "/member/", "indeed": "/myjobs"}[site]
    for _ in range(minutes * 30):
        if page.is_closed() or logged_in_url in page.url:
            return
        page.wait_for_timeout(2000)


@app.command()
def search(
    sources: str = typer.Option("naukri,linkedin,glassdoor,bigtech,companies",
                                help="comma-separated: naukri, linkedin, glassdoor, bigtech, companies"),
    show: bool = typer.Option(False, help="show the browser window while searching"),
) -> None:
    """Find jobs, score them against your resume and save them."""
    profile, mine, tracker = _setup()
    wanted = {s.strip() for s in sources.split(",")}
    jobs: list[Job] = []
    if wanted & {"naukri", "glassdoor", "linkedin", "bigtech"}:
        with chrome(visible=show) as ctx:
            page = page_of(ctx)
            if "naukri" in wanted:
                found, logged_in = naukri.search(page, profile)
                jobs += found
                if not logged_in:
                    console.print("[dim]  (not logged in to Naukri: run `jobpilot login naukri` "
                                  "before applying)")
            if "linkedin" in wanted:
                jobs += linkedin.search(page, profile)
            if "glassdoor" in wanted:
                jobs += glassdoor.search(page, profile, interactive=show)
            if "bigtech" in wanted:
                jobs += bigtech.google(page, profile) + bigtech.microsoft(page, profile)
    if "bigtech" in wanted:
        jobs += bigtech.amazon(profile)
    if "companies" in wanted:
        jobs += ats.search(profile.companies)

    _score_and_save(jobs, profile, mine, tracker, "found")


def _score_and_save(jobs: list[Job], profile, mine, tracker: Tracker, verb: str) -> None:
    matched = []
    for job in jobs:
        s = score(job, profile, mine)
        tracker.save_job(job, s, commit=False)
        if s.ok and s.value >= profile.match.min_score:
            matched.append((s, job))
    tracker.conn.commit()
    console.print(f"\n[bold]{len(jobs)}[/] jobs {verb}, [bold green]{len(matched)}[/] match "
                  f"(score ≥ {profile.match.min_score}).")
    _table(sorted(matched, key=lambda x: -x[0].value)[:20], profile)


@app.command()
def rescore() -> None:
    """Score saved jobs again, e.g. after you change profile.yaml or your resume."""
    profile, mine, tracker = _setup()
    _score_and_save(tracker.all_jobs(), profile, mine, tracker, "re-scored")


@app.command("list")
def list_(min_score: int = typer.Option(None), limit: int = 40) -> None:
    """Show matching jobs you haven't applied to yet."""
    profile, mine, tracker = _setup()
    cutoff = profile.match.min_score if min_score is None else min_score
    jobs = tracker.candidates(ALL_SOURCES, ALL_TYPES, cutoff)[:limit]
    _table([(score(j, profile, mine), j) for j in jobs], profile)


def _table(rows, profile: Profile) -> None:
    t = Table(show_lines=False)
    for col in ("score", "title", "company", "where", "how", "why"):
        t.add_column(col, overflow="fold")
    for s, j in rows:
        star = " ★" if is_top_tier(j.company, profile) else ""
        t.add_row(str(s.value), j.title[:45], j.company[:24] + star, ", ".join(j.locations)[:22],
                  j.apply_type, "; ".join(s.reasons)[:50])
    console.print(t)


@app.command()
def apply(
    source: str = typer.Option("naukri", help="naukri | companies | glassdoor"),
    limit: int = typer.Option(None, help="max applications this run"),
    dry_run: bool = typer.Option(False, help="go through the motions without applying"),
    auto_submit: bool = typer.Option(False, help="companies/glassdoor: press Submit for you"),
    min_score: int = typer.Option(None),
    show: bool = typer.Option(True, help="show the browser window"),
) -> None:
    """Apply to the best matching jobs."""
    profile, mine, tracker = _setup()
    missing = profile.missing_for_apply()
    if missing and not dry_run:
        console.print("[red]Fill these in profile.yaml first:[/] " + ", ".join(missing))
        raise typer.Exit(1)
    cutoff = profile.match.min_score if min_score is None else min_score
    cap = limit or profile.apply.max_per_run
    if source == "naukri":
        _apply_naukri(profile, mine, tracker, cutoff, cap, dry_run, show)
    elif source in FORM_SOURCES:
        _apply_forms(source, profile, mine, tracker, cutoff, cap, dry_run, auto_submit)
    else:
        raise typer.BadParameter("source must be naukri, companies or glassdoor")


def _log(job: Job, status: str, detail: str) -> None:
    color = {"applied": "green", "external": "blue", "needs_manual": "yellow",
             "failed": "red", "dry_run": "cyan", "skipped": "dim",
             "ask_you": "magenta"}.get(status, "white")
    console.print(f"  [{color}]{status:<12}[/] {job.title[:48]} · {job.company[:24]} [dim]{detail}")


def _apply_naukri(profile, mine, tracker, cutoff, cap, dry_run, show) -> None:
    jobs = tracker.candidates(["naukri"], ["naukri"], cutoff)
    left_today = max(0, 45 - tracker.applied_today("naukri"))  # Naukri allows ~50 a day
    cap = min(cap, left_today)
    console.print(f"{len(jobs)} matching Naukri jobs not applied to yet; applying to up to {cap}.")
    if not jobs or not cap:
        return
    applied = 0
    with chrome(visible=show) as ctx:
        page = page_of(ctx)
        if not dry_run and not naukri.is_logged_in(page):
            console.print("[red]Not logged in to Naukri. Run `jobpilot login naukri` first.")
            raise typer.Exit(1)
        for job in jobs:
            if applied >= cap:
                break
            if is_top_tier(job.company, profile) and not dry_run:
                decision = _ask_top_tier(job, tracker)
                if decision != "yes":
                    if decision == "quit":
                        break
                    continue
            try:
                status, detail = naukri.apply(page, job, profile, mine, dry_run=dry_run)
            except naukri.QuotaReached as exc:
                console.print(f"[yellow]Naukri says: {exc}. Stopping for today.")
                break
            except Exception as exc:
                snapshot(page, f"naukri-error-{job.job_id}")
                status, detail = "failed", f"{type(exc).__name__}: {exc}"[:200]
            if status != "dry_run":
                tracker.record(job.key, status, detail)
            _log(job, status, detail)
            if status == "applied" and detail != "already applied earlier":
                applied += 1
                pause(profile.apply.delay_seconds)
            elif status == "dry_run":
                applied += 1
    console.print(f"\n[bold green]{applied}[/] {'checked' if dry_run else 'applied'} this run. "
                  "See everything with `jobpilot report`.")
    _notify_waiting(tracker)


def _apply_forms(source, profile, mine, tracker, cutoff, cap, dry_run, auto_submit) -> None:
    sources, types = FORM_SOURCES[source]
    jobs = tracker.candidates(sources, types, cutoff)[:cap]
    console.print(f"{len(jobs)} {source} jobs to go through.")
    if not auto_submit and not dry_run:
        console.print("For each job, jobpilot fills the form. You check it in Chrome and press "
                      "Submit there.")
    with chrome(visible=True) as ctx:
        for job in jobs:
            if is_top_tier(job.company, profile) and not dry_run:
                decision = _ask_top_tier(job, tracker)
                if decision == "quit":
                    break
                if decision != "yes":
                    continue
            try:
                status, detail, page = applier.apply(ctx, job, profile, mine,
                                                     auto_submit=auto_submit, dry_run=dry_run)
            except Exception as exc:
                status, detail, page = "failed", f"{type(exc).__name__}: {exc}"[:200], None
            if status in ("review", "needs_manual") and page and not dry_run:
                status, detail = _ask_user(job, status, detail, page)
                if status == "quit":
                    break
            if status != "dry_run":
                tracker.record(job.key, status, detail)
            _log(job, status, detail)
            if page and not page.is_closed():
                page.close()


def _ask_top_tier(job: Job, tracker: Tracker) -> str:
    """yes | no | later | quit. Without a terminal (daily schedule) the job waits for you."""
    if tracker.status(job.key) == "ask_you" and not sys.stdin.isatty():
        return "later"
    if not sys.stdin.isatty():
        tracker.record(job.key, "ask_you", "top-tier company: waiting for your OK")
        _log(job, "ask_you", "top-tier company: run `jobpilot review`")
        return "later"
    console.print(f"\n[bold magenta]★ Top-tier company[/] [bold]{job.title}[/] · {job.company} · "
                  f"{', '.join(job.locations)[:40]}\n  {job.url}")
    choice = input("Apply to this one? [y]es / [N]o / [l]ater / [q]uit > ").strip().lower()
    if choice == "y":
        return "yes"
    if choice == "q":
        return "quit"
    if choice == "l":
        tracker.record(job.key, "ask_you", "top-tier company: waiting for your OK")
        return "later"
    tracker.record(job.key, "skipped", "you said no")
    return "no"


def _notify_waiting(tracker: Tracker) -> None:
    waiting = tracker.count_status("ask_you")
    if not waiting:
        return
    msg = f"{waiting} top-tier job(s) are waiting for your OK: run jobpilot review"
    console.print(f"[magenta]{msg}")
    if not sys.stdin.isatty() and sys.platform == "darwin":  # desktop notification on a Mac
        subprocess.run(["osascript", "-e", f'display notification "{msg}" with title "jobpilot"'],
                       capture_output=True)


@app.command()
def review(min_score: int = typer.Option(None), limit: int = 30) -> None:
    """Go through jobs that need you: top-tier companies waiting for your OK, and matches
    on LinkedIn / big-tech / company sites that you apply to yourself."""
    profile, mine, tracker = _setup()
    cutoff = profile.match.min_score if min_score is None else min_score
    waiting = [j for j in tracker.candidates(ALL_SOURCES, ALL_TYPES, cutoff)
               if tracker.status(j.key) == "ask_you"]
    yourself = [j for j in tracker.candidates(ALL_SOURCES, HUMAN_TYPES, cutoff)
                if tracker.status(j.key) != "ask_you"]
    jobs = (waiting + yourself)[:limit]
    console.print(f"{len(waiting)} top-tier job(s) waiting for your OK, {len(yourself)} job(s) "
                  "to apply to yourself.")
    if not jobs:
        return
    with chrome(visible=True) as ctx:
        page = page_of(ctx)
        for job in jobs:
            top = "★ " if is_top_tier(job.company, profile) else ""
            s = score(job, profile, mine)
            console.print(f"\n[bold]{top}{job.title}[/] · {job.company} · "
                          f"{', '.join(job.locations)[:40]} · score {s.value} ({'; '.join(s.reasons)})")
            auto = job.apply_type in ("naukri", "glassdoor_easy", *ATS)
            options = "[a] jobpilot applies · " if auto else ""
            choice = input(f"{options}[o] open it, I apply · [s] skip · [Enter] later · [q] quit > ")
            choice = choice.strip().lower()
            if choice == "q":
                break
            if choice == "s":
                tracker.record(job.key, "skipped", "you skipped it")
            elif choice == "a" and auto:
                if job.apply_type == "naukri":
                    status, detail = naukri.apply(page, job, profile, mine)
                    form = None
                else:
                    status, detail, form = applier.apply(ctx, job, profile, mine,
                                                         auto_submit=False, dry_run=False)
                    if status in ("review", "needs_manual") and form:
                        status, detail = _ask_user(job, status, detail, form)
                if status != "quit":
                    tracker.record(job.key, status, detail)
                _log(job, status, detail)
            elif choice == "o":
                page.goto(job.apply_url or job.url, wait_until="domcontentloaded")
                done = input("Apply in Chrome. Did you apply? [y/N] ").strip().lower()
                if done == "y":
                    tracker.record(job.key, "applied", "applied by you")
                    _log(job, "applied", "applied by you")


def _ask_user(job: Job, status: str, detail: str, page) -> tuple[str, str]:
    console.print(f"\n[bold]{job.title}[/] · {job.company}")
    if status == "needs_manual":
        console.print(f"[yellow]{detail}[/] Fill the missing parts in the browser.")
    console.print("Press Submit in Chrome, then: [bold]Enter[/] = done · [bold]s[/] = skip · "
                  "[bold]q[/] = stop")
    choice = input("> ").strip().lower()
    if choice == "q":
        return "quit", ""
    if choice == "s":
        return "skipped", "skipped by you"
    if forms.submitted(page):
        return "applied", detail + " · submitted by you"
    sure = input("No confirmation seen on the page. Did it go through? [y/N] ").strip().lower()
    return ("applied", detail + " · you confirmed") if sure == "y" else ("needs_manual", detail)


@app.command("apply-job")
def apply_job(
    key: str = typer.Argument(..., help="job key, e.g. naukri:210722501350"),
    approved: bool = typer.Option(False, help="you already said yes (top-tier companies)"),
    open_only: bool = typer.Option(False, help="just open the job page for you"),
) -> None:
    """Apply to one job (used by the web interface's Approve / Open buttons)."""
    profile, mine, tracker = _setup()
    row = tracker.conn.execute("SELECT job_json FROM jobs WHERE key=?", (key,)).fetchone()
    if not row:
        console.print(f"[red]No saved job {key}")
        raise typer.Exit(1)
    job = Job(**json.loads(row["job_json"]))
    if is_top_tier(job.company, profile) and not approved:
        console.print("Top-tier company: approve it first (jobpilot review, or the web interface).")
        raise typer.Exit(1)
    manual = open_only or job.apply_type in HUMAN_TYPES
    if not manual and profile.missing_for_apply():
        console.print("[red]Fill these in your profile first:[/] " + ", ".join(profile.missing_for_apply()))
        raise typer.Exit(1)
    with chrome(visible=True) as ctx:
        page = page_of(ctx)
        if manual:
            page.goto(job.apply_url or job.url, wait_until="domcontentloaded")
            console.print(f"Opened {job.title} · {job.company}. Apply in Chrome, then mark it as "
                          "applied in jobpilot. Close the tab when you're done.")
            _wait_closed(page)
            return
        if job.apply_type == "naukri":
            status, detail = naukri.apply(page, job, profile, mine)
        else:
            status, detail, form = applier.apply(ctx, job, profile, mine,
                                                 auto_submit=False, dry_run=False)
            if status in ("review", "needs_manual") and form:
                console.print(f"{detail}. Check the form in Chrome and press Submit there; "
                              "jobpilot notices when it's sent.")
                status, detail = _wait_submitted(form, detail)
        tracker.record(job.key, status, detail)
        _log(job, status, detail)


def _wait_closed(page, minutes: int = 30) -> None:
    for _ in range(minutes * 30):
        if page.is_closed():
            return
        page.wait_for_timeout(2000)


def _wait_submitted(page, detail: str, minutes: int = 20) -> tuple[str, str]:
    """Wait (without a terminal) for you to submit a filled form in Chrome."""
    for _ in range(minutes * 30):
        if page.is_closed():
            return "needs_manual", detail + " · tab closed before a confirmation was seen"
        if forms.submitted(page):
            return "applied", detail + " · submitted by you"
        page.wait_for_timeout(2000)
    return "needs_manual", detail + " · not submitted within 20 minutes"


def load_env_file(path: Path) -> None:
    """Read KEY=value lines from .env (git-ignored) into the environment, without
    overriding anything already set. Keeps Google keys out of the code and off GitHub."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@app.command()
def ui(port: int = 8765, open_: bool = typer.Option(True, "--open/--no-open"),
       host: str = typer.Option("127.0.0.1", help="0.0.0.0 to let others on your network use it")) -> None:
    """The web app: sign in, then your dashboard, jobs, approvals and profile.

    Google sign-in needs GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET (see the README)."""
    import threading

    import uvicorn

    from jobpilot.server import create_app

    load_env_file(ROOT / ".env")
    port = int(os.environ.get("PORT", port))  # hosting platforms tell us which port to use
    url = (os.environ.get("JOBPILOT_URL") or os.environ.get("RENDER_EXTERNAL_URL")
           or f"http://localhost:{port}")
    demo = os.environ.get("JOBPILOT_DEMO") == "1"
    google = None
    if os.environ.get("GOOGLE_CLIENT_ID") and os.environ.get("GOOGLE_CLIENT_SECRET"):
        google = {"client_id": os.environ["GOOGLE_CLIENT_ID"],
                  "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
                  "redirect_uri": f"{url}/auth/google/callback"}
    # Whoever already uses jobpilot here (profile.yaml in this folder) keeps their data:
    # signing up with that email opens this folder as their workspace.
    owner = None
    if PROFILE_PATH.exists():
        try:
            owner = (load().email, PROFILE_PATH.parent)
        except Exception:
            owner = None
    console.print(f"jobpilot is running at [bold]{url}[/]  (Ctrl+C to stop)")
    if demo:
        console.print("Public demo mode: read-only sample data, no sign-ups.")
        owner = None
    else:
        console.print("Google sign-in: " + ("on" if google else
                      "off (set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to turn it on)"))
    if open_:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    uvicorn.run(create_app(owner=owner, google=google, secure_cookies=url.startswith("https"),
                           demo=demo),
                host=host, port=port, log_level="warning", proxy_headers=True,
                forwarded_allow_ips="*")


@app.command()
def report(min_score: int = typer.Option(None), open_: bool = typer.Option(True, "--open/--no-open")) -> None:
    """Write data/report.html: applied, needs you, and pending matches."""
    from jobpilot import report as rep

    profile, _, tracker = _setup()
    path = rep.write(tracker, DATA / "report.html",
                     profile.match.min_score if min_score is None else min_score)
    console.print(f"Report: {path}")
    if open_:
        webbrowser.open(path.as_uri())


def _home_for(email: str) -> Path:
    """The workspace folder of a web-app account."""
    from jobpilot.accounts import Accounts

    user = Accounts(ROOT / "data" / "accounts.db", ROOT / "data" / "users").by_email(email)
    if not user:
        console.print(f"[red]No jobpilot account with the email {email}.")
        raise typer.Exit(1)
    return user.home


@app.command()
def run(limit: int = typer.Option(None),
        email: str = typer.Option(None, help="run for this web-app account")) -> None:
    """Search Naukri and apply to the best new matches (used by the daily schedule)."""
    if email:
        # Run again as that account: their profile, jobs and browser login.
        home = _home_for(email)
        args = [sys.executable, "-m", "jobpilot.cli", "run"] + (["--limit", str(limit)] if limit else [])
        raise typer.Exit(subprocess.call(args, env={**os.environ, "JOBPILOT_HOME": str(home)}))
    search(sources="naukri", show=False)
    apply(source="naukri", limit=limit, dry_run=False, auto_submit=False, min_score=None, show=False)


def _schedule_id(home: Path) -> str:
    """A stable name per workspace, so each person has their own daily task."""
    return "jobpilot-" + hashlib.sha1(str(home.resolve()).encode()).hexdigest()[:8]


@app.command()
def schedule(at: str = typer.Option("10:30", help="HH:MM, every day"),
             off: bool = typer.Option(False, help="turn the daily run off"),
             email: str = typer.Option(None, help="schedule a web-app account")) -> None:
    """Search and apply on Naukri every day at a fixed time.

    Uses Task Scheduler on Windows and launchd on macOS; prints a cron line on Linux."""
    try:
        hour, minute = (int(x) for x in at.split(":"))
        assert 0 <= hour < 24 and 0 <= minute < 60
    except (ValueError, AssertionError):
        console.print("[red]Use a time like 10:30 or 21:05.")
        raise typer.Exit(1) from None
    home = _home_for(email) if email else HOME
    name = _schedule_id(home)
    run_args = ["run"] + (["--email", email] if email else [])
    log = home / "data" / "daily.log"

    if sys.platform == "win32":
        if off:
            subprocess.run(["schtasks", "/Delete", "/F", "/TN", name], capture_output=True)
            console.print("Daily run turned off.")
            return
        exe = Path(sys.executable).with_name("jobpilot.exe")
        task = f'"{exe}" ' + " ".join(run_args)
        subprocess.run(["schtasks", "/Create", "/F", "/SC", "DAILY", "/TN", name, "/TR", task,
                        "/ST", f"{hour:02d}:{minute:02d}"], check=True, capture_output=True)
        console.print(f"Daily run turned on: every day at {hour:02d}:{minute:02d}. The computer must "
                      "be on and you must be signed in to Windows. Check it in Task Scheduler "
                      f"under the name {name}.")
        return

    if sys.platform != "darwin":
        exe = Path(sys.executable).with_name("jobpilot")
        console.print("On Linux, run `crontab -e` and add this line:\n"
                      f"{minute} {hour} * * * {exe} {' '.join(run_args)} >> {log} 2>&1")
        return

    plist = Path.home() / "Library" / "LaunchAgents" / f"com.{name}.plist"
    if off:
        subprocess.run(["launchctl", "unload", str(plist)], capture_output=True)
        plist.unlink(missing_ok=True)
        console.print("Daily run turned off.")
        return
    exe = Path(sys.executable).with_name("jobpilot")
    log.parent.mkdir(parents=True, exist_ok=True)
    plist.parent.mkdir(parents=True, exist_ok=True)
    plist.write_bytes(plistlib.dumps({
        "Label": f"com.{name}",
        "ProgramArguments": [str(exe), *run_args],
        "WorkingDirectory": str(ROOT),
        "StartCalendarInterval": {"Hour": hour, "Minute": minute},
        "StandardOutPath": str(log),
        "StandardErrorPath": str(log),
    }))
    subprocess.run(["launchctl", "unload", str(plist)], capture_output=True)
    subprocess.run(["launchctl", "load", str(plist)], check=True, capture_output=True)
    console.print(f"Daily run turned on: every day at {hour:02d}:{minute:02d}. The Mac must be on "
                  f"(the lid can be closed if it's plugged in). Log: {log}")


if __name__ == "__main__":
    app()
