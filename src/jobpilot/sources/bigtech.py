"""Big-tech career sites: Amazon (official JSON API), Google and Microsoft (their own
career pages, read in your browser). These companies use their own application portals
with an account and long forms, so jobpilot never applies here on its own: it asks you,
then opens the job for you to apply (see `jobpilot review`)."""

from __future__ import annotations

import re
from urllib.parse import quote

import httpx
from playwright.sync_api import Page
from rich.console import Console

from jobpilot.config import Profile
from jobpilot.match import Job, years_required

console = Console()


def amazon(profile: Profile) -> list[Job]:
    jobs: dict[str, Job] = {}
    with httpx.Client(timeout=30) as client:
        for keyword in profile.search.keywords:
            try:
                data = client.get("https://www.amazon.jobs/en/search.json", params={
                    "base_query": keyword, "normalized_country_code[]": "IND",
                    "result_limit": 50, "sort": "recent"}).json()
            except Exception as exc:
                console.print(f"  [yellow]amazon {keyword!r}: {exc!r:.80}")
                continue
            for d in data.get("jobs", []):
                text = re.sub(r"<[^>]+>", " ", f"{d.get('basic_qualifications', '')} "
                                                f"{d.get('preferred_qualifications', '')} "
                                                f"{d.get('description', '')}")
                job = Job(source="amazon", job_id=str(d["id_icims"]), title=d["title"],
                          company="Amazon", url="https://www.amazon.jobs" + d["job_path"],
                          locations=[d.get("location", "")], description=text,
                          exp_min=years_required(d.get("basic_qualifications", "")),
                          apply_type="company_site", apply_url="https://www.amazon.jobs" + d["job_path"],
                          posted=d.get("posted_date"))
                jobs[job.key] = job
            console.print(f"  amazon: {keyword!r}: {len(data.get('jobs', []))} jobs")
    return list(jobs.values())


def microsoft(page: Page, profile: Profile) -> list[Job]:
    jobs: dict[str, Job] = {}
    for keyword in profile.search.keywords:
        url = ("https://apply.careers.microsoft.com/careers?domain=microsoft.com"
               f"&query={quote(keyword)}&location=India")
        try:
            with page.expect_response(lambda r: "/api/pcsx/search" in r.url, timeout=40_000) as info:
                page.goto(url, wait_until="domcontentloaded")
            data = info.value.json().get("data", {})
        except Exception as exc:
            console.print(f"  [yellow]microsoft {keyword!r}: {exc!r:.80}")
            continue
        for d in data.get("positions", []):
            link = "https://apply.careers.microsoft.com" + d.get("positionUrl", "")
            job = Job(source="microsoft", job_id=str(d["id"]), title=d["name"], company="Microsoft",
                      url=link, locations=d.get("locations", []),
                      description=d.get("department", ""), apply_type="company_site",
                      apply_url=link)
            jobs[job.key] = job
        console.print(f"  microsoft: {keyword!r}: {len(data.get('positions', []))} jobs")
    return list(jobs.values())


GOOGLE_JS = """() => Array.from(document.querySelectorAll("li:has(a[href*='jobs/results/'])")).map(li => ({
  text: li.innerText, href: li.querySelector("a[href*='jobs/results/']").href }))"""


def google(page: Page, profile: Profile) -> list[Job]:
    jobs: dict[str, Job] = {}
    for keyword in profile.search.keywords:
        # target_level=EARLY: early-career roles (0-3 years at Google).
        url = ("https://www.google.com/about/careers/applications/jobs/results"
               f"?q={quote(keyword)}&location=India&target_level=EARLY")
        try:
            page.goto(url, wait_until="domcontentloaded")
            page.wait_for_timeout(3500)
            cards = page.evaluate(GOOGLE_JS)
        except Exception as exc:
            console.print(f"  [yellow]google {keyword!r}: {exc!r:.80}")
            continue
        for c in cards:
            m = re.search(r"jobs/results/(\d+)", c["href"])
            lines = [x.strip() for x in c["text"].split("\n") if x.strip()]
            if not m or not lines:
                continue
            places = [x for x in lines if re.search(r", India\b|India$", x)]
            job = Job(source="google", job_id=m.group(1), title=lines[0], company="Google",
                      url=c["href"].split("?")[0], locations=places or ["India"],
                      description=c["text"], exp_min=years_required(c["text"]),
                      apply_type="company_site", apply_url=c["href"].split("?")[0])
            jobs[job.key] = job
        console.print(f"  google: {keyword!r}: {len(cards)} jobs")
    return list(jobs.values())
