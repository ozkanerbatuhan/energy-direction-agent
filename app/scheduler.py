"""
scheduler.py: background jobs with APScheduler.

Two periodic jobs:
  1. Login ticket (TGT) refresh, every 90 minutes
  2. Data fetch + forecast, every 15 minutes
"""


import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.auth import refresh_tgt
from app.config import settings
from app.engine import calculate_daily_forecast
from app.fetcher import fetch_all_data, fetch_lock as _fetch_lock
from app.storage import read_data, write_data, cleanup_old_history

logger = logging.getLogger(__name__)

# Module-level scheduler object
scheduler = AsyncIOScheduler()

# Only one fetch cycle at a time, so the first fetch at startup and a regular job cannot overlap.
# _fetch_lock is fetcher.fetch_lock, shared with past-day loads.

# A forecast makes no sense without these fields; when they are missing, the old data is kept.
REQUIRED_FIELDS = ("realtime_consumption",)


def _keep_previous_values(raw_data: dict, previous: dict | None) -> list[str]:
    """Fill fields that came back empty from the previous fetch of the same
    date range, so a partial outage does not erase good values with None.
    Returns the names of the fields kept from the previous fetch."""
    if not previous or previous.get("date_range") != raw_data.get("date_range"):
        return []
    stale = []
    for key, value in raw_data.items():
        if key in ("fetched_at", "date_range"):
            continue
        old = previous.get(key)
        if value is None and old is not None:
            raw_data[key] = old
            stale.append(key)
        elif isinstance(value, dict) and isinstance(old, dict):
            for sub_key, sub_value in value.items():
                if sub_value is None and old.get(sub_key) is not None:
                    value[sub_key] = old[sub_key]
                    stale.append(f"{key}.{sub_key}")
    return stale


async def fetch_and_process() -> None:
    """Run one fetch cycle, waiting if another cycle is already running."""
    async with _fetch_lock:
        await _fetch_and_process()


async def _fetch_and_process() -> None:
    """
    1. Fetch the data from the EPİAŞ APIs.
    2. Write the raw data to data.json.
    3. Calculate the forecast and add it to data.json.
    """
    logger.info("═" * 50)
    logger.info("Scheduler: starting fetch and processing…")

    # 1: fetch the data
    raw_data = await fetch_all_data()
    # If a TGT refresh fails, every request quietly returns None once the old ticket expires.
    # Refresh here and try again instead of waiting for the next 90-minute refresh.
    if not raw_data or not raw_data.get("realtime_consumption"):
        logger.warning("Incomplete data, refreshing the TGT and trying again.")
        await refresh_tgt()
        raw_data = await fetch_all_data()
    # When every request fails, raw_data is not empty but its fields are None.
    # If a required field is still missing, stop without overwriting the good old data.
    missing = [f for f in REQUIRED_FIELDS if not (raw_data or {}).get(f)]
    if missing:
        logger.warning(
            "Required fields are missing (%s), keeping the old data and skipping this cycle.",
            ", ".join(missing),
        )
        return

    # 2: store the raw data
    store = await read_data()
    stale = _keep_previous_values(raw_data, store.get("raw_data"))
    if stale:
        raw_data["stale_fields"] = stale
        logger.warning("Some fields were kept from the previous fetch: %s", ", ".join(stale))
    store["raw_data"] = raw_data
    await write_data(store)

    # 3: calculate the forecast
    prediction = calculate_daily_forecast(raw_data)
    if prediction:
        store["prediction"] = prediction
        await write_data(store)

    # 4: delete cache files of past days that nobody reads any more
    cleanup_old_history(days=3)

    logger.info("Scheduler: cycle finished.")
    logger.info("═" * 50)


def start_scheduler() -> None:
    """
    Start the scheduler.
    - TGT refresh: every AUTH_REFRESH_MINUTES minutes
    - Data fetch:  every FETCH_INTERVAL_MINUTES minutes
    """
    # Job 1: TGT refresh
    scheduler.add_job(
        refresh_tgt,
        trigger=IntervalTrigger(minutes=settings.AUTH_REFRESH_MINUTES),
        id="tgt_refresh",
        name="TGT refresh",
        replace_existing=True,
    )

    # Job 2: data fetch + forecast
    scheduler.add_job(
        fetch_and_process,
        trigger=IntervalTrigger(minutes=settings.FETCH_INTERVAL_MINUTES),
        id="data_fetch",
        name="Data fetch and forecast",
        replace_existing=True,
    )

    scheduler.start()
    logger.info(
        "Scheduler started: TGT refresh every %d min, data fetch every %d min",
        settings.AUTH_REFRESH_MINUTES,
        settings.FETCH_INTERVAL_MINUTES,
    )


def stop_scheduler() -> None:
    """Stop the scheduler cleanly."""
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("Scheduler stopped.")
