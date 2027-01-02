"""
main.py: FastAPI application, lifespan and REST endpoints.

Endpoints:
  GET /api/v1/raw-data/{dataset}  → last fetched raw data set
  GET /api/v1/prediction          → last delta and system direction forecast
"""

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Response
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.auth import refresh_tgt
from app.scheduler import REQUIRED_FIELDS, fetch_and_process, start_scheduler, stop_scheduler
from app.history import FetchLimitReached, load_past_day
from app.storage import is_day_complete, read_data
from app.fetcher import TZ_ISTANBUL
from app.engine import calculate_daily_forecast
from app.schemas import (
    ErrorResponse,
    HealthResponse,
    PredictionResponse,
    RawDatasetResponse,
    WaitingResponse,
)
from datetime import date as calendar_date, datetime

# ──────────────────────────────────────────────
# Logging
# ──────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

logger = logging.getLogger(__name__)


def _missing_required(raw) -> bool:
    return not isinstance(raw, dict) or any(raw.get(field) is None for field in REQUIRED_FIELDS)


def _upstream_error() -> JSONResponse:
    return JSONResponse(
        status_code=502,
        content={"error": "EPİAŞ did not return the data needed for that day."},
        headers=_NO_STORE_HEADERS,
    )


# ──────────────────────────────────────────────
# Lifespan (startup / shutdown)
# ──────────────────────────────────────────────
async def _initial_fetch() -> None:
    """Get the first login ticket (TGT), then run the first fetch cycle."""
    try:
        logger.info("Getting the first TGT…")
        await refresh_tgt()
        logger.info("Running the first fetch cycle…")
        await fetch_and_process()
    except Exception:
        logger.exception("Initial fetch failed; the regular job will try again.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    On startup:
      1. Start the scheduler
      2. Get the first TGT and run the first fetch cycle in the background, so the
         endpoints answer while EPİAŞ is still being fetched
    On shutdown:
      Stop the scheduler.
    """
    logger.info("🚀 Starting the application…")

    start_scheduler()
    initial_fetch = asyncio.create_task(_initial_fetch())

    logger.info("✅ Application ready, endpoints are active.")
    yield

    # Shutdown
    logger.info("Shutting down…")
    initial_fetch.cancel()
    await asyncio.gather(initial_fetch, return_exceptions=True)
    stop_scheduler()
    logger.info("👋 Application stopped.")


# ──────────────────────────────────────────────
# FastAPI application
# ──────────────────────────────────────────────
app = FastAPI(
    title="EPİAŞ Energy Direction Forecast API",
    description=(
        "Follows the supply and demand balance of the Turkish electricity market "
        "and forecasts the energy deficit or surplus."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)


# ──────────────────────────────────────────────
# Stored-data day checks
# ──────────────────────────────────────────────
EARLIEST_DAY = "2015-01-01"  # EPİAŞ was founded in 2015; no market data before then.


def _today_istanbul() -> str:
    return datetime.now(tz=TZ_ISTANBUL).strftime("%Y-%m-%d")


def _is_valid_day(date: str, today: str) -> bool:
    """
    True for a real calendar day in the form YYYY-MM-DD between EARLIEST_DAY and today.
    Other spellings such as 2026-1-5 would be fetched again on every request, because the
    cache does not know them.
    """
    try:
        return calendar_date.fromisoformat(date).isoformat() == date and EARLIEST_DAY <= date <= today
    except ValueError:
        return False


def _forecast_day(prediction: dict) -> str | None:
    """Day of the stored forecast in Istanbul time, or None when it cannot be read."""
    calculated_at = prediction.get("calculated_at")
    if isinstance(calculated_at, str) and calculated_at:
        try:
            moment = datetime.fromisoformat(calculated_at)
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=TZ_ISTANBUL)
            return moment.astimezone(TZ_ISTANBUL).strftime("%Y-%m-%d")
        except ValueError:
            if len(calculated_at) >= 10:
                return calculated_at[:10]
    hours = prediction.get("hourly_predictions")
    if isinstance(hours, list) and hours and isinstance(hours[0], dict):
        hour = hours[0].get("hour")
        if isinstance(hour, str) and len(hour) >= 10:
            return hour[:10]
    return None


def _raw_day(raw: dict) -> str | None:
    """Day of a stored raw-data fetch in Istanbul time, or None when it cannot be read."""
    date_range = raw.get("date_range")
    if isinstance(date_range, dict):
        end = date_range.get("end")
        if isinstance(end, str) and len(end) >= 10:
            return end[:10]
    fetched_at = raw.get("fetched_at")
    if isinstance(fetched_at, str) and fetched_at:
        try:
            moment = datetime.fromisoformat(fetched_at)
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=TZ_ISTANBUL)
            return moment.astimezone(TZ_ISTANBUL).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return None


CACHE_COMPLETE_DAY = "public, max-age=3600"
CACHE_NO_STORE = "no-store"
_NO_STORE_HEADERS = {"Cache-Control": CACHE_NO_STORE}


def _cache_control(date: str | None, raw: dict | None, today: str) -> str:
    """Allow short browser caching only for complete past days."""
    if date and date < today and is_day_complete(date, raw):
        return CACHE_COMPLETE_DAY
    return CACHE_NO_STORE


def _invalid_day_response() -> JSONResponse:
    return JSONResponse(
        status_code=400,
        content={"error": "Date must be in YYYY-MM-DD form and not after today."},
        headers=_NO_STORE_HEADERS,
    )


def _limit_response(limit: FetchLimitReached) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={"error": "Too many past days requested in the last hour. Try again later."},
        headers={**_NO_STORE_HEADERS, "Retry-After": str(limit.retry_after)},
    )


# ──────────────────────────────────────────────
# Endpoints
# ──────────────────────────────────────────────
_RAW_DATASETS = (
    "load_estimation", "realtime_consumption", "realtime_generation",
    "outages", "dpp", "finance",
)


@app.get(
    "/api/v1/raw-data/{dataset}",
    tags=["Data"],
    response_model=RawDatasetResponse | list[Any] | WaitingResponse,
    response_model_exclude_unset=True,
    responses={
        400: {"model": ErrorResponse, "description": "Invalid or future date parameter."},
        404: {"model": ErrorResponse, "description": "Unknown dataset name."},
        500: {"model": ErrorResponse, "description": "Internal error while reading data."},
        502: {"model": ErrorResponse, "description": "Upstream EPİAŞ request failed."},
        503: {
            "model": ErrorResponse,
            "description": "Hourly limit for requesting uncached past days was reached.",
        },
    },
)
async def get_raw_dataset(
    dataset: str,
    response: Response,
    date: str | None = None,
):
    """
    Return one raw data set. fetched_at and date_range are metadata, not datasets.
    ?date=YYYY-MM-DD returns the data of that day (fetched when it is not cached).
    """
    if dataset not in _RAW_DATASETS:
        return JSONResponse(
            status_code=404,
            content={"error": f"Valid datasets: {', '.join(_RAW_DATASETS)}"},
            headers=_NO_STORE_HEADERS,
        )

    try:
        today = _today_istanbul()
        if date and not _is_valid_day(date, today):
            return _invalid_day_response()
        if date and date != today:
            raw = await load_past_day(date)
            if _missing_required(raw):
                return _upstream_error()
        else:
            # Today: read the stored data
            store = await read_data()
            raw = store.get("raw_data")
            stored_day = _raw_day(raw) if isinstance(raw, dict) else None
            if stored_day and stored_day != today:
                logger.info("raw-data request for today, stored data is from %s", stored_day)
                return JSONResponse(
                    status_code=200,
                    content={
                        "status": "waiting",
                        "message": "Today's data has not arrived yet.",
                    },
                    headers=_NO_STORE_HEADERS,
                )
        
        if not raw:
            return JSONResponse(
                status_code=200,
                content={
                    "status": "waiting",
                    "message": "No data has been fetched yet, or none was found.",
                },
                headers=_NO_STORE_HEADERS,
            )
            
        if dataset not in raw:
            return JSONResponse(
                status_code=404,
                content={"error": f"'{dataset}' is not a known data set."},
                headers=_NO_STORE_HEADERS,
            )

        response.headers["Cache-Control"] = _cache_control(date, raw, today)
        return raw[dataset]
    except FetchLimitReached as limit:
        return _limit_response(limit)
    except Exception:
        logger.exception(f"raw-data/{dataset} endpoint failed")
        return JSONResponse(
            status_code=500,
            content={"error": "An error occurred while reading the data."},
            headers=_NO_STORE_HEADERS,
        )


@app.get(
    "/api/v1/prediction",
    tags=["Forecast"],
    response_model=PredictionResponse | WaitingResponse,
    response_model_exclude_unset=True,
    responses={
        400: {"model": ErrorResponse, "description": "Invalid or future date parameter."},
        500: {"model": ErrorResponse, "description": "Internal error while reading forecast."},
        502: {"model": ErrorResponse, "description": "Upstream EPİAŞ request failed."},
        503: {
            "model": ErrorResponse,
            "description": "Hourly limit for requesting uncached past days was reached.",
        },
    },
)
async def get_prediction(
    response: Response,
    date: str | None = None,
):
    """
    Return the last forecast: delta and system direction for every hour.
    ?date=YYYY-MM-DD calculates the forecast of that day.
    """
    try:
        today = _today_istanbul()
        if date and not _is_valid_day(date, today):
            return _invalid_day_response()
        raw = None
        if date and date != today:
            raw = await load_past_day(date)
            if _missing_required(raw):
                return _upstream_error()
            prediction = calculate_daily_forecast(raw, target_date=date)
        else:
            store = await read_data()
            prediction = store.get("prediction")
            stored_day = _forecast_day(prediction) if isinstance(prediction, dict) else None
            if stored_day and stored_day != today:
                logger.info("prediction request for today, stored forecast is from %s", stored_day)
                return JSONResponse(
                    status_code=200,
                    content={
                        "status": "waiting",
                        "message": "Today's forecast has not been prepared yet.",
                    },
                    headers=_NO_STORE_HEADERS,
                )

        if not prediction:
            return JSONResponse(
                status_code=200,
                content={
                    "status": "waiting",
                    "message": "No forecast has been calculated yet, or none was found.",
                },
                headers=_NO_STORE_HEADERS,
            )
        response.headers["Cache-Control"] = _cache_control(date, raw, today)
        return prediction
    except FetchLimitReached as limit:
        return _limit_response(limit)
    except Exception:
        logger.exception("prediction endpoint failed")
        return JSONResponse(
            status_code=500,
            content={"error": "An error occurred while reading the forecast."},
            headers=_NO_STORE_HEADERS,
        )


@app.get("/", tags=["Health"], response_model=HealthResponse)
async def health():
    """Report application health and stored data freshness."""

    store = await read_data()

    raw_data = store.get("raw_data") if isinstance(store, dict) else None

    fetched_at = (
        raw_data.get("fetched_at")
        if isinstance(raw_data, dict)
        else None
    )

    data_age_minutes = None
    data_fresh = False

    if isinstance(fetched_at, str):
        try:
            fetched_datetime = datetime.fromisoformat(fetched_at)

            if fetched_datetime.tzinfo is None:
                fetched_datetime = fetched_datetime.replace(
                    tzinfo=TZ_ISTANBUL
                )

            age_seconds = (
                datetime.now(tz=TZ_ISTANBUL)
                - fetched_datetime.astimezone(TZ_ISTANBUL)
            ).total_seconds()

            data_age_minutes = max(0, int(age_seconds // 60))

            freshness_limit = settings.FETCH_INTERVAL_MINUTES * 3

            data_fresh = (
                0 <= age_seconds <= freshness_limit * 60
            )

        except (ValueError, TypeError, OverflowError):
            pass

    return {
        "status": "ok",
        "service": "EPİAŞ Energy Direction Forecast API",
        "version": "1.0.0",
        "fetched_at": fetched_at,
        "data_age_minutes": data_age_minutes,
        "data_fresh": data_fresh,
    }
