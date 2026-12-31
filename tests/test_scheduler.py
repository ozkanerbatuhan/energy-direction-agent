import asyncio
import sys
import types
import unittest
from unittest.mock import AsyncMock, patch


def _load_scheduler():
    """Import app.scheduler with its heavy neighbours stubbed out, so the
    test needs no APScheduler/FastAPI install and no network."""
    stubs = {}

    def stub(name, **attrs):
        module = types.ModuleType(name)
        for key, value in attrs.items():
            setattr(module, key, value)
        stubs[name] = module
        return module

    class _Scheduler:
        running = False

        def add_job(self, *args, **kwargs):
            pass

        def start(self):
            pass

        def shutdown(self, wait=True):
            pass

    stub("apscheduler")
    stub("apscheduler.schedulers")
    stub("apscheduler.schedulers.asyncio", AsyncIOScheduler=_Scheduler)
    stub("apscheduler.triggers")
    stub("apscheduler.triggers.interval", IntervalTrigger=object)
    stub("app.auth", refresh_tgt=AsyncMock())
    stub("app.config", settings=types.SimpleNamespace(
        AUTH_REFRESH_MINUTES=90, FETCH_INTERVAL_MINUTES=15))
    stub("app.engine", calculate_daily_forecast=lambda raw: {"ok": True})
    stub("app.fetcher", fetch_all_data=AsyncMock(), fetch_lock=asyncio.Lock())
    stub("app.storage", read_data=AsyncMock(), write_data=AsyncMock(),
         cleanup_old_history=lambda days=3: None)

    saved = {name: sys.modules.get(name) for name in stubs}
    saved["app.scheduler"] = sys.modules.get("app.scheduler")
    sys.modules.update(stubs)
    sys.modules.pop("app.scheduler", None)
    try:
        import app.scheduler as scheduler
        return scheduler
    finally:
        for name, module in saved.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module


scheduler = _load_scheduler()

DATE_RANGE = {"start": "2026-12-22", "end": "2026-12-23"}
GOOD = {
    "load_estimation": {"items": [1]},
    "realtime_consumption": {"items": [2]},
    "realtime_generation": {"items": [3]},
    "outages": {"planned": {"items": []}, "unplanned": None},
    "fetched_at": "2026-12-22T10:00:00+03:00",
    "date_range": DATE_RANGE,
}
ALL_FAILED = {
    "load_estimation": None,
    "realtime_consumption": None,
    "realtime_generation": None,
    "outages": {"planned": None, "unplanned": None},
    "fetched_at": "2026-12-22T10:15:00+03:00",
    "date_range": DATE_RANGE,
}


class FetchAndProcessTests(unittest.IsolatedAsyncioTestCase):
    async def _run(self, fetches, store):
        write = AsyncMock()
        with patch.object(scheduler, "fetch_all_data",
                          AsyncMock(side_effect=fetches)), \
             patch.object(scheduler, "refresh_tgt", AsyncMock()), \
             patch.object(scheduler, "read_data",
                          AsyncMock(return_value=store)), \
             patch.object(scheduler, "write_data", write), \
             patch.object(scheduler, "calculate_daily_forecast",
                          return_value={"ok": True}) as forecast, \
             patch.object(scheduler, "cleanup_old_history"):
            await scheduler.fetch_and_process()
        return write, forecast

    async def test_all_requests_failed_keeps_old_data(self):
        store = {"raw_data": dict(GOOD), "prediction": {"old": True}}
        write, forecast = await self._run(
            [dict(ALL_FAILED), dict(ALL_FAILED)], store)
        write.assert_not_awaited()
        forecast.assert_not_called()
        self.assertEqual(store["raw_data"], GOOD)

    async def test_partial_failure_keeps_previous_values(self):
        partial = dict(ALL_FAILED, realtime_consumption={"items": [9]})
        store = {"raw_data": dict(GOOD)}
        write, _ = await self._run([partial], store)
        saved = store["raw_data"]
        self.assertEqual(saved["realtime_consumption"], {"items": [9]})
        self.assertEqual(saved["load_estimation"], GOOD["load_estimation"])
        self.assertEqual(saved["outages"]["planned"], {"items": []})
        self.assertIn("load_estimation", saved["stale_fields"])
        self.assertIn("outages.planned", saved["stale_fields"])
        write.assert_awaited()

    async def test_previous_day_values_are_not_carried_over(self):
        partial = dict(ALL_FAILED, realtime_consumption={"items": [9]},
                       date_range={"start": "2026-12-23", "end": "2026-12-24"})
        store = {"raw_data": dict(GOOD)}
        await self._run([partial], store)
        self.assertIsNone(store["raw_data"]["load_estimation"])
        self.assertNotIn("stale_fields", store["raw_data"])


if __name__ == "__main__":
    unittest.main()
