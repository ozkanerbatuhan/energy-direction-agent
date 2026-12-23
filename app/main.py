"""
main.py: FastAPI application, lifespan and REST endpoints.

Endpoints:
  GET /api/v1/raw-data/{dataset}  → last fetched raw data set
  GET /api/v1/prediction          → last delta and system direction forecast
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from app.auth import refresh_tgt
from app.scheduler import fetch_and_process, start_scheduler, stop_scheduler
from app.storage import read_data, read_history_cache, write_history_cache
from app.fetcher import fetch_all_data, TZ_ISTANBUL
from app.engine import calculate_daily_forecast
from datetime import datetime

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
# Endpoints
# ──────────────────────────────────────────────
@app.get("/api/v1/raw-data/{dataset}", tags=["Data"])
async def get_raw_dataset(dataset: str, date: str | None = None, refresh: bool = False):
    """
    Return one raw data set, for example 'load_estimation' or 'finance'.
    ?date=YYYY-MM-DD returns the data of that day (fetched when it is not cached).
    ?refresh=true ignores the cache.
    """
    try:
        if date and date != datetime.now(tz=TZ_ISTANBUL).strftime("%Y-%m-%d"):
            # A past day: look in the cache first
            logger.info(f"raw-data request for a past day: {date} (refresh: {refresh})")
            
            raw = None
            if not refresh:
                raw = await read_history_cache(date)
            
            if not raw:
                # Not cached: fetch it from the API and store it
                logger.info(f"Fetching fresh data for {date}...")
                raw = await fetch_all_data(target_date=date)
                await write_history_cache(date, raw)
        else:
            # Today: read the stored data
            store = await read_data()
            raw = store.get("raw_data")
        
        if not raw:
            return JSONResponse(
                status_code=200,
                content={
                    "status": "waiting",
                    "message": "Henüz veri çekilmedi veya bulunamadı.",
                },
            )
            
        if dataset not in raw:
            return JSONResponse(
                status_code=404,
                content={"error": f"'{dataset}' adında bir veri seti bulunamadı."}
            )
            
        return raw[dataset]
    except Exception:
        logger.exception(f"raw-data/{dataset} endpoint failed")
        return JSONResponse(
            status_code=500,
            content={"error": "Veri okunurken bir hata oluştu."},
        )


@app.get("/api/v1/prediction", tags=["Forecast"])
async def get_prediction(date: str | None = None, refresh: bool = False):
    """
    Return the last forecast: delta and system direction for every hour.
    ?date=YYYY-MM-DD calculates the forecast of that day.
    ?refresh=true fetches the data again.
    """
    try:
        if date and date != datetime.now(tz=TZ_ISTANBUL).strftime("%Y-%m-%d"):
            # A past day: look in the cache first, then calculate
            logger.info(f"prediction request for a past day: {date} (refresh: {refresh})")
            
            raw = None
            if not refresh:
                raw = await read_history_cache(date)
            
            if not raw:
                logger.info(f"Fetching fresh forecast data for {date}...")
                raw = await fetch_all_data(target_date=date)
                await write_history_cache(date, raw)

            if not raw:
                return JSONResponse(status_code=404, content={"error": "Bu tarih için ham veri bulunamadı."})
            prediction = calculate_daily_forecast(raw, target_date=date)
        else:
            store = await read_data()
            prediction = store.get("prediction")

        if not prediction:
            return JSONResponse(
                status_code=200,
                content={
                    "status": "waiting",
                    "message": "Henüz tahmin hesaplanmadı veya bulunamadı.",
                },
            )
        return prediction
    except Exception:
        logger.exception("prediction endpoint failed")
        return JSONResponse(
            status_code=500,
            content={"error": "Tahmin okunurken bir hata oluştu."},
        )


@app.get("/", tags=["Health"])
async def health():
    """Simple health check."""
    return {
        "status": "ok",
        "service": "EPİAŞ Energy Direction Forecast API",
        "version": "1.0.0",
    }
