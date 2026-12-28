"""
main.py: FastAPI application, lifespan and REST endpoints.

Endpoints:
  GET /api/v1/raw-data/{dataset}  → last fetched raw data set
  GET /api/v1/prediction          → last delta and system direction forecast
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from app.auth import refresh_tgt
from app.scheduler import fetch_and_process, start_scheduler, stop_scheduler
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


# ──────────────────────────────────────────────
# Lifespan (startup / shutdown)
# ──────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    On startup:
      1. Get the first login ticket (TGT); awaited, because no data can be fetched without it
      2. Start the scheduler
      3. Run the first fetch cycle
    On shutdown:
      Stop the scheduler.
    """
    logger.info("🚀 Starting the application…")

    # 1: get the first TGT (wait until the ticket is ready)
    logger.info("Getting the first TGT…")
    await refresh_tgt()

    # 2: start the scheduler
    start_scheduler()

    # 3: run the first fetch cycle right away
    logger.info("Running the first fetch cycle…")
    await fetch_and_process()

    logger.info("✅ Application ready, endpoints are active.")
    yield

    # Shutdown
    logger.info("Shutting down…")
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
def _today_istanbul() -> str:
    return datetime.now(tz=TZ_ISTANBUL).strftime("%Y-%m-%d")


def _is_valid_day(date: str, today: str) -> bool:
    """
    True for a real calendar day in the form YYYY-MM-DD that is not after today.
    Other spellings such as 2026-1-5 would be fetched again on every request, because the
    cache does not know them.
    """
    try:
        return calendar_date.fromisoformat(date).isoformat() == date and date <= today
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
@app.get(
    "/api/v1/raw-data/{dataset}",
    tags=["Data"],
    response_model=RawDatasetResponse | WaitingResponse,
    response_model_exclude_unset=True,
    responses={
        400: {"model": ErrorResponse, "description": "Invalid or future date parameter."},
        404: {"model": ErrorResponse, "description": "Unknown dataset name."},
        500: {"model": ErrorResponse, "description": "Internal error while reading data."},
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
    Return one raw data set, for example 'load_estimation' or 'finance'.
    ?date=YYYY-MM-DD returns the data of that day (fetched when it is not cached).
    """
    try:
        today = _today_istanbul()
        if date and not _is_valid_day(date, today):
            return _invalid_day_response()
        if date and date != today:
            raw = await load_past_day(date)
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
        404: {"model": ErrorResponse, "description": "No raw data found for the requested date."},
        500: {"model": ErrorResponse, "description": "Internal error while reading forecast."},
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
            if not raw:
                return JSONResponse(
                    status_code=404,
                    content={"error": "No raw data found for this date."},
                    headers=_NO_STORE_HEADERS,
                )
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
    """Simple health check."""
    return {
        "status": "ok",
        "service": "EPİAŞ Energy Direction Forecast API",
        "version": "1.0.0",
    }
