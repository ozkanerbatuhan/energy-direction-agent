"""Limits on fetching past days (no network, no sleep)."""

import asyncio
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from app import history

DAY = "2026-12-10"


class LoadPastDayTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.disk = {}
        self.now = 1000.0
        self.complete = False
        self.fetch = AsyncMock(side_effect=self._fetch)
        history._held.clear()
        history._fetches.clear()

        async def read(day):
            return self.disk.get(day)

        async def write(day, raw):
            self.disk[day] = raw

        for name, value in (
            ("fetch_all_data", self.fetch),
            ("fetch_lock", asyncio.Lock()),
            ("read_history_cache", read),
            ("write_history_cache", write),
            ("is_day_complete", lambda day, raw: self.complete),
        ):
            patcher = patch.object(history, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        clock = patch.object(history.time, "monotonic", lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)

    async def _fetch(self, target_date):
        await asyncio.sleep(0)  # lets the other requests run, like a real fetch
        return {"day": target_date, "fetch": self.fetch.await_count}

    async def test_requests_at_the_same_time_share_one_fetch(self):
        for self.complete in (True, False):
            with self.subTest(complete=self.complete):
                self.fetch.reset_mock()
                day = f"2026-12-1{int(self.complete)}"
                answers = await asyncio.gather(*(history.load_past_day(day) for _ in range(7)))
                self.assertEqual(self.fetch.await_count, 1)
                self.assertTrue(all(a == answers[0] for a in answers))

    async def test_complete_day_is_fetched_once(self):
        self.complete = True
        await history.load_past_day(DAY)
        self.now += 7 * 86400
        await history.load_past_day(DAY)
        self.assertEqual(self.fetch.await_count, 1)
        self.assertNotIn(DAY, history._held)

    async def test_incomplete_day_is_fetched_again_only_after_the_hold(self):
        await history.load_past_day(DAY)
        self.now += history.HOLD_SECONDS - 1
        await history.load_past_day(DAY)
        self.assertEqual(self.fetch.await_count, 1)
        self.now += 1
        await history.load_past_day(DAY)
        self.assertEqual(self.fetch.await_count, 2)

    async def test_walking_through_days_stops_at_the_limit(self):
        self.complete = True
        days = [f"2025-{month:02}-{day:02}" for month in (1, 2) for day in range(1, 29)]
        for day in days[: history.MAX_FETCHES_PER_HOUR]:
            await history.load_past_day(day)
        with self.assertRaises(history.FetchLimitReached) as caught:
            await history.load_past_day(days[-1])
        self.assertEqual(self.fetch.await_count, history.MAX_FETCHES_PER_HOUR)

        await history.load_past_day(days[0])  # cached days still answer
        self.now += caught.exception.retry_after
        await history.load_past_day(days[-1])
        self.assertEqual(self.fetch.await_count, history.MAX_FETCHES_PER_HOUR + 1)

    async def test_old_answer_is_better_than_none_at_the_limit(self):
        first = await history.load_past_day(DAY)
        self.now += history.HOLD_SECONDS
        history._fetches.extend([self.now] * history.MAX_FETCHES_PER_HOUR)
        self.assertEqual(await history.load_past_day(DAY), first)
        self.assertEqual(self.fetch.await_count, 1)

    async def test_memory_holds_only_a_few_days(self):
        for day in range(1, history.MAX_HELD_DAYS + 4):
            await history.load_past_day(f"2026-11-{day:02}")
        self.assertEqual(len(history._held), history.MAX_HELD_DAYS)
        self.assertNotIn("2026-11-01", history._held)

    async def test_failed_fetch_does_not_block_the_day(self):
        self.fetch.side_effect = [RuntimeError("boom"), {"day": DAY}]
        with self.assertRaises(RuntimeError):
            await history.load_past_day(DAY)
        self.assertEqual(await history.load_past_day(DAY), {"day": DAY})


    async def test_uncached_day_waits_for_an_in_flight_fetch(self):
        # While the startup/hourly fetch holds the shared lock, a past-day
        # request must not start a second fetch of its own.
        async with history.fetch_lock:
            task = asyncio.create_task(history.load_past_day(DAY))
            await asyncio.sleep(0)
            await asyncio.sleep(0)
            self.assertEqual(self.fetch.await_count, 0)
            self.assertFalse(task.done())
        answer = await task
        self.assertEqual(self.fetch.await_count, 1)
        self.assertEqual(answer["day"], DAY)
