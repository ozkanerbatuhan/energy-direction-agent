"""
storage.py — data.json dosyası üzerinde okuma/yazma işlemleri.

• Dosya yoksa veya bozuksa güvenli bir şekilde boş dict döndürür.
• Yazma işleminde atomik güncelleme yapar (önce temp, sonra rename).
"""

import json
import logging
import os
import time
from pathlib import Path

from app.config import settings

logger = logging.getLogger(__name__)

# Önbellek biçimi değişince artır; eski sürümdeki dosyalar okunmaz (ör. 3 günlük pencere, eski K.PTF).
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
    """data.json yolunu Path nesnesi olarak döndürür."""
    return Path(settings.DATA_FILE)


async def read_data() -> dict:
    """
    data.json dosyasını okur ve dict olarak döndürür.
    Dosya yoksa veya parse edilemezse boş dict döndürür.
    """
    path = _data_path()
    if not path.exists():
        logger.info("data.json henüz oluşturulmamış — boş dict dönülüyor.")
        return {}

    try:
        text = path.read_text(encoding="utf-8")
        data = json.loads(text)
        return data
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("data.json okunamadı: %s — boş dict dönülüyor.", exc)
        return {}


async def write_data(data: dict) -> None:
    """
    data dict'ini data.json dosyasına yazar.
    Atomik yazma: önce .tmp dosyasına yazar, sonra rename eder.
    """
    path = _data_path()
    tmp_path = path.with_suffix(".json.tmp")

    try:
        tmp_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp_path.replace(path)
        logger.info("data.json güncellendi.")
    except OSError:
        logger.exception("data.json yazılamadı.")

def _history_dir() -> Path:
    """Geçmiş verilerin kaydedileceği dizini döndürür."""
    path = Path("data/history")
    path.mkdir(parents=True, exist_ok=True)
    return path

def _history_path(date_str: str) -> Path:
    return _history_dir() / f"history_{date_str}.json"

async def read_history_cache(date_str: str) -> dict | None:
    """
    Belirtilen güne ait önbellek dosyasını okur.
    Geçerli bir kayıt varsa içeriğini değiştirmeden dosya zamanını yeniler.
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
        logger.warning(f"Geçmiş önbellek ({date_str}) okunamadı: {exc}")
        return None

    try:
        os.utime(path)
    except OSError as exc:
        logger.warning("Önbellek zamanı güncellenemedi (%s): %s", date_str, exc)
    return payload

async def write_history_cache(date_str: str, raw_data: dict) -> None:
    """
    Belirtilen güne ait API yanıtını önbelleğe yazar. (Hatalı/boş verileri filtrele)
    Eğer çekilen veriler boş değilse kaydeder.
    """
    # Basit güvenlik filtresi: eğer RT Generation veya RT Consumption boşsa arıza veya 429 oluşmuş olabilir!
    if not raw_data.get("realtime_generation") or not raw_data.get("realtime_consumption"):
        logger.warning(f"{date_str} için veriler eksik (Muhtemel 429 hatası) — Önbelleğe alınmıyor.")
        return

    # EPİAŞ dengeleme verisini saatler sonra yayınlıyor; gün tamamlanmadan önbelleğe alınırsa
    # eksik hâli kalıcı olur (her okuma dosya zamanını yenilediği için hiç silinmez).
    directions = ((raw_data.get("finance") or {}).get("system_direction") or {}).get("items") or []
    published = {i.get("date", "")[:13] for i in directions
                 if i.get("systemDirection") and i.get("date", "").startswith(date_str)}
    if len(published) < 24:
        logger.info(f"{date_str} henüz tamamlanmadı ({len(published)}/24 saat yön) — önbelleğe alınmıyor.")
        return

    missing = _missing_datasets(raw_data)
    if missing:
        logger.warning(f"{date_str}: missing data sets ({', '.join(missing)}) — not caching.")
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
        logger.info(f"{date_str} için API uç noktası önbelleğe alındı.")
    except OSError:
        logger.exception(f"{date_str} önbelleğe yazılamadı.")

def cleanup_old_history(days: int = 3) -> None:
    """
    Son okuma veya yazma zamanı belirtilen süreden eski olan dosyaları siler.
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
            logger.warning("Önbellek temizlenemedi (%s): %s", file_path, exc)
                
    if deleted_count > 0:
        logger.info(f"{deleted_count} adet eski önbellek dosyası temizlendi.")
