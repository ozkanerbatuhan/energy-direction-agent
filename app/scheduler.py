"""
scheduler.py — APScheduler ile arka plan görevleri.

İki periyodik görev tanımlar:
  1. TGT yenileme  → her 90 dakikada bir
  2. Veri çekme + Delta hesaplama → her 15 dakikada bir
"""

import asyncio
import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.auth import refresh_tgt
from app.config import settings
from app.engine import calculate_daily_forecast
from app.fetcher import fetch_all_data
from app.storage import read_data, write_data, cleanup_old_history

logger = logging.getLogger(__name__)

# Modül seviyesinde scheduler nesnesi
scheduler = AsyncIOScheduler()

# Alanlar olmadan tahmin anlamsız; bunlar eksikse eski veri korunur.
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
    """
    1. EPİAŞ API'lerinden veri çeker.
    2. Ham veriyi data.json'a yazar.
    3. Delta hesaplar ve sonucu data.json'a ekler.
    """
    logger.info("═" * 50)
    logger.info("Zamanlayıcı: Veri çekme ve işleme başlatılıyor…")

    # 1 — Veri çek
    raw_data = await fetch_all_data()
    # TGT yenilemesi başarısız olursa eski bilet süresi dolunca tüm istekler sessizce None döner;
    # bir sonraki 90 dk'lık yenilemeyi beklemeden burada yenileyip tekrar dene.
    if not raw_data or not raw_data.get("realtime_consumption"):
        logger.warning("Veri eksik geldi — TGT yenilenip tekrar deneniyor.")
        await refresh_tgt()
        raw_data = await fetch_all_data()
    # Tüm istekler hata dönerse raw_data boş değildir, alanları None'dır;
    # zorunlu alan hâlâ eksikse eski iyi veriyi ezmeden çık.
    missing = [f for f in REQUIRED_FIELDS if not (raw_data or {}).get(f)]
    if missing:
        logger.warning(
            "Zorunlu alanlar eksik (%s) — eski veri korunuyor, işlem atlanıyor.",
            ", ".join(missing),
        )
        return

    # 2 — Ham veriyi kaydet
    store = await read_data()
    stale = _keep_previous_values(raw_data, store.get("raw_data"))
    if stale:
        raw_data["stale_fields"] = stale
        logger.warning("Bazı alanlar önceki çekimden korundu: %s", ", ".join(stale))
    store["raw_data"] = raw_data
    await write_data(store)

    # 3 — Delta hesapla
    prediction = calculate_daily_forecast(raw_data)
    if prediction:
        store["prediction"] = prediction
        await write_data(store)

    # 4 — Eski önbellekleri sil
    # Zamanlayıcı her çalıştığında, kullanılmayan eski history dosyalarını temizler
    cleanup_old_history(days=3)

    logger.info("Zamanlayıcı: Döngü tamamlandı.")
    logger.info("═" * 50)


def start_scheduler() -> None:
    """
    Zamanlayıcıyı başlatır.
    - TGT yenileme: her AUTH_REFRESH_MINUTES dakikada bir
    - Veri çekme:   her FETCH_INTERVAL_MINUTES dakikada bir
    """
    # Görev 1 — TGT Yenileme
    scheduler.add_job(
        refresh_tgt,
        trigger=IntervalTrigger(minutes=settings.AUTH_REFRESH_MINUTES),
        id="tgt_refresh",
        name="TGT Yenileme",
        replace_existing=True,
    )

    # Görev 2 — Veri Çekme + Delta
    scheduler.add_job(
        fetch_and_process,
        trigger=IntervalTrigger(minutes=settings.FETCH_INTERVAL_MINUTES),
        id="data_fetch",
        name="Veri Çekme & Delta Hesaplama",
        replace_existing=True,
    )

    scheduler.start()
    logger.info(
        "Zamanlayıcı başlatıldı — TGT yenileme: %d dk, Veri çekme: %d dk",
        settings.AUTH_REFRESH_MINUTES,
        settings.FETCH_INTERVAL_MINUTES,
    )


def stop_scheduler() -> None:
    """Zamanlayıcıyı düzgün şekilde kapatır."""
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("Zamanlayıcı durduruldu.")
