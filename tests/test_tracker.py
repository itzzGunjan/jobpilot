from jobpilot import report
from jobpilot.db import Tracker
from jobpilot.match import Job, Score


def make(i: int, score: int, apply_type: str = "naukri") -> tuple[Job, Score]:
    job = Job(source="naukri", job_id=str(i), title=f"Job {i}", company="C", url=f"https://x/{i}",
              apply_type=apply_type)
    return job, Score(score, ["skills 3/4"])


def test_candidates_best_first_and_never_twice(tmp_path):
    t = Tracker(tmp_path / "db.sqlite")
    for i, s in [(1, 70), (2, 90), (3, 40)]:
        t.save_job(*make(i, s))
    t.save_job(*make(4, 95, apply_type="external"))
    assert [j.job_id for j in t.candidates(["naukri"], ["naukri"], 60)] == ["2", "1"]

    t.record("naukri:2", "applied", "one-click apply")
    t.record("naukri:1", "failed", "timeout")  # failures are retried next run
    assert [j.job_id for j in t.candidates(["naukri"], ["naukri"], 60)] == ["1"]
    assert t.applied_today("naukri") == 1

    # Seeing the job again in a later search keeps its history.
    t.save_job(*make(2, 91))
    assert t.status("naukri:2") == "applied"


def test_report(tmp_path):
    t = Tracker(tmp_path / "db.sqlite")
    t.save_job(*make(1, 80))
    t.save_job(*make(2, 75, apply_type="external"))
    t.record("naukri:1", "applied", "one-click apply")
    html = report.write(t, tmp_path / "r.html", 60).read_text(encoding="utf-8")
    assert "Applied" in html and "Job 1" in html and "Job 2" in html


def test_top_tier_waits_for_you_when_unattended(tmp_path, monkeypatch):
    import io

    from jobpilot import cli

    t = Tracker(tmp_path / "db.sqlite")
    job, s = make(9, 90)
    job.company = "Google"
    t.save_job(job, s)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))  # no terminal: the daily schedule
    assert cli._ask_top_tier(job, t) == "later"
    assert t.status(job.key) == "ask_you" and t.count_status("ask_you") == 1
    assert cli._ask_top_tier(job, t) == "later"  # asked once, not recorded again
    assert t.count_status("ask_you") == 1
    # ask_you is not final: the job is still a candidate, for `jobpilot review`
    assert [j.job_id for j in t.candidates(["naukri"], ["naukri"], 60)] == ["9"]


def test_top_tier_asks_in_terminal(tmp_path, monkeypatch):
    from jobpilot import cli

    t = Tracker(tmp_path / "db.sqlite")
    job, s = make(10, 90)
    job.company = "Meta"
    t.save_job(job, s)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    monkeypatch.setattr("builtins.input", lambda _: "y")
    assert cli._ask_top_tier(job, t) == "yes"
    monkeypatch.setattr("builtins.input", lambda _: "")
    assert cli._ask_top_tier(job, t) == "no"
    assert t.status(job.key) == "skipped"


def test_env_file_is_read_without_overriding(tmp_path, monkeypatch):
    from jobpilot.cli import load_env_file

    env = tmp_path / ".env"
    env.write_text("# comment\nGOOGLE_CLIENT_ID=abc.apps.googleusercontent.com\nJOBPILOT_TEST_X='quoted'\nEXISTING=new\n", encoding="utf-8")
    monkeypatch.setenv("EXISTING", "old")
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("JOBPILOT_TEST_X", raising=False)
    load_env_file(env)
    import os
    assert os.environ["GOOGLE_CLIENT_ID"] == "abc.apps.googleusercontent.com"
    assert os.environ["JOBPILOT_TEST_X"] == "quoted"
    assert os.environ["EXISTING"] == "old"


def test_wait_for_login_stops_on_logged_in_page_or_closed_window():
    from jobpilot.cli import _wait_for_login

    class FakePage:
        def __init__(self, urls, closed_after=None):
            self.urls, self.n, self.closed_after = urls, 0, closed_after

        @property
        def url(self):
            return self.urls[min(self.n, len(self.urls) - 1)]

        def is_closed(self):
            return self.closed_after is not None and self.n >= self.closed_after

        def wait_for_timeout(self, ms):
            self.n += 1

    page = FakePage(["https://www.naukri.com/nlogin/login"] * 3 + ["https://www.naukri.com/mnjuser/homepage"])
    _wait_for_login(page, "naukri", 1)
    assert page.n == 3  # stopped as soon as the logged-in page appeared
    page = FakePage(["https://www.glassdoor.co.in/profile/login_input.htm"], closed_after=2)
    _wait_for_login(page, "glassdoor", 1)
    assert page.n == 2  # stopped when the window was closed


def test_schedule_creates_one_task_per_account(tmp_path, monkeypatch):
    import plistlib
    import subprocess as sp

    from typer.testing import CliRunner

    from jobpilot import cli
    from jobpilot.accounts import Accounts

    monkeypatch.setattr(cli, "ROOT", tmp_path)
    accounts = Accounts(tmp_path / "data" / "accounts.db", tmp_path / "data" / "users")
    a = accounts.sign_up("a@example.com", "A", "password-a")
    b = accounts.sign_up("b@example.com", "B", "password-b")
    calls = []
    monkeypatch.setattr(sp, "run", lambda args, **kw: calls.append(args))
    monkeypatch.setattr(cli.Path, "home", staticmethod(lambda: tmp_path / "home"))

    runner = CliRunner()
    monkeypatch.setattr(cli.sys, "platform", "darwin")
    assert runner.invoke(cli.app, ["schedule", "--at", "9:05", "--email", "a@example.com"]).exit_code == 0
    assert runner.invoke(cli.app, ["schedule", "--at", "21:00", "--email", "b@example.com"]).exit_code == 0
    plists = sorted((tmp_path / "home" / "Library" / "LaunchAgents").glob("*.plist"))
    assert len(plists) == 2  # one per person, they don't overwrite each other
    first = plistlib.loads(plists[0].read_bytes())
    assert first["ProgramArguments"][1:3] == ["run", "--email"]
    assert {plistlib.loads(p.read_bytes())["StartCalendarInterval"]["Hour"] for p in plists} == {9, 21}

    monkeypatch.setattr(cli.sys, "platform", "win32")
    calls.clear()
    assert runner.invoke(cli.app, ["schedule", "--at", "10:30", "--email", "a@example.com"]).exit_code == 0
    assert calls[0][:2] == ["schtasks", "/Create"] and "10:30" in calls[0]
    assert calls[0][calls[0].index("/TN") + 1] == cli._schedule_id(a.home) != cli._schedule_id(b.home)

    bad = runner.invoke(cli.app, ["schedule", "--at", "7pm"])
    assert bad.exit_code == 1 and "10:30" in bad.output
    assert runner.invoke(cli.app, ["schedule", "--email", "nobody@example.com"]).exit_code == 1
