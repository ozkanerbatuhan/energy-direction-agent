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

from app.auth import get_current_tgt, renew_rejected_tgt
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

# How many data sets fetch_all_data requests at the same time. Enough to hide
# most of the waiting, few enough not to flood EPİAŞ.
MAX_CONCURRENT_REQUESTS = 4

# One pool for the module, so requests reuse connections instead of paying
# for a new TLS handshake each time. maxsize is per host: all requests go to
# the same host, so it has to cover the concurrent ones.
_http = urllib3.PoolManager(cert_reqs="CERT_REQUIRED", maxsize=MAX_CONCURRENT_REQUESTS)

# Returned by _post_sync when EPİAŞ refuses the TGT (HTTP 401). Waiting does
# not help; fetch_all_data logs in again and repeats the request.
TGT_REJECTED = object()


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


def _post_sync(url: str, body: dict, tgt: str) -> dict | object | None:
    """
    Send a synchronous POST request to the EPİAŞ API with urllib3.
    Retries on connection errors and on retryable HTTP statuses (429, 5xx).
    Returns TGT_REJECTED, without retrying, when EPİAŞ refuses the TGT.
    """
    headers = {
        "Content-Type": "application/json",
        "TGT": tgt,
    }

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            res = _http.request(
                method="POST",
                url=url,
                body=json.dumps(body),
                headers=headers,
                timeout=60.0,
            )

            if res.status in (200, 201):
                return json.loads(res.data.decode("utf-8"))

            if res.status == 401:
                # Neither the ticket nor the response body goes into the log.
                logger.warning("EPİAŞ refused the TGT (HTTP 401): %s", url)
                return TGT_REJECTED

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


async def _post(url: str, body: dict, tgt: str) -> dict | object | None:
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

    requests = {
        "load_estimation": (EPIAS_LOAD_ESTIMATION_PATH, date_body),
        "realtime_consumption": (EPIAS_REALTIME_CONSUMPTION_PATH, date_body),
        "realtime_generation": (EPIAS_REALTIME_GENERATION_PATH, date_body),
        "dpp": (EPIAS_DPP_PATH, dpp_body),
        "planned_outage": (EPIAS_PLANNED_OUTAGE_PATH, period_body),
        "unplanned_outage": (EPIAS_UNPLANNED_OUTAGE_PATH, period_body),
        "k_ptf": (EPIAS_KPTF_PATH, date_body),
        "smf": (EPIAS_SMF_PATH, date_body),
        "yat": (EPIAS_YAT_PATH, date_body),
        "yal": (EPIAS_YAL_PATH, date_body),
        "system_direction": (EPIAS_SYSTEM_DIRECTION_PATH, date_body),
    }

    semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)

    async def fetch_one(path, body, ticket):
        async with semaphore:
            return await _post(f"{EPIAS_BASE_URL}{path}", body, ticket)

    async def fetch_many(names, ticket):
        # One failed request must not cancel the others: _post_sync already
        # returns None on failure, and return_exceptions covers the rest.
        results = await asyncio.gather(
            *(fetch_one(*requests[name], ticket) for name in names),
            return_exceptions=True,
        )
        return dict(zip(names, results))

    data = await fetch_many(list(requests), tgt)

    # EPİAŞ can refuse the TGT before the scheduler refreshes it. Log in once
    # and repeat only the refused requests; if the login fails, don't repeat.
    rejected = [name for name, result in data.items() if result is TGT_REJECTED]
    if rejected:
        new_tgt = await renew_rejected_tgt(tgt)
        if new_tgt is None:
            logger.error("EPİAŞ refused the TGT and logging in again failed.")
        else:
            logger.info("Logged in again; repeating %d refused request(s).", len(rejected))
            data.update(await fetch_many(rejected, new_tgt))

    for name in requests:
        result = data[name]
        if isinstance(result, Exception):
            logger.warning("Fetching %s failed: %s", name, result)
            result = None
        elif result is TGT_REJECTED:
            result = None
        data[name] = result
        logger.info("%s: %s", name, "OK" if result else "FAILED")

    now_str = datetime.now(tz=TZ_ISTANBUL).isoformat()

    return {
        "load_estimation": data["load_estimation"],
        "realtime_consumption": data["realtime_consumption"],
        "realtime_generation": data["realtime_generation"],
        "outages": {
            "planned": data["planned_outage"],
            "unplanned": data["unplanned_outage"],
        },
        "dpp": data["dpp"],
        "finance": {
            "k_ptf": data["k_ptf"],
            "smf": data["smf"],
            "yat": data["yat"],
            "yal": data["yal"],
            "system_direction": data["system_direction"],
        },
        "fetched_at": now_str,
        "date_range": {"start": start_date, "end": end_date},
    }

# Serialises EPİAŞ fetches: the startup/hourly cycle and past-day loads
# share it, so a past-day request waits for an in-flight fetch (and its
# first login) instead of starting a second one.
fetch_lock = asyncio.Lock()




