"""Naukri: search through the site's own search page (reading the JSON it loads), and
apply to "Apply on Naukri" jobs, answering the screening chatbot from your profile.
Jobs that send you to a company website are recorded for you to apply to by hand."""

from __future__ import annotations

import re
from urllib.parse import quote

from playwright.sync_api import Page
from rich.console import Console

from jobpilot.answers import answer, best_option
from jobpilot.browser import snapshot
from jobpilot.config import Profile
from jobpilot.match import Job

BASE = "https://www.naukri.com"
console = Console()


class QuotaReached(Exception):
    """Naukri's own daily limit on applications."""


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def search_url(keyword: str, location: str, page_no: int, experience: int, age: int) -> str:
    suffix = f"-{page_no}" if page_no > 1 else ""
    params = f"experience={experience}&jobAge={age}"
    if location.lower() == "remote":
        return f"{BASE}/{_slug(keyword)}-jobs{suffix}?{params}&wfhType=2"
    return f"{BASE}/{_slug(keyword)}-jobs-in-{_slug(location)}{suffix}?{params}"


def to_job(d: dict) -> Job:
    places = [p["label"] for p in d.get("placeholders", []) if p.get("type") == "location"]
    locations = [x.strip() for p in places for x in p.split(",") if x.strip()]

    def num(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    redirect = d.get("applyRedirectUrl") or None
    on_naukri = not d.get("companyApplyJob")
    return Job(
        source="naukri",
        job_id=str(d["jobId"]),
        title=d.get("title", "").strip(),
        company=d.get("companyName", "").strip(),
        url=BASE + d["jdURL"] if d.get("jdURL", "").startswith("/") else d.get("jdURL", ""),
        locations=locations,
        description=re.sub(r"<[^>]+>", " ", d.get("jobDescription", "")),
        skills_text=d.get("tagsAndSkills", ""),
        exp_min=num(d.get("minimumExperience")),
        exp_max=num(d.get("maximumExperience")),
        apply_type="naukri" if on_naukri else "external",
        apply_url=None if on_naukri else redirect,
        posted=d.get("footerPlaceholderLabel"),
    )


def search(page: Page, profile: Profile) -> tuple[list[Job], bool]:
    """All jobs for every keyword x location. Returns (jobs, logged_in)."""
    s = profile.search
    jobs: dict[str, Job] = {}
    logged_in = False
    for keyword in s.keywords:
        for location in s.locations:
            for page_no in range(1, s.pages_per_search + 1):
                url = search_url(keyword, location, page_no, s.experience, s.max_job_age_days)
                try:
                    with page.expect_response(lambda r: "/jobapi/v3/search" in r.url,
                                              timeout=30_000) as info:
                        page.goto(url, wait_until="domcontentloaded")
                    data = info.value.json()
                except Exception as exc:
                    console.print(f"  [yellow]skip {keyword} / {location} p{page_no}: {exc!r:.80}")
                    break
                logged_in = logged_in or bool(data.get("isLoggedIn"))
                found = data.get("jobDetails") or []
                for d in found:
                    if d.get("jobId") and d.get("jdURL"):
                        job = to_job(d)
                        jobs[job.key] = job
                console.print(f"  naukri: {keyword!r} in {location} p{page_no}: {len(found)} jobs")
                if len(found) < 20:
                    break
                page.wait_for_timeout(1500)
    return list(jobs.values()), logged_in


def is_logged_in(page: Page) -> bool:
    try:
        with page.expect_response(lambda r: "/jobapi/v3/search" in r.url, timeout=30_000) as info:
            page.goto(f"{BASE}/{quote('python-jobs')}", wait_until="domcontentloaded")
        return bool(info.value.json().get("isLoggedIn"))
    except Exception:
        return False


# -- applying ------------------------------------------------------------------------

DRAWER = "[class*='chatbot_Drawer'], [class*='chatbot_DrawerContentWrapper']"
BOT_MSG = "[class*='botMsg'], [class*='botItem']"
SUCCESS = re.compile(r"successfully applied|you have (successfully )?applied", re.I)
QUOTA = re.compile(r"daily (apply )?(quota|limit)|reached (the|your) (daily |maximum )?limit", re.I)


def _success(page: Page) -> bool:
    if page.locator("#already-applied").count():
        return True
    try:
        return bool(SUCCESS.search(page.locator("body").inner_text(timeout=2000)))
    except Exception:
        return False


def apply(page: Page, job: Job, profile: Profile, mine: set[str],
          dry_run: bool = False) -> tuple[str, str]:
    """Returns (status, detail). status: applied | external | needs_manual | failed | dry_run."""
    page.goto(job.url, wait_until="domcontentloaded")
    page.wait_for_timeout(2500)
    if page.locator("#already-applied").count():
        return "applied", "already applied earlier"
    if page.locator("#company-site-button").count():
        return "external", "apply on company site"
    button = page.locator("#apply-button")
    if not button.count():
        snapshot(page, f"naukri-nobutton-{job.job_id}")
        return "needs_manual", "no Apply button found (expired, or not logged in?)"
    if dry_run:
        return "dry_run", "would click Apply"

    pages_before = len(page.context.pages)
    button.first.click()
    asked: list[str] = []
    for _ in range(40):  # ~40-60 s at most
        page.wait_for_timeout(1500)
        if _success(page):
            detail = f"answered {len(asked)} question(s)" if asked else "one-click apply"
            return "applied", detail
        body = page.locator("body").inner_text()
        if QUOTA.search(body):
            raise QuotaReached(QUOTA.search(body).group(0))
        if len(page.context.pages) > pages_before:  # it opened the company's site
            page.context.pages[-1].close()
            return "external", "Apply opened the company website"
        drawer = page.locator(DRAWER)
        if drawer.count() and drawer.first.is_visible():
            outcome = _answer_chatbot(page, drawer.first, profile, mine, asked)
            if outcome:
                return outcome
    snapshot(page, f"naukri-timeout-{job.job_id}")
    return "failed", "no confirmation after clicking Apply"


def _answer_chatbot(page: Page, drawer, profile: Profile, mine: set[str],
                    asked: list[str]) -> tuple[str, str] | None:
    """Answer the latest chatbot question. Returns a final outcome, or None to keep going."""
    messages = drawer.locator(BOT_MSG)
    if not messages.count():
        return None
    question = messages.last.inner_text().strip()
    if not question:
        return None
    if asked.count(question) >= 2:  # our answer was not accepted
        snapshot(page, "naukri-stuck")
        return "needs_manual", f"could not answer: {question[:120]}"
    asked.append(question)
    reply = answer(question, profile, mine)

    # Multiple choice: radio buttons, checkboxes or "chips".
    options = drawer.locator(
        "[class*='ssrc__radio-btn-container'] label, [class*='mcc__label'], "
        "[class*='chatbot_Chip'], [class*='chipsContainer'] [class*='chip'], "
        "input[type=radio] + label, input[type=checkbox] + label"
    )
    visible = [options.nth(i) for i in range(options.count()) if options.nth(i).is_visible()]
    if visible:
        labels = [o.inner_text().strip() for o in visible]
        idx = best_option(reply, labels) if reply else None
        if idx is None:
            snapshot(page, "naukri-question")
            return "needs_manual", f"unanswered question: {question[:120]} {labels[:6]}"
        visible[idx].click()
    else:
        box = drawer.locator("[contenteditable='true'], textarea, input[type=text], input[type=number]")
        if not box.count():
            return None  # nothing to answer yet (bot still typing)
        if reply is None:
            snapshot(page, "naukri-question")
            return "needs_manual", f"unanswered question: {question[:120]}"
        target = box.last
        target.click()
        if target.get_attribute("contenteditable") == "true":
            page.keyboard.type(str(reply), delay=40)
        else:
            target.fill(str(reply))
    send = drawer.locator("[class*='sendMsg'], button:has-text('Save'), button:has-text('Submit')")
    if send.count() and send.last.is_visible():
        send.last.click()
    else:
        page.keyboard.press("Enter")
    return None
