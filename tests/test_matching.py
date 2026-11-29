import json

from conftest import FIXTURES

from jobpilot import skills
from jobpilot.match import Job, score
from jobpilot.sources import naukri


def job(**kw) -> Job:
    base = dict(source="naukri", job_id="1", title="Python Developer", company="X", url="u",
                locations=["Gurugram"], skills_text="Python, FastAPI, Docker, SQL",
                exp_min=0, exp_max=2, apply_type="naukri")
    return Job(**{**base, **kw})


def test_skill_extraction_handles_aliases_and_symbols():
    found = skills.extract("Strong in Python, FastAPI, k8s and C++; built RAG with LangChain")
    assert {"python", "fastapi", "kubernetes", "c++", "rag", "langchain"} <= found
    # "go" is an English word: only trusted inside a skills list
    assert "go" not in skills.extract("ready to go the extra mile")
    assert "go" in skills.extract("Go, Kafka", trusted_list=True)


def test_good_match_scores_high(profile, mine):
    s = score(job(), profile, mine)
    assert s.ok and s.value >= 80
    assert s.matched_skills == ["docker", "fastapi", "python", "sql"]


def test_hard_rejections(profile, mine):
    assert "senior" in score(job(title="Senior Python Developer"), profile, mine).rejected
    assert "years" in score(job(exp_min=5, exp_max=8), profile, mine).rejected
    assert "location" in score(job(locations=["Remote - US"]), profile, mine).rejected
    assert "location" in score(job(locations=["Chennai"]), profile, mine).rejected
    off = job(title="Accountant", skills_text="Tally, GST")
    assert score(off, profile, mine).rejected


def test_partial_skills_lower_score(profile, mine):
    weak = score(job(skills_text="Java, Spring Boot, Kafka, Kubernetes, AWS"), profile, mine)
    strong = score(job(), profile, mine)
    assert weak.ok and weak.value < strong.value


def test_naukri_json_to_job():
    data = json.loads((FIXTURES / "naukri_search.json").read_text(encoding="utf-8"))
    jobs = {j.company: j for j in map(naukri.to_job, data["jobDetails"])}
    tower = next(j for c, j in jobs.items() if c.startswith("Tower"))
    assert tower.apply_type == "external"
    assert tower.apply_url.startswith("https://tower-research.com/")
    assert tower.exp_min == 0 and tower.exp_max == 3
    assert tower.url.startswith("https://www.naukri.com/job-listings-")
    direct = [j for j in jobs.values() if j.apply_type == "naukri"]
    assert direct and all(j.apply_url is None for j in direct)


def test_search_url():
    assert naukri.search_url("Python Developer", "delhi-ncr", 2, 1, 7) == (
        "https://www.naukri.com/python-developer-jobs-in-delhi-ncr-2?experience=1&jobAge=7")
    assert "wfhType=2" in naukri.search_url("ai engineer", "remote", 1, 1, 3)


def test_years_required():
    from jobpilot.match import years_required
    assert years_required("3+ years of non-internship professional software development experience") == 3
    assert years_required("1 year of experience with Python. 2-4 years of work experience") == 2
    assert years_required("Founded 10 years ago. Great team.") is None
    assert years_required("") is None


def test_description_years_reject_big_asks(profile, mine):
    j = job(exp_min=None, exp_max=None, description="5+ years of experience building backends")
    assert "years" in score(j, profile, mine).rejected


def test_top_tier_companies(profile):
    from jobpilot.match import is_top_tier
    for name in ["Google", "Amazon Development Centre India", "Meta", "Microsoft India", "OpenAI"]:
        assert is_top_tier(name, profile), name
    for name in ["Metacube Software", "Razorpay", "Applied Materials", "Amazonian Tech"]:
        assert not is_top_tier(name, profile), name
