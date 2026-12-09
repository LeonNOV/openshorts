"""Where the paid proxy bytes come from, and the trail that survives a deploy.

DataImpulse showed ~0.2 $/day of traffic with the static pool healthy, and
$14 on 28-aug-2026 that nothing on the server could explain (in-memory
counter, hourly log rotation). These pin the two leaks found and the ledger.
"""
import asyncio
import json
import os

import pytest

from cloud import metering, proxy_ledger


def _route(winner, attempts):
    return {"winner": winner, "paid_bytes": sum(a["bytes"] for a in attempts if a.get("paid")),
            "attempts": attempts}


def test_route_line_round_trip():
    route = _route("fallback", [
        {"label": "HD-static1", "ok": False, "bytes": 0, "paid": False, "error": "HTTP Error 403"},
        {"label": "HD", "ok": False, "bytes": 31_000_000, "paid": True, "error": "read timed out"},
        {"label": "fallback", "ok": True, "bytes": 70_000_000, "paid": True},
    ])
    parsed = proxy_ledger.parse_route_line("PROXY_ROUTE=" + json.dumps(route))
    assert parsed == route
    assert proxy_ledger.parse_route_line("PROXY_ROUTE=not json") is None
    assert proxy_ledger.parse_route_line("other") is None


def test_paid_bytes_count_failed_paid_attempts_too():
    route = _route("fallback", [
        {"label": "HD", "ok": False, "bytes": 31_000_000, "paid": True, "error": "x"},
        {"label": "fallback", "ok": True, "bytes": 70_000_000, "paid": True},
    ])
    assert proxy_ledger.paid_bytes_of(route) == 101_000_000
    assert proxy_ledger.used_paid(route)


def test_free_download_is_not_paid():
    route = _route("HD-static1", [{"label": "HD-static1", "ok": True, "bytes": 90_000_000, "paid": False}])
    assert not proxy_ledger.used_paid(route)
    assert proxy_ledger.describe_failures(route) == ""


def test_failure_summary_names_the_free_routes_that_failed():
    route = _route("HD", [
        {"label": "HD-static1", "ok": False, "bytes": 0, "paid": False, "error": "Sign in to confirm you're not a bot"},
        {"label": "HD-static2", "ok": False, "bytes": 0, "paid": False, "error": "HTTP Error 429"},
        {"label": "HD", "ok": True, "bytes": 50_000_000, "paid": True},
    ])
    text = proxy_ledger.describe_failures(route)
    assert "HD-static1: Sign in" in text and "HD-static2: HTTP Error 429" in text
    assert "HD:" not in text


def test_alert_folds_a_burst_into_one_message(monkeypatch):
    sent = []

    async def fake_send(text):
        sent.append(text)

    import cloud.alerts as alerts
    monkeypatch.setattr(alerts, "send_telegram", fake_send)
    monkeypatch.setattr(proxy_ledger, "_persist", lambda *a, **k: asyncio.sleep(0))
    proxy_ledger._pending.update(count=0, bytes=0, lines=[], last_sent=0.0)

    async def go():
        for i in range(4):
            await proxy_ledger.record_download(f"job{i}xxxx", _route("fallback", [
                {"label": "HD-static1", "ok": False, "bytes": 0, "paid": False, "error": "HTTP Error 403"},
                {"label": "fallback", "ok": True, "bytes": 10_000_000, "paid": True}]),
                "https://www.youtube.com/watch?v=x")
    asyncio.run(go())
    assert len(sent) == 1                      # the other three wait for the cooldown
    assert "DataImpulse" in sent[0] and "10.0 MB" in sent[0] and "HD-static1: HTTP Error 403" in sent[0]
    assert proxy_ledger._pending["count"] == 3


def test_host_of_strips_credentials_and_paths():
    assert proxy_ledger.host_of("https://user:pw@www.youtube.com/watch?v=1") == "www.youtube.com"
    assert proxy_ledger.host_of(None) is None


class TestDailyBudget:
    def _prime(self, monkeypatch, used_mb, budget_mb=500):
        async def fake_today():
            return int(used_mb * 1e6)
        monkeypatch.setattr(proxy_ledger, "paid_bytes_today", fake_today)
        monkeypatch.setattr(proxy_ledger, "DAILY_BUDGET_MB", budget_mb)
        proxy_ledger._budget_alerted["day"] = None

    def test_under_budget_allows_paid(self, monkeypatch):
        self._prime(monkeypatch, used_mb=100)
        assert asyncio.run(proxy_ledger.budget_exceeded()) is False

    def test_over_budget_blocks_and_alerts_once_per_day(self, monkeypatch):
        self._prime(monkeypatch, used_mb=600)
        sent = []

        async def fake_send(text):
            sent.append(text)
        import cloud.alerts as alerts
        monkeypatch.setattr(alerts, "send_telegram", fake_send)
        assert asyncio.run(proxy_ledger.budget_exceeded()) is True
        assert asyncio.run(proxy_ledger.budget_exceeded()) is True
        assert len(sent) == 1 and "budget" in sent[0].lower()

    def test_zero_disables_the_cap(self, monkeypatch):
        self._prime(monkeypatch, used_mb=99999, budget_mb=0)
        assert asyncio.run(proxy_ledger.budget_exceeded()) is False
