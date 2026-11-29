from pathlib import Path

import pytest
import yaml

from jobpilot.config import Profile

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def profile(tmp_path) -> Profile:
    data = yaml.safe_load((ROOT / "profile.example.yaml").read_text(encoding="utf-8"))
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 test")
    data.update(
        name="Test User", first_name="Test", last_name="User", email="test@example.com",
        phone="+91 90000 00000", location="Gurugram", resume_pdf=str(resume),
        experience_years=0.5, current_ctc_lpa=6, expected_ctc_lpa=10, notice_period_days=30,
        current_company="Acme", cgpa=7.29, graduation_year=2026,
    )
    data["match"]["target_title_words"] += ["ai", "llm"]
    return Profile.model_validate(data)


MINE = {"python", "fastapi", "docker", "sql", "llm", "rag", "git", "rest api", "java",
        "llm evaluation", "ai agents", "pytest"}


@pytest.fixture
def mine() -> set[str]:
    return set(MINE)
