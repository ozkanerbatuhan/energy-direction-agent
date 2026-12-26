"""Startup behaviour of the lifespan (no network)."""

import asyncio
import logging
import threading
import time
from unittest.mock import AsyncMock, Mock

from fastapi.testclient import TestClient

from app import main, scheduler


def _stub_scheduler(monkeypatch):
    start_scheduler = Mock()
    stop_scheduler = Mock()
    monkeypatch.setattr(main, "start_scheduler", start_scheduler)
    monkeypatch.setattr(main, "stop_scheduler", stop_scheduler)
    return start_scheduler, stop_scheduler


def test_health_answers_while_the_initial_fetch_is_still_running(monkeypatch):
    release_refresh = threading.Event()
    fetched = threading.Event()

    async def blocked_refresh():
        await asyncio.to_thread(release_refresh.wait)

    async def fake_fetch():
        fetched.set()

    start_scheduler, stop_scheduler = _stub_scheduler(monkeypatch)
    monkeypatch.setattr(main, "refresh_tgt", blocked_refresh)
    monkeypatch.setattr(main, "fetch_and_process", fake_fetch)

    started = time.monotonic()
    with TestClient(main.app) as client:
        response = client.get("/")
        assert time.monotonic() - started < 1
        assert response.status_code == 200
        assert response.json()["status"] == "ok"
        assert not fetched.is_set()

        release_refresh.set()
        assert fetched.wait(timeout=1)

    start_scheduler.assert_called_once_with()
    stop_scheduler.assert_called_once_with()


def test_initial_fetch_error_does_not_stop_the_server(monkeypatch, caplog):
    async def failing_refresh():
        raise RuntimeError("EPİAŞ is down")

    fetch = AsyncMock()
    _stub_scheduler(monkeypatch)
    monkeypatch.setattr(main, "refresh_tgt", failing_refresh)
    monkeypatch.setattr(main, "fetch_and_process", fetch)

    async def scenario():
        async with main.lifespan(main.app):
            await asyncio.sleep(0.01)

    with caplog.at_level(logging.ERROR, logger="app.main"):
        asyncio.run(scenario())

    fetch.assert_not_awaited()
    assert "Initial fetch failed" in caplog.text


def test_shutdown_during_the_initial_fetch_ends_cleanly(monkeypatch):
    async def blocked_refresh():
        await asyncio.Event().wait()

    _, stop_scheduler = _stub_scheduler(monkeypatch)
    monkeypatch.setattr(main, "refresh_tgt", blocked_refresh)
    monkeypatch.setattr(main, "fetch_and_process", AsyncMock())

    async def scenario():
        context = main.lifespan(main.app)
        await asyncio.wait_for(context.__aenter__(), timeout=1)
        await asyncio.wait_for(context.__aexit__(None, None, None), timeout=1)

    asyncio.run(scenario())
    stop_scheduler.assert_called_once_with()


def test_fetch_cycles_do_not_overlap(monkeypatch):
    async def scenario():
        release = asyncio.Event()
        entered = []

        async def blocked_cycle():
            entered.append(1)
            await release.wait()

        monkeypatch.setattr(scheduler, "_fetch_and_process", blocked_cycle)
        first = asyncio.create_task(scheduler.fetch_and_process())
        second = asyncio.create_task(scheduler.fetch_and_process())
        await asyncio.sleep(0.01)
        assert len(entered) == 1

        release.set()
        await asyncio.wait_for(asyncio.gather(first, second), timeout=1)
        assert len(entered) == 2

    asyncio.run(scenario())
