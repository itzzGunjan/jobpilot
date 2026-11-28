"""Your details and preferences, read from profile.yaml."""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[2]
# Whose files to use. The CLI uses the project folder; the web app runs each signed-in
# person's tasks with JOBPILOT_HOME set to their own workspace (data/users/<id>).
HOME = Path(os.environ.get("JOBPILOT_HOME", ROOT))
DATA = HOME / "data"
PROFILE_PATH = HOME / "profile.yaml"


class Search(BaseModel):
    keywords: list[str]
    locations: list[str] = ["gurugram", "delhi-ncr", "noida", "bengaluru"]
    experience: int = 1  # Naukri's "years of experience" filter
    max_job_age_days: int = 7
    pages_per_search: int = 2


class Match(BaseModel):
    min_score: int = 60
    target_title_words: list[str]
    avoid_title_words: list[str] = []
    locations: list[str] = []
    # Jobs only in these places are skipped (e.g. "Remote - US" when you're in India).
    avoid_locations: list[str] = []
    extra_skills: list[str] = []  # count these as your skills even if the resume doesn't say


class Apply(BaseModel):
    max_per_run: int = 20
    delay_seconds: tuple[int, int] = (15, 40)


class Answer(BaseModel):
    pattern: str  # a regular expression matched against the question
    answer: str


class Company(BaseModel):
    name: str
    ats: str  # greenhouse | lever | ashby | smartrecruiters
    board: str


# Top-tier companies: jobpilot always asks you before applying to these.
ASK_FIRST = ["google", "alphabet", "youtube", "deepmind", "meta", "facebook", "instagram",
             "whatsapp", "amazon", "aws", "apple", "netflix", "microsoft", "linkedin", "github",
             "nvidia", "adobe", "salesforce", "oracle", "uber", "atlassian", "stripe",
             "databricks", "openai", "anthropic", "snowflake", "intuit", "goldman sachs",
             "flipkart", "walmart", "servicenow", "airbnb", "spotify", "twitter"]


class Profile(BaseModel):
    name: str
    first_name: str
    last_name: str
    email: str
    phone: str
    location: str
    linkedin: str = ""
    github: str = ""
    portfolio: str = ""
    resume_pdf: Path
    current_company: str = ""
    current_title: str = ""
    experience_years: float
    highest_qualification: str = ""
    degree: str = ""
    college: str = ""
    graduation_year: int | None = None
    cgpa: float | None = None
    current_ctc_lpa: float | None = None
    expected_ctc_lpa: float | None = None
    notice_period_days: int | None = None
    willing_to_relocate: bool = True
    date_of_birth: str | None = None
    gender: str | None = None

    search: Search
    match: Match
    apply: Apply = Field(default_factory=Apply)
    answers: list[Answer] = []
    companies: list[Company] = []
    ask_first: list[str] = Field(default_factory=lambda: list(ASK_FIRST))

    def missing_for_apply(self) -> list[str]:
        """Details every application form asks for; applying waits until they're filled."""
        required = ("current_ctc_lpa", "expected_ctc_lpa", "notice_period_days")
        missing = [f for f in required if getattr(self, f) is None]
        if not self.resume_pdf.exists():
            missing.append(f"resume_pdf (file not found: {self.resume_pdf})")
        return missing


def load(path: Path = PROFILE_PATH) -> Profile:
    if not path.exists():
        raise SystemExit(f"{path.name} not found. Run `jobpilot init` first.")
    return Profile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
