"""The web app: accounts, Google sign-in, onboarding, and that every person only ever
sees their own data. A fake runner is used, so no browser is started."""

import re
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

from jobpilot.accounts import check_password, hash_password
from jobpilot.db import Tracker
from jobpilot.match import Job, Score
from jobpilot.server import Runner, create_app, set_yaml_scalar

PDF = b"%PDF-1.4\n% tiny test resume\n"
ONBOARD = {
    "name": "Asha Verma", "phone": "+91 98000 00000", "location": "Pune",
    "experience_years": 1, "current_ctc_lpa": 5, "expected_ctc_lpa": 8, "notice_period_days": 30,
    "keywords": ["python developer"], "locations": ["pune", "remote"],
}


class FakeRunner(Runner):
    def __init__(self, user):
        super().__init__()
        self.user = user
        self.started: list[list[str]] = []

    def start(self, label, args):
        if self.task == "busy":
            raise RuntimeError("busy: busy")
        self.started.append(args)
        self.task = label


def google_transport(sub="g-123", email="asha@gmail.com", verified=True):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "oauth2.googleapis.com":
            assert b"code=good-code" in request.content
            return httpx.Response(200, json={"access_token": "tok"})
        assert request.headers["Authorization"] == "Bearer tok"
        return httpx.Response(200, json={"sub": sub, "email": email, "email_verified": verified,
                                         "name": "Asha Verma", "picture": "https://x/p.png"})
    return httpx.MockTransport(handler)


@pytest.fixture
def app_factory(tmp_path):
    runners = {}

    def make(**kw):
        def factory(user):
            runners[user.id] = FakeRunner(user)
            return runners[user.id]
        app = create_app(data_dir=tmp_path / "data", runner_factory=factory, **kw)
        return app, runners
    return make


def client_for(app) -> TestClient:
    return TestClient(app, follow_redirects=False)


def signup(client, email="asha@example.com", password="correct horse", name="Asha Verma"):
    r = client.post("/auth/signup", json={"email": email, "password": password, "name": name})
    assert r.status_code == 200, r.text
    return client.get("/api/me").json()


def onboard(client):
    assert client.post("/api/resume", files={"file": ("cv.pdf", PDF, "application/pdf")}).status_code == 200
    assert client.post("/api/onboarding", json=ONBOARD).status_code == 200


# -- signing in ---------------------------------------------------------------

def test_pages_and_api_need_sign_in(app_factory):
    c = client_for(app_factory()[0])
    assert c.get("/").headers["location"] == "/login"
    assert c.get("/login").status_code == 200
    assert c.get("/api/summary").status_code == 401
    assert c.get("/api/me").status_code == 401


def test_signup_login_logout(app_factory):
    app, _ = app_factory()
    c = client_for(app)
    me = signup(c)
    assert me["email"] == "asha@example.com" and me["onboarded"] is False
    assert c.get("/").status_code == 200
    assert c.get("/login").headers["location"] == "/"
    c.post("/auth/logout")
    assert c.get("/api/me").status_code == 401

    bad = c.post("/auth/login", json={"email": "asha@example.com", "password": "wrong password"})
    assert bad.status_code == 400 and "incorrect" in bad.json()["detail"]
    ok = c.post("/auth/login", json={"email": "ASHA@example.com", "password": "correct horse"})
    assert ok.status_code == 200 and c.get("/api/me").json()["id"] == me["id"]


def test_signup_rules(app_factory):
    c = client_for(app_factory()[0])
    assert "8 characters" in c.post("/auth/signup", json={"email": "a@b.co", "password": "short"}).json()["detail"]
    assert "valid email" in c.post("/auth/signup", json={"email": "nope", "password": "long enough"}).json()["detail"]
    signup(c, email="dup@example.com")
    again = client_for(c.app).post("/auth/signup", json={"email": "dup@example.com", "password": "another one"})
    assert again.status_code == 400 and "already exists" in again.json()["detail"]


def test_passwords_are_hashed():
    stored = hash_password("correct horse")
    assert stored.startswith("scrypt$") and "correct horse" not in stored
    assert check_password("correct horse", stored) and not check_password("wrong", stored)
    assert hash_password("same") != hash_password("same")  # salted


# -- Google ---------------------------------------------------------------------

GOOGLE = {"client_id": "cid", "client_secret": "secret", "redirect_uri": "http://localhost/auth/google/callback"}


def test_google_sign_in_creates_then_reuses_account(app_factory):
    app, _ = app_factory(google=GOOGLE, http=httpx.Client(transport=google_transport()))
    c = client_for(app)
    assert c.get("/auth/config").json() == {"google": True, "demo": False}
    start = c.get("/auth/google")
    query = parse_qs(urlparse(start.headers["location"]).query)
    assert query["client_id"] == ["cid"] and query["scope"] == ["openid email profile"]
    state = query["state"][0]

    done = c.get(f"/auth/google/callback?code=good-code&state={state}")
    assert done.headers["location"] == "/"
    me = c.get("/api/me").json()
    assert me["email"] == "asha@gmail.com" and me["picture"] == "https://x/p.png"

    c2 = client_for(app)
    state2 = parse_qs(urlparse(c2.get("/auth/google").headers["location"]).query)["state"][0]
    c2.get(f"/auth/google/callback?code=good-code&state={state2}")
    assert c2.get("/api/me").json()["id"] == me["id"]  # same Google account, same workspace


def test_google_rejects_bad_state_and_unverified_email(app_factory):
    app, _ = app_factory(google=GOOGLE, http=httpx.Client(transport=google_transport(verified=False)))
    c = client_for(app)
    c.get("/auth/google")
    assert "google_cancelled" in c.get("/auth/google/callback?code=good-code&state=forged").headers["location"]
    state = parse_qs(urlparse(c.get("/auth/google").headers["location"]).query)["state"][0]
    assert "google_unverified" in c.get(f"/auth/google/callback?code=good-code&state={state}").headers["location"]
    assert c.get("/api/me").status_code == 401


def test_google_links_to_existing_email_account(app_factory):
    app, _ = app_factory(google=GOOGLE, http=httpx.Client(transport=google_transport(email="asha@example.com")))
    c = client_for(app)
    first = signup(c)
    c.post("/auth/logout")
    state = parse_qs(urlparse(c.get("/auth/google").headers["location"]).query)["state"][0]
    c.get(f"/auth/google/callback?code=good-code&state={state}")
    assert c.get("/api/me").json()["id"] == first["id"]


def test_google_off_without_credentials(app_factory):
    c = client_for(app_factory()[0])
    assert c.get("/auth/config").json() == {"google": False, "demo": False}
    assert "google_not_configured" in c.get("/auth/google").headers["location"]


# -- onboarding and privacy ----------------------------------------------------------

def test_onboarding_creates_a_private_workspace(app_factory, tmp_path):
    app, _ = app_factory()
    c = client_for(app)
    me = signup(c)
    assert c.get("/api/summary").status_code == 409  # must finish setup first
    assert c.post("/api/resume", files={"file": ("cv.txt", b"hello", "text/plain")}).status_code == 400
    onboard(c)
    home = tmp_path / "data" / "users" / me["id"]
    profile = yaml.safe_load((home / "profile.yaml").read_text(encoding="utf-8"))
    assert profile["email"] == "asha@example.com" and profile["first_name"] == "Asha"
    assert profile["resume_pdf"] == str(home / "resume.pdf") and (home / "resume.pdf").read_bytes() == PDF
    assert profile["search"]["keywords"] == ["python developer"] and "pune" in profile["match"]["locations"]
    s = c.get("/api/summary").json()
    assert s["name"] == "Asha Verma" and s["missing"] == [] and s["total"] == 0
    assert c.get("/api/me").json()["onboarded"] is True


def test_each_person_sees_only_their_own_jobs(app_factory, tmp_path):
    app, _ = app_factory()
    a, b = client_for(app), client_for(app)
    me_a = signup(a, email="a@example.com")
    signup(b, email="b@example.com")
    onboard(a)
    onboard(b)
    t = Tracker(tmp_path / "data" / "users" / me_a["id"] / "data" / "jobpilot.db")
    t.save_job(Job("naukri", "1", "Python Developer", "Acme", "https://x/1", ["Pune"],
                   apply_type="naukri"), Score(90, ["skills 4/5"]))

    assert [j["key"] for j in a.get("/api/jobs").json()["jobs"]] == ["naukri:1"]
    assert b.get("/api/jobs").json()["jobs"] == []
    assert b.post("/api/jobs/naukri:1/status", json={"status": "applied"}).status_code == 404
    assert a.post("/api/jobs/naukri:1/status", json={"status": "applied"}).status_code == 200
    assert a.get("/api/summary").json()["counts"]["applied"] == 1
    assert b.get("/api/summary").json()["counts"]["applied"] == 0


def test_runs_use_the_persons_own_workspace(app_factory):
    app, runners = app_factory()
    c = client_for(app)
    me = signup(c)
    onboard(c)
    c.post("/api/run", json={"action": "search", "sources": ["naukri", "companies"]})
    c.post("/api/run", json={"action": "dry_run", "limit": 5})
    c.post("/api/run", json={"action": "apply_job", "key": "google:2"})
    runner = runners[me["id"]]
    assert runner.user.id == me["id"]
    assert runner.started == [
        ["search", "--sources", "naukri,companies"],
        ["apply", "--limit", "5", "--no-show", "--dry-run"],
        ["apply-job", "google:2", "--approved"],
    ]
    assert c.post("/api/run", json={"action": "apply_job"}).status_code == 400
    runner.task = "busy"
    assert c.post("/api/run", json={"action": "search"}).status_code == 409


def test_the_existing_user_keeps_their_data(app_factory, tmp_path):
    owner_home = tmp_path / "owner"
    (owner_home / "data").mkdir(parents=True)
    app, _ = app_factory(owner=("gunjan@example.com", owner_home))
    c = client_for(app)
    signup(c, email="Gunjan@Example.com")
    from jobpilot.accounts import Accounts
    acc = Accounts(tmp_path / "data" / "accounts.db", tmp_path / "data" / "users")
    assert acc.by_email("gunjan@example.com").home == owner_home


def test_profile_update(app_factory, tmp_path):
    app, _ = app_factory()
    c = client_for(app)
    me = signup(c)
    onboard(c)
    r = c.post("/api/profile", json={"current_ctc_lpa": 6.5, "notice_period_days": 15, "min_score": 70,
                                     "experience_years": None})
    assert r.status_code == 200 and r.json()["notice_period_days"] == 15
    text = (tmp_path / "data" / "users" / me["id"] / "profile.yaml").read_text(encoding="utf-8")
    assert text.startswith("# jobpilot profile for Asha Verma")  # header comment kept
    data = yaml.safe_load(text)
    assert data["current_ctc_lpa"] == 6.5 and data["match"]["min_score"] == 70
    assert data["experience_years"] == 1  # blank = leave as is
    bad = c.post("/api/profile", json={"min_score": 500})
    assert bad.status_code == 422
    assert yaml.safe_load((tmp_path / "data" / "users" / me["id"] / "profile.yaml").read_text(encoding="utf-8"))


def test_resume_upload_fills_the_form_and_everything_stays_editable(app_factory, tmp_path):
    app, _ = app_factory()
    c = client_for(app)
    me = signup(c)
    demo_resume = (Path(__file__).resolve().parents[1] / "src/jobpilot/demo_data/resume.pdf").read_bytes()
    r = c.post("/api/resume", files={"file": ("cv.pdf", demo_resume, "application/pdf")})
    found = r.json()["found"]
    assert found["name"] == "Demo Candidate" and found["highest_qualification"] == "B.Tech"
    assert "email" not in found  # the sign-in email is the one used
    assert "python" in found["skills"]
    # Nothing is saved from the resume until the person sends the form.
    assert c.get("/api/me").json()["onboarded"] is False

    body = {**ONBOARD, "experience_months": 7, "degree": found["degree"], "cgpa": 8.1}
    del body["experience_years"]
    assert c.post("/api/onboarding", json=body).status_code == 200
    p = c.get("/api/profile").json()
    assert p["experience_months"] == 7 and p["experience_years"] == 0.58
    assert p["experience_text"] == "7 months" and p["cgpa"] == 8.1

    edit = {"name": "Asha K Verma", "github": "https://github.com/asha", "college": "",
            "graduation_year": 2025, "experience_months": 15, "location": ""}
    p = c.post("/api/profile", json=edit).json()
    assert p["name"] == "Asha K Verma" and p["github"] == "https://github.com/asha"
    assert p["location"] == "Pune"  # required: blank means leave as is
    assert p["experience_text"] == "1 year 3 months" and p["experience_years"] == 1.25
    data = yaml.safe_load((tmp_path / "data" / "users" / me["id"] / "profile.yaml").read_text(encoding="utf-8"))
    assert data["first_name"] == "Asha" and data["last_name"] == "K Verma"
    assert data["graduation_year"] == 2025 and data["college"] == ""


# -- helpers ----------------------------------------------------------------------

def test_set_yaml_scalar():
    text = "a: 1  # note\nmatch:\n  min_score: 60\n  other: 2\napply:\n  max_per_run: 20\n"
    out = set_yaml_scalar(text, "a", 2)
    out = set_yaml_scalar(out, "min_score", 75, "match")
    out = set_yaml_scalar(out, "max_per_run", 10, "apply")
    assert out == "a: 2  # note\nmatch:\n  min_score: 75\n  other: 2\napply:\n  max_per_run: 10\n"
    assert re.search(r"^a: 2 +# note$", out, re.M)


def test_runner_runs_a_real_process():
    r = Runner(command=[sys.executable, "-c"], env={"JOBPILOT_HOME": "/tmp/somebody"})
    r.start("echo", ["import os; print('hello'); print(os.environ['JOBPILOT_HOME'])"])
    r.proc.wait()
    for _ in range(50):
        if r.exit_code is not None:
            break
        time.sleep(0.05)
    assert r.state()["lines"] == ["hello", "/tmp/somebody"] and r.exit_code == 0


def test_static_assets_and_login_page(app_factory):
    c = client_for(app_factory()[0])
    assert "Continue with Google" in c.get("/login").text
    assert c.get("/assets/style.css").status_code == 200
    assert c.get("/assets/login.js").status_code == 200


def test_login_button_runs_login_in_the_persons_workspace(app_factory):
    app, runners = app_factory()
    c = client_for(app)
    me = signup(c)
    onboard(c)
    assert c.post("/api/run", json={"action": "login", "site": "naukri"}).status_code == 200
    assert runners[me["id"]].started == [["login", "naukri"]]
    assert c.post("/api/run", json={"action": "login", "site": "facebook"}).status_code == 422


def test_runner_output_is_utf8():
    r = Runner(command=[sys.executable, "-c"])
    r.start("symbols", ["print('★ score ≥ 60 → ₹10 LPA')"])
    r.proc.wait()
    for _ in range(50):
        if r.exit_code is not None:
            break
        time.sleep(0.05)
    assert r.state()["lines"] == ["★ score ≥ 60 → ₹10 LPA"]


def test_daily_autopilot_buttons_schedule_this_account(app_factory):
    app, runners = app_factory()
    c = client_for(app)
    me = signup(c)
    onboard(c)
    assert c.post("/api/run", json={"action": "schedule_on", "at": "09:15"}).status_code == 200
    assert c.post("/api/run", json={"action": "schedule_off"}).status_code == 200
    assert runners[me["id"]].started == [
        ["schedule", "--at", "09:15", "--email", "asha@example.com"],
        ["schedule", "--off", "--email", "asha@example.com"],
    ]
    assert c.post("/api/run", json={"action": "schedule_on", "at": "25:99"}).status_code == 422
