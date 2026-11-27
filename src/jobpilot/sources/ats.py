"""Company career pages on Greenhouse, Lever and Ashby. Jobs come from each platform's
official public job-board API (no scraping), and applications are filled in with
forms.fill(). Many of these forms have a captcha, so by default jobpilot fills the form
and you press Submit yourself."""

from __future__ import annotations

import contextlib
import html
import re

import httpx
from rich.console import Console

from jobpilot.config import Company
from jobpilot.match import Job

console = Console()


def _text(markup: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", markup or "")).strip()


def _greenhouse(c: Company, client: httpx.Client) -> list[Job]:
    data = client.get(f"https://boards-api.greenhouse.io/v1/boards/{c.board}/jobs",
                      params={"content": "true"}).json()
    jobs = []
    for d in data.get("jobs", []):
        jobs.append(Job(
            source="greenhouse", job_id=f"{c.board}-{d['id']}", title=d["title"],
            company=c.name, url=d.get("absolute_url") or "",
            locations=[d.get("location", {}).get("name", "")],
            description=_text(html.unescape(d.get("content", ""))),
            apply_type="greenhouse",
            # The hosted form works even when the company embeds Greenhouse in its own site.
            apply_url=f"https://job-boards.greenhouse.io/embed/job_app?for={c.board}&token={d['id']}",
            posted=d.get("updated_at", "")[:10],
        ))
    return jobs


def _lever(c: Company, client: httpx.Client) -> list[Job]:
    data = client.get(f"https://api.lever.co/v0/postings/{c.board}", params={"mode": "json"}).json()
    jobs = []
    for d in data:
        cat = d.get("categories", {})
        locs = cat.get("allLocations") or [cat.get("location", "")]
        if d.get("workplaceType") == "remote":
            locs = [*locs, "Remote"]
        jobs.append(Job(
            source="lever", job_id=f"{c.board}-{d['id']}", title=d["text"], company=c.name,
            url=d.get("hostedUrl", ""), locations=[x for x in locs if x],
            description=d.get("descriptionPlain", "") + " " + _text(
                " ".join(x.get("content", "") for x in d.get("lists", []))),
            apply_type="lever", apply_url=d.get("applyUrl"),
        ))
    return jobs


def _ashby(c: Company, client: httpx.Client) -> list[Job]:
    data = client.get(f"https://api.ashbyhq.com/posting-api/job-board/{c.board}").json()
    jobs = []
    for d in data.get("jobs", []):
        if d.get("isListed") is False:
            continue
        locs = [d.get("location", "")] + [x.get("location", "") for x in d.get("secondaryLocations", [])]
        if d.get("isRemote"):
            locs.append("Remote")
        jobs.append(Job(
            source="ashby", job_id=f"{c.board}-{d['id']}", title=d["title"], company=c.name,
            url=d.get("jobUrl", ""), locations=[x for x in locs if x],
            description=d.get("descriptionPlain", ""), apply_type="ashby",
            apply_url=d.get("applyUrl") or (d.get("jobUrl", "") + "/application"),
            posted=(d.get("publishedAt") or "")[:10],
        ))
    return jobs


def _smartrecruiters(c: Company, client: httpx.Client) -> list[Job]:
    base = f"https://api.smartrecruiters.com/v1/companies/{c.board}/postings"
    data = client.get(base, params={"limit": 100, "country": "in"}).json()
    jobs = []
    for d in data.get("content", []):
        loc = d.get("location", {})
        place = ", ".join(x for x in (loc.get("city"), loc.get("country", "").upper()) if x)
        url = f"https://jobs.smartrecruiters.com/{c.board}/{d['id']}"
        jobs.append(Job(
            source="smartrecruiters", job_id=f"{c.board}-{d['id']}", title=d["name"],
            company=c.name, url=url, locations=[place, "Remote"] if loc.get("remote") else [place],
            description=d.get("function", {}).get("label", ""),
            apply_type="smartrecruiters", apply_url=url, posted=(d.get("releasedDate") or "")[:10],
        ))
    return jobs


def describe(job: Job, client: httpx.Client) -> None:
    """Fetch the full description where the list API doesn't include it."""
    if job.source == "smartrecruiters" and len(job.description) < 200:
        board, posting = job.job_id.split("-", 1)
        d = client.get(f"https://api.smartrecruiters.com/v1/companies/{board}/postings/{posting}").json()
        sections = d.get("jobAd", {}).get("sections", {})
        job.description = _text(" ".join(s.get("text", "") for s in sections.values()))


FETCH = {"greenhouse": _greenhouse, "lever": _lever, "ashby": _ashby,
         "smartrecruiters": _smartrecruiters}


def search(companies: list[Company]) -> list[Job]:
    jobs: list[Job] = []
    with httpx.Client(timeout=30, headers={"User-Agent": "jobpilot (personal job search)"}) as client:
        for c in companies:
            try:
                found = FETCH[c.ats](c, client)
            except Exception as exc:
                console.print(f"  [yellow]{c.name} ({c.ats}): {exc!r:.80}")
                continue
            if c.ats == "smartrecruiters":
                for job in found:
                    with contextlib.suppress(Exception):
                        describe(job, client)
            console.print(f"  {c.ats}: {c.name}: {len(found)} jobs")
            jobs.extend(found)
    return jobs
