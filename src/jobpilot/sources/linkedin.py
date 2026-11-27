"""LinkedIn: read the public job search results in your browser. jobpilot does not
auto-apply on LinkedIn: LinkedIn restricts accounts that use automation, and your
LinkedIn profile is worth more than a few applications. Matches are queued for
`jobpilot review`, which opens each one for you to apply."""

from __future__ import annotations

from urllib.parse import quote

from playwright.sync_api import Page
from rich.console import Console

from jobpilot.config import Profile
from jobpilot.match import Job

console = Console()

CARDS_JS = """() => Array.from(document.querySelectorAll('div.base-card[data-entity-urn]')).map(c => {
  const t = s => (c.querySelector(s)?.innerText || '').trim();
  return { urn: c.getAttribute('data-entity-urn'), title: t('.base-search-card__title'),
           company: t('.base-search-card__subtitle'), location: t('.job-search-card__location'),
           posted: t('time'), href: c.querySelector('a.base-card__full-link')?.href || '' };
})"""


def search_url(keyword: str, days: int) -> str:
    # f_E=2: entry level; f_TPR: posted in the last N seconds.
    return (f"https://www.linkedin.com/jobs/search?keywords={quote(keyword)}&location=India"
            f"&f_TPR=r{days * 86400}&f_E=2")


def search(page: Page, profile: Profile) -> list[Job]:
    jobs: dict[str, Job] = {}
    for keyword in profile.search.keywords:
        try:
            page.goto(search_url(keyword, profile.search.max_job_age_days),
                      wait_until="domcontentloaded")
            page.wait_for_timeout(3500)
            cards = page.evaluate(CARDS_JS)
        except Exception as exc:
            console.print(f"  [yellow]linkedin {keyword!r}: {exc!r:.80}")
            continue
        for c in cards:
            job_id = (c["urn"] or "").rsplit(":", 1)[-1]
            if not job_id or not c["title"]:
                continue
            url = f"https://www.linkedin.com/jobs/view/{job_id}/"
            job = Job(source="linkedin", job_id=job_id, title=c["title"], company=c["company"],
                      url=url, locations=[c["location"]] if c["location"] else [],
                      apply_type="linkedin", apply_url=url, posted=c["posted"])
            jobs[job.key] = job
        console.print(f"  linkedin: {keyword!r}: {len(cards)} jobs")
        page.wait_for_timeout(2500)
    return list(jobs.values())
