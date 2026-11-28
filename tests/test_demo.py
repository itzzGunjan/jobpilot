"""The public demo: sample data, one-click entry, and nothing can be changed."""

from fastapi.testclient import TestClient

from jobpilot.server import create_app


def demo_client(tmp_path) -> TestClient:
    return TestClient(create_app(data_dir=tmp_path / "data", demo=True), follow_redirects=False)


def test_demo_entry_and_sample_data(tmp_path):
    c = demo_client(tmp_path)
    assert c.get("/auth/config").json() == {"google": False, "demo": True}
    assert c.get("/healthz").json() == {"ok": True}
    assert c.get("/api/summary").status_code == 401
    assert c.post("/auth/demo").status_code == 200

    me = c.get("/api/me").json()
    assert me["demo"] is True and me["onboarded"] is True and me["name"] == "Demo Candidate"
    s = c.get("/api/summary").json()
    assert s["counts"]["applied"] == 14 and s["counts"]["ask_you"] == 3
    assert s["counts"]["needs_manual"] == 3 and s["total"] == 184 and s["missing"] == []
    waiting = c.get("/api/jobs?status=ask_you").json()["jobs"]
    assert len(waiting) == 3 and all(j["top_tier"] for j in waiting)
    assert c.get("/api/profile").json()["skills"]  # skills come from extra_skills


def test_demo_is_read_only(tmp_path):
    c = demo_client(tmp_path)
    c.post("/auth/demo")
    key = c.get("/api/jobs").json()["jobs"][0]["key"]
    blocked = [
        c.post("/api/run", json={"action": "search"}),
        c.post("/api/run/stop"),
        c.post("/api/profile", json={"min_score": 10}),
        c.post(f"/api/jobs/{key}/status", json={"status": "skipped"}),
        c.post("/api/resume", files={"file": ("cv.pdf", b"%PDF-1.4", "application/pdf")}),
        c.post("/api/onboarding", json={}),
        c.post("/auth/signup", json={"email": "x@example.com", "password": "long enough"}),
        c.post("/auth/login", json={"email": "demo@jobpilot.example", "password": "guess"}),
    ]
    assert [r.status_code for r in blocked] == [403] * len(blocked)
    assert "read-only demo" in blocked[0].json()["detail"]


def test_demo_seeding_is_idempotent(tmp_path):
    demo_client(tmp_path)
    c = demo_client(tmp_path)  # a restart: same data dir
    c.post("/auth/demo")
    assert c.get("/api/summary").json()["total"] == 184


def test_no_demo_entry_on_a_normal_server(tmp_path):
    c = TestClient(create_app(data_dir=tmp_path / "data"))
    assert c.post("/auth/demo").status_code == 404
    assert c.get("/auth/config").json()["demo"] is False
