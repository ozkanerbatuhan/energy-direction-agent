"""
fetcher.py: fetches data from the EPİAŞ Transparency Platform.

Data sets:
  1. Load Estimation Plan (LEP)
  2. Realtime Consumption
  3. Realtime Generation
  4. Day-ahead production plan (DPP, KGÜP in Turkish)
  5. Outages (planned + unplanned)
  6. Prices and balancing (PTF, SMF, YAT, YAL, system direction)

Uses urllib3, like eptr2: httpx failed with "Server disconnected" against EPİAŞ.
"""

import asyncio
import json
import logging
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import urllib3

from app.auth import get_current_tgt
from app.config import (
    EPIAS_BASE_URL,
    EPIAS_LOAD_ESTIMATION_PATH,
    EPIAS_PLANNED_OUTAGE_PATH,
    EPIAS_REALTIME_CONSUMPTION_PATH,
    EPIAS_REALTIME_GENERATION_PATH,
    EPIAS_UNPLANNED_OUTAGE_PATH,
    EPIAS_DPP_PATH,
    EPIAS_KPTF_PATH,
    EPIAS_SMF_PATH,
    EPIAS_YAT_PATH,
    EPIAS_YAL_PATH,
    EPIAS_SYSTEM_DIRECTION_PATH,
)

logger = logging.getLogger(__name__)

# Time zone of Turkey
TZ_ISTANBUL = ZoneInfo("Europe/Istanbul")

# Retry settings
MAX_RETRIES = 3
RETRY_BACKOFF = 2  # seconds
RETRY_STATUSES = (408, 429, 500, 502, 503, 504)
MAX_RETRY_WAIT = 30  # seconds, also caps a Retry-After header


def _fetch_range(target_date: str = None) -> tuple[str, str]:
    """
    Start and end of the range to fetch, from (target_date - 10 days) to target_date,
    in the T00:00:00+03:00 format that EPİAŞ expects.
    """
    if target_date:
        now = datetime.strptime(target_date, "%Y-%m-%d").replace(tzinfo=TZ_ISTANBUL)
    else:
        now = datetime.now(tz=TZ_ISTANBUL)
        
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    past_start = day_start - timedelta(days=10)  # model: 8 days for net7 + 168 h window + delay
    
    fmt = "%Y-%m-%dT%H:%M:%S%z"
    start_raw = past_start.strftime(fmt)
    end_raw = day_start.strftime(fmt)
    
    # +0300 → +03:00
    start_str = start_raw[:-2] + ":" + start_raw[-2:]
    end_str = end_raw[:-2] + ":" + end_raw[-2:]
    return start_str, end_str


def _today_period(target_date: str = None) -> str:
    """
    The given day, or today, in the EPİAŞ period format.
    Same as eptr2: YYYY-MM-DDT00:00:00+03:00
    """
    if target_date:
        now = datetime.strptime(target_date, "%Y-%m-%d").replace(tzinfo=TZ_ISTANBUL)
    else:
        now = datetime.now(tz=TZ_ISTANBUL)
        
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    fmt = "%Y-%m-%dT%H:%M:%S%z"
    raw = day_start.strftime(fmt)
    return raw[:-2] + ":" + raw[-2:]


def _retry_wait(headers, attempt: int) -> float:
    """Seconds to wait before the next attempt, honouring Retry-After."""
    retry_after = headers.get("Retry-After") if headers else None
    if retry_after is not None:
        try:
            wait = float(retry_after)
        except ValueError:
            try:
                when = parsedate_to_datetime(retry_after)
            except (TypeError, ValueError):
                when = None
            if when is not None:
                if when.tzinfo is None:
                    when = when.replace(tzinfo=timezone.utc)
                wait = (when - datetime.now(timezone.utc)).total_seconds()
            else:
                wait = RETRY_BACKOFF * attempt
        return min(max(wait, 0.0), MAX_RETRY_WAIT)
    return RETRY_BACKOFF * attempt


def _post_sync(url: str, body: dict, tgt: str) -> dict | None:
    """
    Send a synchronous POST request to the EPİAŞ API with urllib3.
    Retries on connection errors and on retryable HTTP statuses (429, 5xx).
    """
    http = urllib3.PoolManager(cert_reqs="CERT_REQUIRED")
    headers = {
        "Content-Type": "application/json",
        "TGT": tgt,
    }

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            res = http.request(
                method="POST",
                url=url,
                body=json.dumps(body),
                headers=headers,
                timeout=60.0,
            )

            if res.status in (200, 201):
                return json.loads(res.data.decode("utf-8"))

            # Log the error; retryable statuses are tried again below
            err_text = res.data.decode("utf-8", errors="replace")[:500]
            logger.warning(
                "API error response (HTTP %d): %s: %s",
                res.status, url, err_text,
            )
            if res.status in RETRY_STATUSES and attempt < MAX_RETRIES:
                wait = _retry_wait(res.headers, attempt)
                logger.info("Retrying (%d/%d) in %g s…", attempt, MAX_RETRIES, wait)
                time.sleep(wait)
                continue
            return None

        except Exception as exc:
            wait = RETRY_BACKOFF * attempt
            logger.warning(
                "API connection error (attempt %d/%d): %s: %s. Next attempt in %d s…",
                attempt, MAX_RETRIES, url, exc, wait,
            )
            if attempt < MAX_RETRIES:
                time.sleep(wait)

    logger.error("API request failed after %d attempts: %s", MAX_RETRIES, url)
    return None


async def _post(url: str, body: dict, tgt: str) -> dict | None:
    """Run the synchronous _post_sync without blocking the event loop."""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _post_sync, url, body, tgt)


async def fetch_all_data(target_date: str = None) -> dict:
    """
    Fetch every data set for today or for the given day.

    Returns:
        {
            "load_estimation": {...} | None,
            "realtime_consumption": {...} | None,
            "realtime_generation": {...} | None,
            "outages": {"planned": ..., "unplanned": ...} | None,
            "fetched_at": "ISO timestamp",
            "date_range": {"start": "...", "end": "..."},
        }
    """
    tgt = await get_current_tgt()
    if not tgt:
        logger.error("No TGT available, cannot fetch data.")
        return {}

    start_date, end_date = _fetch_range(target_date)
    period = _today_period(target_date)
    date_body = {"startDate": start_date, "endDate": end_date}
    dpp_body = {"startDate": start_date, "endDate": end_date, "region": "TR1"}
    period_body = {"period": period}

    logger.info("Fetching data for %s", period)

    # 1: load estimation plan
    load_est = await _post(
        f"{EPIAS_BASE_URL}{EPIAS_LOAD_ESTIMATION_PATH}",
        date_body,
        tgt,
    )
    logger.info("Load estimation plan: %s", "OK" if load_est else "FAILED")

    # 2: realtime consumption
    rt_consumption = await _post(
        f"{EPIAS_BASE_URL}{EPIAS_REALTIME_CONSUMPTION_PATH}",
        date_body,
        tgt,
    )
    logger.info("Realtime consumption: %s", "OK" if rt_consumption else "FAILED")

    # 3: realtime generation
    rt_generation = await _post(
        f"{EPIAS_BASE_URL}{EPIAS_REALTIME_GENERATION_PATH}",
        date_body,
        tgt,
    )
    logger.info("Realtime generation: %s", "OK" if rt_generation else "FAILED")

    # 4: day-ahead production plan (DPP)
    dpp = await _post(
        f"{EPIAS_BASE_URL}{EPIAS_DPP_PATH}",
        dpp_body,
        tgt,
    )
    logger.info("Production plan (DPP): %s", "OK" if dpp else "FAILED")

    # 5: outages (planned + unplanned)
    planned_outage = await _post(
        f"{EPIAS_BASE_URL}{EPIAS_PLANNED_OUTAGE_PATH}",
        period_body,
        tgt,
    )
    unplanned_outage = await _post(
        f"{EPIAS_BASE_URL}{EPIAS_UNPLANNED_OUTAGE_PATH}",
        period_body,
        tgt,
    )
    logger.info(
        "Outages: planned %s, unplanned %s",
        "OK" if planned_outage else "FAILED",
        "OK" if unplanned_outage else "FAILED",
    )

    # 6: prices and balancing
    k_ptf = await _post(f"{EPIAS_BASE_URL}{EPIAS_KPTF_PATH}", date_body, tgt)
    smf = await _post(f"{EPIAS_BASE_URL}{EPIAS_SMF_PATH}", date_body, tgt)
    yat = await _post(f"{EPIAS_BASE_URL}{EPIAS_YAT_PATH}", date_body, tgt)
    yal = await _post(f"{EPIAS_BASE_URL}{EPIAS_YAL_PATH}", date_body, tgt)
    sys_dir = await _post(f"{EPIAS_BASE_URL}{EPIAS_SYSTEM_DIRECTION_PATH}", date_body, tgt)
    logger.info("Prices and balancing (PTF / SMF / YAT / YAL / direction) fetched.")

    now_str = datetime.now(tz=TZ_ISTANBUL).isoformat()

    return {
        "load_estimation": load_est,
        "realtime_consumption": rt_consumption,
        "realtime_generation": rt_generation,
        "outages": {
            "planned": planned_outage,
            "unplanned": unplanned_outage,
        },
        "dpp": dpp,
        "finance": {
            "k_ptf": k_ptf,
            "smf": smf,
            "yat": yat,
            "yal": yal,
            "system_direction": sys_dir
        },
        "fetched_at": now_str,
        "date_range": {"start": start_date, "end": end_date},
    }

# Serialises EPİAŞ fetches: the startup/hourly cycle and past-day loads
# share it, so a past-day request waits for an in-flight fetch (and its
# first login) instead of starting a second one.
fetch_lock = asyncio.Lock()




