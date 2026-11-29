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
