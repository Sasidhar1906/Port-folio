import pytest
from fastapi.testclient import TestClient

from app import main

GOOD = {"name": "Ada Lovelace", "email": "ada@example.com", "message": "Hello, I liked your routing project."}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("PORTFOLIO_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("ADMIN_TOKEN", "s3cret")
    monkeypatch.setenv("CONTACT_RATE_LIMIT", "3")
    return TestClient(main.create_app())


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_site_is_served_but_backend_is_not(client):
    assert "Chakrapani" in client.get("/").text
    assert client.get("/assets/app.js").status_code == 200
    assert client.get("/backend/app/main.py").status_code == 404


def test_contact_is_stored_and_listed(client):
    assert client.post("/api/contact", json=GOOD).status_code == 201
    inbox = client.get("/api/messages", headers={"X-Admin-Token": "s3cret"}).json()
    assert len(inbox) == 1
    assert inbox[0]["email"] == "ada@example.com"


@pytest.mark.parametrize("patch", [
    {"email": "not-an-email"},
    {"name": "A"},
    {"message": "short"},
    {"message": "x" * 2001},
])
def test_contact_validation(client, patch):
    assert client.post("/api/contact", json={**GOOD, **patch}).status_code == 422


def test_honeypot_is_accepted_but_not_stored(client):
    assert client.post("/api/contact", json={**GOOD, "website": "http://spam"}).status_code == 201
    assert client.get("/api/messages", headers={"X-Admin-Token": "s3cret"}).json() == []


def test_rate_limit(client):
    codes = [client.post("/api/contact", json=GOOD).status_code for _ in range(4)]
    assert codes == [201, 201, 201, 429]


def test_messages_requires_token(client):
    assert client.get("/api/messages").status_code == 401
    assert client.get("/api/messages", headers={"X-Admin-Token": "wrong"}).status_code == 401


def test_messages_hidden_without_admin_token(tmp_path, monkeypatch):
    monkeypatch.setenv("PORTFOLIO_DB", str(tmp_path / "test.db"))
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    assert TestClient(main.create_app()).get("/api/messages").status_code == 404


def test_stats_cached_and_partial_failure(client, monkeypatch):
    calls = {"cf": 0}

    async def cf(_client, handle):
        calls["cf"] += 1
        return {"rating": 1239, "max_rating": 1239, "rank": "pupil"}

    async def lc(_client, handle):
        raise RuntimeError("leetcode is down")

    monkeypatch.setattr(main, "fetch_codeforces", cf)
    monkeypatch.setattr(main, "fetch_leetcode", lc)

    first = client.get("/api/stats").json()
    assert first["codeforces"]["rating"] == 1239
    assert first["leetcode"] is None
    assert first["cached"] is False

    assert client.get("/api/stats").json()["cached"] is True
    assert calls["cf"] == 1
