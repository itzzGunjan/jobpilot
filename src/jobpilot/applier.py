"""Apply through an application form: company career pages (Greenhouse, Lever, Ashby)
and Glassdoor Easy Apply (which runs on Indeed). Walks multi-step forms: fill, Next,
fill, ..., Submit."""

from __future__ import annotations

import re

from playwright.sync_api import BrowserContext, Page

from jobpilot import forms
from jobpilot.browser import snapshot
from jobpilot.config import Profile
from jobpilot.match import Job

CAPTCHA = "iframe[src*='recaptcha/api2/bframe'], iframe[src*='hcaptcha.com'], iframe[title*='challenge' i]"
LOGIN_URL = re.compile(r"/(auth|login|signin|account/login)", re.I)


def _captcha(page: Page) -> bool:
    frames = page.locator(CAPTCHA)
    return any(frames.nth(i).is_visible() for i in range(frames.count()))


def open_form(ctx: BrowserContext, job: Job) -> Page | str:
    """The page holding the application form, or a reason string if it can't be reached."""
    page = ctx.new_page()
    if job.apply_type != "glassdoor_easy":
        page.goto(job.apply_url or job.url, wait_until="domcontentloaded")
        page.wait_for_timeout(2500)
        return page
    page.goto(job.url, wait_until="domcontentloaded")
    page.wait_for_timeout(3000)
    easy = page.locator("[data-test='easyApply'], button:has-text('Easy Apply')")
    if not easy.count():
        page.close()
        return "no Easy Apply button (job closed?)"
    try:
        with ctx.expect_page(timeout=15_000) as new:
            easy.first.click()
        form = new.value
        page.close()
    except Exception:
        form = page  # some versions open the flow in the same tab
    form.wait_for_load_state("domcontentloaded")
    form.wait_for_timeout(3000)
    if LOGIN_URL.search(form.url):
        form.close()
        return "log in to Indeed first: jobpilot login indeed"
    return form


def apply(ctx: BrowserContext, job: Job, profile: Profile, mine: set[str], *,
          auto_submit: bool, dry_run: bool) -> tuple[str, str, Page | None]:
    """Returns (status, detail, page). status 'review' means the form is filled and
    waiting for you to press Submit in the open window."""
    form = open_form(ctx, job)
    if isinstance(form, str):
        return "needs_manual", form, None
    filled = 0
    for _ in range(10):  # multi-step forms
        result = forms.fill(form, profile, mine)
        filled += len(result.filled)
        if result.unknown_required:
            snapshot(form, f"{job.source}-needs-{job.job_id}")
            return ("needs_manual",
                    "can't answer: " + " | ".join(x[:70] for x in result.unknown_required[:4]),
                    form)
        submit = forms.button(form, forms.SUBMIT)
        if submit:
            if dry_run:
                return "dry_run", f"filled {filled} fields, would submit", form
            if not auto_submit:
                return "review", f"filled {filled} fields", form
            submit.click()
            form.wait_for_timeout(5000)
            if forms.submitted(form):
                return "applied", f"filled {filled} fields", form
            if _captcha(form):
                return "needs_manual", "captcha shown: finish in the browser", form
            snapshot(form, f"{job.source}-nosubmit-{job.job_id}")
            return "failed", "clicked Submit but saw no confirmation", form
        nxt = forms.button(form, forms.NEXT)
        if not nxt:
            if forms.submitted(form):
                return "applied", f"filled {filled} fields", form
            snapshot(form, f"{job.source}-stuck-{job.job_id}")
            return "needs_manual", "no Next or Submit button found", form
        nxt.click()
        form.wait_for_timeout(2500)
    return "needs_manual", "form has too many steps", form
