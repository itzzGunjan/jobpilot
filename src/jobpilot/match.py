"""Score how well a job fits your resume and preferences. Plain rules, no AI model:
skills overlap, job title, experience range and location."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from pypdf import PdfReader

from jobpilot import skills as skill_vocab
from jobpilot.config import Profile


@dataclass
class Job:
    source: str  # naukri | glassdoor | greenhouse | lever | ashby
    job_id: str
    title: str
    company: str
    url: str
    locations: list[str] = field(default_factory=list)
    description: str = ""
    skills_text: str = ""  # a skills list from the site, if it has one
    exp_min: float | None = None
    exp_max: float | None = None
    # naukri: apply on Naukri | external: company website | greenhouse/lever/ashby: ATS form
    # glassdoor_easy: Easy Apply on Glassdoor
    apply_type: str = "external"
    apply_url: str | None = None
    posted: str | None = None

    @property
    def key(self) -> str:
        return f"{self.source}:{self.job_id}"

    def skills(self) -> set[str]:
        found = skill_vocab.extract(self.skills_text, trusted_list=True)
        return found | skill_vocab.extract(f"{self.title}\n{self.description}")


@dataclass
class Score:
    value: int  # 0-100
    reasons: list[str]
    rejected: str | None = None  # a hard "no", whatever the score
    matched_skills: list[str] = field(default_factory=list)
    missing_skills: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.rejected is None


YEARS = re.compile(r"(\d{1,2})\s*\+?\s*(?:(?:-|to)\s*\d{1,2}\s*\+?\s*)?years?\b[^.\n]{0,80}?"
                   r"experience", re.I)


def years_required(text: str) -> float | None:
    """Minimum years a description asks for, e.g. "3+ years of experience" -> 3. With
    several requirements ("3+ years of X", "1 year of Y"), the largest one counts."""
    found = [int(n) for n in YEARS.findall(text or "") if int(n) <= 20]
    return float(max(found)) if found else None


def resume_text(path) -> str:
    """Text of your resume PDF ("" if it can't be read, so nothing else breaks)."""
    try:
        return "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)
    except Exception:
        return ""


def my_skills(profile: Profile) -> set[str]:
    text = resume_text(profile.resume_pdf)
    return skill_vocab.extract(text) | {s.lower() for s in profile.match.extra_skills}


def _words(text: str) -> str:
    return " " + re.sub(r"[^a-z0-9+#.]+", " ", text.lower()) + " "


def _has(text: str, word: str) -> bool:
    return f" {word.strip().lower()} " in text


def is_top_tier(company: str, profile: Profile) -> bool:
    """FAANG / big tech from your ask_first list: never applied to without asking you."""
    name = _words(company)
    return any(_has(name, c) for c in profile.ask_first)


def score(job: Job, profile: Profile, mine: set[str]) -> Score:
    title = _words(job.title)
    reasons: list[str] = []

    for bad in profile.match.avoid_title_words:
        if _has(title, bad):
            return Score(0, [], rejected=f'title contains "{bad.strip()}"')

    # Experience: a job asking for clearly more than you have is a waste of an application.
    exp = profile.experience_years
    if job.exp_min is None:
        job.exp_min = years_required(job.description)
    if job.exp_min is not None and job.exp_min > exp + 1.5:
        return Score(0, [], rejected=f"needs {job.exp_min:g}+ years")

    # Skills (50 points): how much of what the job asks for you have.
    wanted = job.skills()
    have = sorted(wanted & mine)
    missing = sorted(wanted - mine)
    if wanted:
        # Full marks need several matching skills: one shared keyword proves little.
        coverage = len(have) / max(4, min(len(wanted), 8))
        skill_points = 50 * min(1.0, coverage)
        reasons.append(f"skills {len(have)}/{len(wanted)}")
    else:
        skill_points = 20  # no skill info: neutral
        reasons.append("no skills listed")

    # Title (25 points): does it look like one of the roles you want?
    hits = [w for w in profile.match.target_title_words if _has(title, w)]
    title_points = 25 if len(hits) >= 2 else 15 if hits else 0
    if hits:
        reasons.append("title: " + ", ".join(h.strip() for h in hits[:3]))
    elif not have:
        return Score(0, [], rejected="title and skills don't match your profile")

    # Experience (15 points).
    if job.exp_min is None:
        exp_points = 8
    elif job.exp_min <= exp + 0.5 and (job.exp_max is None or job.exp_max >= exp):
        exp_points = 15
        reasons.append(f"experience fits ({job.exp_min:g}-{job.exp_max:g} yrs)"
                       if job.exp_max is not None else "experience fits")
    else:
        exp_points = 5

    # Location (10 points).
    places = _words(" ".join(job.locations))
    wanted_places = profile.match.locations
    # "Remote" alone is fine, but "Remote - US" is not: check real places first.
    in_wanted = any(_has(places, p) for p in wanted_places if p.strip().lower() != "remote")
    if job.locations and not in_wanted and any(_has(places, p) for p in profile.match.avoid_locations):
        return Score(0, [], rejected="location: " + ", ".join(job.locations)[:60])
    if not job.locations or not wanted_places:
        loc_points = 5
    elif in_wanted or _has(places, "remote"):
        loc_points = 10
    else:
        return Score(0, [], rejected="location: " + ", ".join(job.locations)[:60])

    total = round(skill_points + title_points + exp_points + loc_points)
    return Score(total, reasons, matched_skills=have, missing_skills=missing)
