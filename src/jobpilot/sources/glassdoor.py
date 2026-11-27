"""Glassdoor (India): read job cards from the search page. "Easy Apply" jobs are
applied to through the Indeed application flow that Glassdoor opens; other jobs link to
the company's site and are recorded for you."""

from __future__ import annotations

import sys
from urllib.parse import quote

from playwright.sync_api import Page
from rich.console import Console

from jobpilot.config import Profile
from jobpilot.match import Job

BASE = "https://www.glassdoor.co.in"
console = Console()


def search_url(keyword: str) -> str:
    return f"{BASE}/Job/jobs.htm?sc.keyword={quote(keyword)}"


CARD_JS = """card => {
  const q = s => card.querySelector(s);
  const t = e => e ? e.innerText.trim() : '';
  const link = q('a[href*="/job-listing/"]') || q('[data-test="job-link"]');
  return {
    id: card.getAttribute('data-jobid') || '',
    title: t(q('[id^="job-title-"]')) || t(q('[data-test="job-link"]')),
    company: t(q('[class*="EmployerProfile_compactEmployerName"]')) || t(q('[class*="employerName"]')),
    location: t(q('[data-test="emp-location"]')),
    salary: t(q('[data-test="detailSalary"]')),
    snippet: t(q('[data-test="descSnippet"]')),
    age: t(q('[data-test="job-age"]')),
    href: link ? link.href : '',
    easy: /easy apply/i.test(card.innerText),
  };
}"""


def _human_check(page: Page) -> bool:
    return "just a moment" in page.title().lower()


def search(page: Page, profile: Profile, interactive: bool = False) -> list[Job]:
    """Glassdoor shows a Cloudflare "are you human?" check after a search or two.
    jobpilot never tries to get past it: with you at the keyboard it asks you to tick it
    in the Chrome window, otherwise Glassdoor is skipped for this run."""
    jobs: dict[str, Job] = {}
    for i, keyword in enumerate(profile.search.keywords):
        if i:
            page.wait_for_timeout(20_000)  # slow down: fast searching triggers the check
        page.goto(search_url(keyword), wait_until="domcontentloaded")
        for _ in range(6):  # a plain JS check clears by itself within a few seconds
            page.wait_for_timeout(4000)
            if not _human_check(page):
                break
        if _human_check(page):
            if not (interactive and sys.stdin.isatty()):
                console.print("  [yellow]glassdoor: asking for a human check; skipping Glassdoor "
                              "for this run (`jobpilot search --show` lets you tick it)")
                break
            input("  Glassdoor wants you to confirm you're human. Tick the box in the Chrome "
                  "window, then press Enter... ")
        try:
            page.wait_for_selector('[data-test="jobListing"]', timeout=25_000)
        except Exception as exc:
            console.print(f"  [yellow]glassdoor {keyword!r}: {exc!r:.80}")
            continue
        cards = page.locator('[data-test="jobListing"]')
        for n in range(cards.count()):
            d = cards.nth(n).evaluate(CARD_JS)
            if not d["id"] or not d["title"]:
                continue
            url = d["href"] if "/job-listing/" in d["href"] else f"{BASE}/job-listing/?jl={d['id']}"
            job = Job(
                source="glassdoor", job_id=d["id"], title=d["title"], company=d["company"],
                url=url, locations=[d["location"]] if d["location"] else [],
                description=d["snippet"],
                apply_type="glassdoor_easy" if d["easy"] else "external",
                apply_url=url, posted=d["age"],
            )
            jobs[job.key] = job
        console.print(f"  glassdoor: {keyword!r}: {cards.count()} jobs")
    return list(jobs.values())


def description(page: Page) -> str:
    """Full job description from an open job page (used to re-score before applying)."""
    for sel in ['[class*="JobDetails_jobDescription"]', '[data-test="jobDescriptionContent"]',
                '[class*="jobDescription"]']:
        el = page.locator(sel)
        if el.count():
            return el.first.inner_text()
    return ""
