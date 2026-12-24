from backend.config import settings
from backend import assistant
from backend.accounts import Account, LoginSession, COOKIE
from test_api import project
from sqlalchemy import select
import httpx


def test_isolation_and_recovery(api, monkeypatch):
    c, factory = api
    old = project(c)
    monkeypatch.setattr(settings, "fixture_access", False)
    a = {"username": "StudentA", "password": "a different long passphrase"}
    first = c.post("/api/v1/auth/register", json=a).json()
    assert c.get("/api/v1/projects").json() == []
    assert c.get(f"/api/v1/projects/{old}/snapshot").status_code == 404
    assert c.post("/api/v1/auth/register", json=a).status_code == 409
    pid = project(c)
    root = "/api/v1/projects/" + pid
    run = c.post(root + "/runs", json={"objective": "Does training improve accuracy?"}).json()["id"]
    token = c.cookies.get(COOKIE)
    with factory() as db:
        user = db.scalar(select(Account))
        assert user.password_hash.startswith("$argon2") and user.recovery_hash != first["recovery"]
        assert db.scalar(select(LoginSession)).digest != token
    c.cookies.clear()
    assert c.post("/api/v1/auth/register", json={**a, "username": "studentB"}).is_success
    assert not c.get("/api/v1/projects").json()
    for path in (
        root + "/snapshot",
        root + "/room",
        root + "/studio",
        root + "/retrieve?q=test",
        "/api/v1/runs/" + run,
    ):
        assert c.get(path).status_code == 404
    assert c.post(root + "/members", json={"name": "Guest", "role": "reviewer"}).status_code == 404
    assert c.post("/api/v1/auth/reset", json={**a, "recovery": "wrong"}).status_code == 401
    reset = {**a, "password": "new secure test phrase", "recovery": first["recovery"]}
    res = c.post("/api/v1/auth/reset", json=reset)
    assert res.is_success and res.json()["recovery"] != first["recovery"]
    assert c.post("/api/v1/auth/reset", json=reset).status_code == 401
    assert c.get(root + "/snapshot").is_success
    assert c.post(
        "/api/v1/auth/password", json={"current": reset["password"], "password": "Another changed secure password"}
    ).is_success
    assert c.get("/api/v1/auth/session").json()["username"] == "studenta"
    c.cookies.clear()
    c.cookies.set(COOKIE, token)
    assert c.get(root + "/snapshot").status_code == 401


def test_assistant(api, monkeypatch):
    c, _ = api

    def respond(*args, **kwargs):
        return httpx.Response(
            200,
            request=httpx.Request("POST", "https://example.org"),
            json={"choices": [{"message": {"content": '{"action":"translation","text":"Hola"}'}}]},
        )

    monkeypatch.setattr(assistant.httpx, "post", respond)
    data = {"mode": "translate", "language": "Spanish", "text": "Hello"}
    assert c.post("/api/v1/assistant", json=data).json()["text"] == "Hola"
    assert c.post("/api/v1/assistant", json={**data, "mode": "command"}).status_code == 503


def test_session_expiry_all_device_logout_and_throttle(api, monkeypatch):
    from backend.accounts import Window

    c, factory = api
    monkeypatch.setattr(settings, "fixture_access", False)
    bad = {"username": "bad", "password": "short"}
    assert c.post("/api/v1/auth/register", json=bad).status_code == 422
    assert c.post("/api/v1/auth/login", json={"password": "old"}).status_code == 422
    assert c.get("/api/v1/projects").status_code == 401
    credentials = {"username": "person", "password": "sample test passphrase"}
    assert c.post("/api/v1/auth/register", json=credentials).is_success
    first = c.cookies.get(COOKIE)
    c.cookies.clear()
    assert c.post("/api/v1/auth/login", json=credentials).is_success
    assert c.post("/api/v1/auth/logout?everywhere=true").is_success
    c.cookies.set(COOKIE, first)
    assert c.get("/api/v1/projects").status_code == 401
    c.cookies.clear()
    assert c.post("/api/v1/auth/login", json=credentials).is_success
    with factory.begin() as db:
        db.scalar(select(LoginSession)).expires = 0
    assert c.get("/api/v1/projects").status_code == 401
    with factory.begin() as db:
        for row in db.scalars(select(Window)):
            row.count = 45
    assert c.post("/api/v1/auth/login", json=credentials).status_code == 429
