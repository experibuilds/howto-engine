from fastapi.testclient import TestClient

from app import config as config_mod
from app.config import Config
from app.main import app


def _cfg() -> Config:
    import time
    return Config(settings={"require_auth": True}, loaded_at=time.time() + 10_000, from_defaults=False)


def test_health_and_auth(monkeypatch):
    monkeypatch.setattr(config_mod, "_cache", _cfg())
    c = TestClient(app)
    r = c.get("/v1/health")
    assert r.status_code == 200 and r.headers["X-Content-Type-Options"] == "nosniff"
    assert "X-Request-Id" in r.headers
    r = c.post("/v1/ask", json={"query": "used bike berlin"})
    assert r.status_code == 401 and r.json()["error"] == "unauthorized"


def test_validation_errors_are_clean(monkeypatch):
    monkeypatch.setattr(config_mod, "_cache", _cfg())
    c = TestClient(app)
    r = c.post("/v1/ask", json={"query": "x" * 600}, headers={"X-API-Key": "nope"})
    assert r.status_code in (401, 422)


def test_docs_available():
    c = TestClient(app)
    assert c.get("/openapi.json").status_code == 200


def test_me_endpoints(monkeypatch):
    from app import auth, db, limits
    from app import main as main_mod

    async def fake_principal():
        return auth.Principal("user", "00000000-0000-0000-0000-000000000001", "dev1", True)

    calls = []

    async def fake_rpc(fn, args):
        calls.append((fn, args))
        if fn == "set_username":
            return {"ok": False, "error": "taken"} if args["p_name"] == "taken_name" else {"ok": True, "username": args["p_name"]}
        if fn == "username_available":
            return {"available": args["p_name"] != "taken_name", "reason": None}
        return None

    async def fake_hit(*a, **k):
        return True

    async def fake_select(table, params=None):
        return [{"username": "swift_otter42", "username_changed_at": None}]

    monkeypatch.setattr(config_mod, "_cache", _cfg())
    app.dependency_overrides[main_mod.principal] = fake_principal
    monkeypatch.setattr(db, "rpc", fake_rpc)
    monkeypatch.setattr(db, "select", fake_select)
    monkeypatch.setattr(limits, "hit", fake_hit)
    try:
        c = TestClient(app)
        assert c.get("/v1/me").json()["username"] == "swift_otter42"
        assert c.post("/v1/me/username", json={"username": "swift_otter42"}).json()["ok"] is True
        assert c.post("/v1/me/username", json={"username": "taken_name"}).json()["error"] == "taken"
        assert c.post("/v1/me/username", json={"username": "x"}).status_code == 422
        assert c.get("/v1/username/available", params={"name": "taken_name"}).json()["available"] is False
        assert c.post("/v1/me/ping", json={"kind": "app_open", "platform": "ios", "app_version": "1.1.0"}).json()["ok"]
        assert c.post("/v1/me/ping", json={"kind": "evil"}).status_code == 422
        assert ("touch_activity", {"p_user": "00000000-0000-0000-0000-000000000001", "p_device": "dev1", "p_kind": "app_open",
                                   "p_version": "1.1.0", "p_platform": "ios", "p_anonymous": True}) in calls
    finally:
        app.dependency_overrides.clear()
