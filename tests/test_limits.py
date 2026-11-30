import pytest

from app import limits
from app.config import Config


@pytest.mark.asyncio
async def test_daily_limit_default_and_override(monkeypatch):
    limits._overrides.clear()
    cfg = Config(settings={"queries_per_device_per_day": 4})

    async def fake_select(table, params):
        return [{"daily_queries": 50}] if params["subject"] == "eq.tester" else []

    monkeypatch.setattr(limits.db, "select", fake_select)
    assert await limits.daily_limit_for(cfg, "someone") == 4
    assert await limits.daily_limit_for(cfg, "tester") == 50


@pytest.mark.asyncio
async def test_blocked_account_and_store_outage(monkeypatch):
    limits._overrides.clear()
    cfg = Config(settings={"queries_per_device_per_day": 4})

    async def blocked(table, params):
        return [{"daily_queries": 0}]

    monkeypatch.setattr(limits.db, "select", blocked)
    with pytest.raises(Exception) as e:
        await limits.enforce_request_limits(cfg, "bad", "1.2.3.4", internal=False)
    assert getattr(e.value, "status_code", None) == 429

    limits._overrides.clear()

    async def down(table, params):
        raise RuntimeError("supabase down")

    monkeypatch.setattr(limits.db, "select", down)
    assert await limits.daily_limit_for(cfg, "x") == 4  # falls back to default


@pytest.mark.asyncio
async def test_local_fallback_counts(monkeypatch):
    async def down(fn, args):
        raise RuntimeError("down")

    monkeypatch.setattr(limits.db, "rpc", down)
    limits._local.clear()
    results = [await limits.hit("k", 60, 2) for _ in range(3)]
    assert results == [True, True, False]


@pytest.mark.asyncio
async def test_only_delivered_answers_count(monkeypatch):
    limits._overrides.clear()
    cfg = Config(settings={"queries_per_device_per_day": 2})
    used = {"n": 2}

    async def fake_select(table, params):
        if table == "rate_counters":
            return [{"count": used["n"]}]
        return []

    async def fake_rpc(fn, args):
        return {"allowed": True}

    monkeypatch.setattr(limits.db, "select", fake_select)
    monkeypatch.setattr(limits.db, "rpc", fake_rpc)
    with pytest.raises(Exception) as e:
        await limits.enforce_request_limits(cfg, "u", "1.1.1.1", internal=False)
    assert getattr(e.value, "status_code", None) == 429
    used["n"] = 1
    await limits.enforce_request_limits(cfg, "u", "1.1.1.1", internal=False)  # under limit: allowed
