"""
config.py: application settings and constants.

Reads EPIAS_USERNAME / EPIAS_PASSWORD from the .env file.
All EPİAŞ API endpoints are defined here in one place.
"""

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

# ──────────────────────────────────────────────
# Project root (the parent of the app/ folder)
# ──────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Settings read from environment variables."""

    # EPİAŞ credentials
    EPIAS_USERNAME: str = ""
    EPIAS_PASSWORD: str = ""

    # Local JSON database
    DATA_FILE: str = str(BASE_DIR / "data.json")

    # Scheduler intervals (minutes)
    AUTH_REFRESH_MINUTES: int = 90      # login ticket (TGT) refresh
    FETCH_INTERVAL_MINUTES: int = 15    # data fetch

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
    )


# Single settings object, imported by every module
settings = Settings()

# ──────────────────────────────────────────────
# EPİAŞ API endpoints (v2, electricity-service)
# ──────────────────────────────────────────────
EPIAS_BASE_URL = "https://seffaflik.epias.com.tr"
EPIAS_AUTH_URL = "https://giris.epias.com.tr/cas/v1/tickets"

# Load Estimation Plan (LEP)
EPIAS_LOAD_ESTIMATION_PATH = "/electricity-service/v1/consumption/data/load-estimation-plan"

# Realtime Consumption
EPIAS_REALTIME_CONSUMPTION_PATH = "/electricity-service/v1/consumption/data/realtime-consumption"

# Realtime Generation
EPIAS_REALTIME_GENERATION_PATH = "/electricity-service/v1/generation/data/realtime-generation"

# Day-ahead production plan (DPP, KGÜP in Turkish)
EPIAS_DPP_PATH = "/electricity-service/v1/generation/data/dpp"

# Outages, planned and unplanned
EPIAS_PLANNED_OUTAGE_PATH = "/electricity-service/v1/consumption/data/planned-power-outage-info"
EPIAS_UNPLANNED_OUTAGE_PATH = "/electricity-service/v1/consumption/data/unplanned-power-outage-info"

# Day-ahead market clearing price (PTF). interim-mcp returns only the startDate day;
# mcp supports a date range, and the price of the next day is published a day ahead.
EPIAS_KPTF_PATH = "/electricity-service/v1/markets/dam/data/mcp"

# System marginal price (SMF)
EPIAS_SMF_PATH = "/electricity-service/v1/markets/bpm/data/system-marginal-price"

# Down-regulation orders (YAT)
EPIAS_YAT_PATH = "/electricity-service/v1/markets/bpm/data/order-summary-down"

# Up-regulation orders (YAL)
EPIAS_YAL_PATH = "/electricity-service/v1/markets/bpm/data/order-summary-up"

# System direction
EPIAS_SYSTEM_DIRECTION_PATH = "/electricity-service/v1/markets/bpm/data/system-direction"
