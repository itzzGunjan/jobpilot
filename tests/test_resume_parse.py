"""Reading form details from a resume's text, and experience kept in months."""

from datetime import date

import pytest

from jobpilot.answers import answer
from jobpilot.config import Profile
from jobpilot.resume_parse import experience_months, parse

TODAY = date(2026, 11, 29)

RESUME = """GUNJAN KUMAR
Software Engineer | AI Engineer | Python, FastAPI, LLM Systems
Gurugram, India | +91 9110975505 | kumargunjan14062004@gmail.com | LinkedIn: linkedin.com/in/gunjan-kumar-020128258
GitHub: github.com/itzzGunjan | Portfolio: mine-portfolio-lemon-alpha.vercel.app | LeetCode: leetcode.com/u/x
SUMMARY
Software Engineer building evaluation harnesses with Python and Docker.
EXPERIENCE
Software Engineer, Ethara AI May 2026 - Present
Built graders in Python.
PROJECTS
jobpilot Jan 2025 - Mar 2025
EDUCATION
B.Tech, Computer Science and Design 2022 - 2026
Galgotias College of Engineering and Technology, Greater Noida CGPA: 7.29 / 10
Class XII (CBSE): 70% (2021) | Class X (CBSE): 79.2% (2019)
"""


def test_reads_the_details_a_form_needs():
    found = parse(RESUME, TODAY)
    assert found["name"] == "Gunjan Kumar"
    assert found["email"] == "kumargunjan14062004@gmail.com"
    assert found["phone"] == "+91 9110975505"
    assert found["linkedin"] == "https://www.linkedin.com/in/gunjan-kumar-020128258"
    assert found["github"] == "https://github.com/itzzGunjan"
    assert found["portfolio"] == "https://mine-portfolio-lemon-alpha.vercel.app"
    assert found["location"] == "Gurugram"
    assert found["experience_months"] == 7  # May to November, both months count
    assert found["highest_qualification"] == "B.Tech"
    assert found["degree"] == "B.Tech, Computer Science and Design"
    assert found["college"] == "Galgotias College of Engineering and Technology, Greater Noida"
    assert found["graduation_year"] == 2026 and found["cgpa"] == 7.29
    assert {"python", "fastapi", "docker"} <= set(found["skills"])


def test_dates_outside_the_experience_section_do_not_count():
    # The project "Jan 2025 - Mar 2025" is not a job.
    assert experience_months(RESUME, TODAY) == 7


@pytest.mark.parametrize(("section", "months"), [
    ("Intern, A  Jun 2024 - Aug 2024\nEngineer, B  Sept 2024 – Present", 3 + 27),
    ("Engineer, A  Jan 2023 - Dec 2024\nEngineer, B  Jun 2024 - Mar 2025", 27),  # overlap once
    ("Engineer, A  03/2021 - 08/2022", 18),
    ("Engineer, A  Mar '24 to Apr '25", 14),
    ("Engineer, A  Jan 2027 - Present", None),  # starts in the future: ignored
])
def test_experience_months_from_job_dates(section, months):
    assert experience_months(f"Name Here\nWORK EXPERIENCE\n{section}\nSKILLS\nPython", TODAY) == months


def test_experience_falls_back_to_a_stated_number_and_never_guesses():
    assert experience_months("Name\nBackend developer with 2+ years of experience.", TODAY) == 24
    assert experience_months("Name\nFresher. Education 2022 - 2026.", TODAY) is None
    assert "experience_months" not in parse("Name\nFresher. Education 2022 - 2026.", TODAY)


def test_unclear_details_are_left_for_the_person():
    found = parse("Some Person\nAbout me\nI like building things.\nContact me any time.", TODAY)
    assert found["name"] == "Some Person"
    assert not {"phone", "location", "degree", "experience_months", "portfolio"} & found.keys()


def test_name_split_over_two_lines_and_a_plain_phone():
    found = parse("ASHA\nVERMA\nPune | 98765 43210 | asha@example.com\n", TODAY)
    assert found["name"] == "Asha Verma"
    assert found["phone"] == "+91 9876543210"
    assert found["location"] == "Pune"


def test_years_and_months_stay_in_step(profile):
    data = profile.model_dump()
    data.update(experience_months=7)
    p = Profile.model_validate(data)
    assert p.experience_years == 0.58 and p.experience_text == "7 months"
    data.update(experience_months=None, experience_years=2)
    p = Profile.model_validate(data)
    assert p.experience_months == 24 and p.experience_text == "2 years"
    data.update(experience_months=15)
    assert Profile.model_validate(data).experience_text == "1 year 3 months"


def test_screening_questions_in_months(profile):
    data = profile.model_dump()
    data.update(experience_months=7)
    p = Profile.model_validate(data)
    mine = {"python"}
    assert answer("How many months of experience do you have?", p, mine) == "7"
    assert answer("Total experience in months", p, mine) == "7"
    assert answer("How many years of experience do you have?", p, mine) == "0.6"
    assert answer("Months of experience in Kubernetes", p, mine) == "0"
