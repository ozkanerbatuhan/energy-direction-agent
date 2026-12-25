"""
storage.py: reads and writes the data.json file.

• Returns an empty dict when the file is missing or broken.
• Writes atomically (temporary file first, then rename).
"""

import json
import logging
import os
import time
from pathlib import Path

from app import config
from app.config import settings

logger = logging.getLogger(__name__)

# Increase when the cache format changes; files of an older version are not read (e.g. 3-day window, old PTF).
# 3: days cached without yal / load_estimation / dpp / k_ptf / smf are no longer trusted.
HISTORY_SCHEMA = 3

# Data sets that must be present before a past day may be cached: the model inputs plus `yal`
# (the real net value). A day cached without them would look like 24 hours of forecast forever.
_REQUIRED_DATASETS = (
    ("realtime_generation",),
    ("realtime_consumption",),
    ("load_estimation",),
    ("dpp",),
    ("finance", "yal"),
    ("finance", "k_ptf"),
    ("finance", "smf"),
)


def _missing_datasets(raw_data: dict) -> list[str]:
    """Names of required data sets that are missing or empty, e.g. 'finance.yal'.

    EPİAŞ can also answer with an empty list ({"items": []}); that counts as missing.
    """
    missing = []
    for path in _REQUIRED_DATASETS:
        value = raw_data
        for key in path:
            value = value.get(key) if isinstance(value, dict) else None
        if isinstance(value, dict) and "items" in value:
            value = value["items"]
        if not value:
            missing.append(".".join(path))
    return missing


def _data_path() -> Path:
    """Path of data.json."""
    return Path(settings.DATA_FILE)


async def read_data() -> dict:
    """
    Read data.json and return it as a dict.
    Returns an empty dict when the file is missing or cannot be parsed.
    """
    path = _data_path()
    if not path.exists():
        logger.info("data.json does not exist yet, returning an empty dict.")
        return {}

    try:
        text = path.read_text(encoding="utf-8")
        data = json.loads(text)
        return data
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Could not read data.json: %s. Returning an empty dict.", exc)
        return {}


async def write_data(data: dict) -> None:
    """
    Write the dict to data.json.
    Atomic: writes a .tmp file first, then renames it.
    """
    path = _data_path()
    tmp_path = path.with_suffix(".json.tmp")

    try:
        tmp_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp_path.replace(path)
        logger.info("data.json updated.")
    except OSError:
        logger.exception("Could not write data.json.")

def _history_dir() -> Path:
    """Folder for the data of past days."""
    path = config.BASE_DIR / "data" / "history"
    path.mkdir(parents=True, exist_ok=True)
    return path

def _history_path(date_str: str) -> Path:
    return _history_dir() / f"history_{date_str}.json"

async def read_history_cache(date_str: str) -> dict | None:
    """
    Read the cache file of the given day.
    A valid record refreshes the file time; its content does not change.
    """
    path = _history_path(date_str)
    if not path.exists():
        return None

    try:
        text = path.read_text(encoding="utf-8")
        wrapper = json.loads(text)
        if not isinstance(wrapper, dict) or wrapper.get("schema") != HISTORY_SCHEMA:
            return None
        payload = wrapper.get("payload")
        if payload is None:
            return None
    except (json.JSONDecodeError, UnicodeDecodeError, OSError) as exc:
        logger.warning(f"Could not read the history cache ({date_str}): {exc}")
        return None

    try:
        os.utime(path)
    except OSError as exc:
        logger.warning("Could not refresh the cache file time (%s): %s", date_str, exc)
    return payload

def _incomplete_reason(date_str: str, raw_data: dict) -> tuple[int, str] | None:
    """Return (log_level, message) when raw_data is not a complete day, else None."""
    # Simple guard: empty realtime generation or consumption can mean an outage or a 429 answer
    if not raw_data.get("realtime_generation") or not raw_data.get("realtime_consumption"):
        return (logging.WARNING, f"Incomplete data for {date_str} (possibly HTTP 429), not caching.")

    # EPİAŞ publishes balancing data hours later. A day cached before it is complete would stay
    # incomplete forever (every read refreshes the file time, so it is never deleted).
    directions = ((raw_data.get("finance") or {}).get("system_direction") or {}).get("items") or []
    published = {i.get("date", "")[:13] for i in directions
                 if i.get("systemDirection") and i.get("date", "").startswith(date_str)}
    if len(published) < 24:
        return (
            logging.INFO,
            f"{date_str} is not complete yet ({len(published)}/24 hours with a direction), not caching.",
        )

    missing = _missing_datasets(raw_data)
    if missing:
        return (
            logging.WARNING,
            f"{date_str}: missing data sets ({', '.join(missing)}), not caching.",
        )

    return None


def is_day_complete(date_str: str, raw_data: dict | None) -> bool:
    """Return True when raw_data has every dataset and all 24 direction hours for date_str."""
    return isinstance(raw_data, dict) and _incomplete_reason(date_str, raw_data) is None


async def write_history_cache(date_str: str, raw_data: dict) -> None:
    """
    Write the API response of the given day to the cache.
    Incomplete or empty data is not cached.
    """
    reason = _incomplete_reason(date_str, raw_data)
    if reason is not None:
        level, message = reason
        logger.log(level, message)
        return

    path = _history_path(date_str)
    wrapper = {
        "schema": HISTORY_SCHEMA,
        "payload": raw_data
    }
    
    tmp_path = path.with_suffix(".json.tmp")
    try:
        tmp_path.write_text(
            json.dumps(wrapper, ensure_ascii=False),
            encoding="utf-8",
        )
        tmp_path.replace(path)
        logger.info(f"API response for {date_str} cached.")
    except OSError:
        logger.exception(f"Could not write the cache for {date_str}.")

def cleanup_old_history(days: int = 3) -> None:
    """
    Delete files whose last read or write is older than the given number of days.
    """
    history_dir = _history_dir()
    cutoff_time = time.time() - (days * 86400)
    
    deleted_count = 0
    for file_path in history_dir.glob("history_*.json"):
        try:
            if file_path.stat().st_mtime < cutoff_time:
                file_path.unlink()
                deleted_count += 1
        except FileNotFoundError:
            continue
        except OSError as exc:
            logger.warning("Could not clean the cache (%s): %s", file_path, exc)
                
    if deleted_count > 0:
        logger.info(f"Deleted {deleted_count} old cache files.")
