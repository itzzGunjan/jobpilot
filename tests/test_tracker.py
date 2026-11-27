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
    html = report.write(t, tmp_path / "r.html", 60).read_text()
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
    env.write_text("# comment\nGOOGLE_CLIENT_ID=abc.apps.googleusercontent.com\nJOBPILOT_TEST_X='quoted'\nEXISTING=new\n")
    monkeypatch.setenv("EXISTING", "old")
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("JOBPILOT_TEST_X", raising=False)
    load_env_file(env)
    import os
    assert os.environ["GOOGLE_CLIENT_ID"] == "abc.apps.googleusercontent.com"
    assert os.environ["JOBPILOT_TEST_X"] == "quoted"
    assert os.environ["EXISTING"] == "old"
