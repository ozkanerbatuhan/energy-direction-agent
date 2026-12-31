"""
history.py: data of past days for the public endpoints.

One past day costs 11 requests to EPİAŞ and anybody can ask for any day, so nothing in a
request may force a fetch. A day is fetched only when all of these are true:
  • it is not in the cache on disk (complete days)
  • it was not fetched in the last HOLD_SECONDS (days that are not complete yet)
  • no other request is fetching it right now
  • fewer than MAX_FETCHES_PER_HOUR past days were fetched in the last hour
"""

import asyncio
import logging
import time
from collections import OrderedDict, deque
from weakref import WeakValueDictionary

from app.fetcher import fetch_all_data, fetch_lock
from app.storage import is_day_complete, read_history_cache, write_history_cache

logger = logging.getLogger(__name__)

HOLD_SECONDS = 5 * 60
MAX_HELD_DAYS = 8  # they stay in memory
MAX_FETCHES_PER_HOUR = 30

# Days that may not go to disk yet: day → (time of the fetch, raw data), oldest first
_held: OrderedDict[str, tuple[float, dict]] = OrderedDict()
# Start times of the fetches in the last hour
_fetches: deque[float] = deque()
# A lock disappears when no request uses it any more
_locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()


class FetchLimitReached(Exception):
    """Too many past days were fetched in the last hour."""

    def __init__(self, retry_after: int):
        super().__init__(f"next fetch possible in {retry_after} s")
        self.retry_after = retry_after


def _wait_for_fetch(now: float) -> int:
    """Seconds until another day may be fetched, 0 when it may be fetched now."""
    while _fetches and now - _fetches[0] >= 3600:
        _fetches.popleft()
    if len(_fetches) < MAX_FETCHES_PER_HOUR:
        return 0
    return int(3600 - (now - _fetches[0])) + 1


async def load_past_day(day: str) -> dict:
    """
    Return the raw data of a past day (YYYY-MM-DD), from the cache when possible.
    Raises FetchLimitReached when the day would have to be fetched but the limit is used up.
    """
    lock = _locks.setdefault(day, asyncio.Lock())
    async with lock:
        cached = await read_history_cache(day)
        if cached:
            return cached

        now = time.monotonic()
        held = _held.get(day)
        if held and now - held[0] < HOLD_SECONDS:
            return held[1]

        wait = _wait_for_fetch(now)
        if wait:
            logger.warning("Limit of past-day fetches reached, not fetching %s.", day)
            if held:
                return held[1]
            raise FetchLimitReached(wait)

        _fetches.append(now)
        logger.info("Fetching the past day %s…", day)
        raw = await _fetch_locked(day)
        _held.pop(day, None)
        if is_day_complete(day, raw):
            await write_history_cache(day, raw)
        elif raw:
            _held[day] = (time.monotonic(), raw)
            while len(_held) > MAX_HELD_DAYS:
                _held.popitem(last=False)
        return raw



async def _fetch_locked(day: str) -> dict:
    # Wait for any in-flight startup/hourly fetch (and its first login)
    # instead of starting a second EPİAŞ fetch alongside it.
    async with fetch_lock:
        return await fetch_all_data(target_date=day)
