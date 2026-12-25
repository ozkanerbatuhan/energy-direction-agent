"""Startup behaviour of the lifespan (no network)."""

import asyncio
from unittest.mock import AsyncMock, Mock

from app import main


def test_lifespan_does_not_wait_for_the_initial_fetch(monkeypatch):
    async def scenario():
        release_refresh = asyncio.Event()

        async def blocked_refresh():
            await release_refresh.wait()

        fetch = AsyncMock()
        start_scheduler = Mock()
        stop_scheduler = Mock()
        monkeypatch.setattr(main, "refresh_tgt", blocked_refresh)
        monkeypatch.setattr(main, "fetch_and_process", fetch)
        monkeypatch.setattr(main, "start_scheduler", start_scheduler)
        monkeypatch.setattr(main, "stop_scheduler", stop_scheduler)

        context = main.lifespan(main.app)
        await asyncio.wait_for(context.__aenter__(), timeout=1)
        try:
            start_scheduler.assert_called_once_with()
            fetch.assert_not_awaited()

            release_refresh.set()
            for _ in range(10):
                await asyncio.sleep(0)
                if fetch.await_count:
                    break
            fetch.assert_awaited_once_with()
        finally:
            release_refresh.set()
            await context.__aexit__(None, None, None)

        stop_scheduler.assert_called_once_with()

    asyncio.run(scenario())
