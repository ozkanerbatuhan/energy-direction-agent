"""
engine.py: hourly deficit / surplus forecast for the Turkish grid.

The target is the realized net balancing instruction of EPİAŞ (YAL - YAT, up minus down):
    Net > 0  →  AÇIK (DEFICIT)   TEİAŞ ordered up-regulation
    Net < 0  →  FAZLA (SURPLUS)  TEİAŞ ordered down-regulation
The direction and the deficit probability come from the logistic regression in app/model.py.
Without model.json the forecast falls back to the mean net value of the same hour over the last
BASELINE_DAYS days. The physical deviation and the outages are for information only.
"""

import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.model import FEATURES, build_series, features, load_model, predict_proba

logger = logging.getLogger(__name__)

TZ_ISTANBUL = ZoneInfo("Europe/Istanbul")

# Forecast baseline: how many days of the same hour are averaged (7 was best in the backtest)
BASELINE_DAYS = 7


def _find_value(items: list[dict] | None, hour_key: str, fields: list[str]) -> float | None:
    """
    Find the record of the given hour in an EPİAŞ item list and return the first
    of the given fields that has a numeric value.
    hour_key looks like "2026-03-30T14".
    """
    if not items:
        return None

    for item in items:
        date_str = item.get("date") or item.get("tarih") or ""
        if date_str[:13] == hour_key:
            for f in fields:
                val = item.get(f)
                if val is not None:
                    try:
                        return float(val)
                    except (ValueError, TypeError):
                        pass
    return None


def _find_string(items: list[dict] | None, hour_key: str, fields: list[str]) -> str | None:
    """
    Find the record of the given hour in an EPİAŞ item list and return the first
    of the given fields that has a value, as a string.
    """
    if not items:
        return None

    for item in items:
        date_str = item.get("date") or item.get("tarih") or ""
        if date_str[:13] == hour_key:
            for f in fields:
                val = item.get(f)
                if val is not None:
                    return str(val).strip()
    return None


def _non_solar(items: list[dict] | None, hour_key: str, total_fields: list[str], sun_fields: list[str]) -> float | None:
    """
    Total generation without solar.

    Realtime generation contains only licensed solar plants with live metering (~3 GW), while
    the production plan (DPP) contains all solar, unlicensed plants included (~15-19 GW).
    Subtracting one from the other creates a false "deficit" at noon in the shape of the solar
    curve, so the comparison is made without solar.
    """
    total = _find_value(items, hour_key, total_fields)
    if total is None:
        return None
    sun = _find_value(items, hour_key, sun_fields) or 0.0
    return total - sun


def _extract_items(response: dict | None) -> list[dict]:
    """
    Safely extract the item list from an API response.
    """
    if not response:
        return []
    body = response.get("body", response)
    if isinstance(body, dict):
        for key in ("items", "plannedPowerOutageList", "unplannedPowerOutageList",
                    "marketMessageList", "content", "realtimeConsumptionList", 
                    "realtimeGenerationList", "loadEstimationPlanList", "dppList",
                    "interimMcpList", "systemMarginalPriceList", "orderSummaryDownList",
                    "orderSummaryUpList", "systemDirectionList"):
            items = body.get(key, [])
            if items:
                return items
        if isinstance(body.get("body"), list):
            return body["body"]
    return []


def _calculate_outage_mw(outages: dict | None, hour_key: str) -> float:
    """
    Average load (MW) that the outages active during the given hour cut off.

    EPİAŞ reports `hourlyLoadAvg` in kW (about 0.4 per subscriber), so it is divided by 1000.
    An outage that covers only a part of the hour counts for that part.
    """
    if not outages:
        return 0.0

    try:
        hour_start = datetime.strptime(hour_key, "%Y-%m-%dT%H").replace(tzinfo=TZ_ISTANBUL)
    except ValueError:
        return 0.0
    hour_end = hour_start + timedelta(hours=1)

    total_kw = 0.0
    for outage in _extract_items(outages.get("planned")) + _extract_items(outages.get("unplanned")):
        try:
            load_kw = float(outage.get("hourlyLoadAvg") or 0)
            if load_kw <= 0:
                continue
            start = datetime.fromisoformat(outage["startTime"])
            end = datetime.fromisoformat(outage["endTime"])
            overlap = min(end, hour_end) - max(start, hour_start)
            if overlap > timedelta(0):
                total_kw += load_kw * (overlap / timedelta(hours=1))
        except (KeyError, ValueError, TypeError):
            continue

    return total_kw / 1000


def _get_direction(delta: float) -> str:
    if delta > 0:
        return "AÇIK (DEFICIT)"
    elif delta < 0:
        return "FAZLA (SURPLUS)"
    return "DENGEDE (BALANCED)"


def calculate_daily_forecast(raw_data: dict, target_date: str = None) -> dict | None:
    """
    24-hour forecast of the system direction.

    For every hour the deficit probability p comes from the logistic regression (app/model.py),
    using only data that can be known k hours ahead, where k is the distance from "now" to that
    hour. Bar value:
        forecast_delta_mw = (2p - 1) × mean |net| of this hour over the last 7 days
    The direction comes from the model, the size from the past. The result of the month-by-month
    walk-forward test is stored in app/model.json: about 65% correct direction, against 60% for
    the 7-day net mean.
    """
    logger.info("Starting the direction forecast based on net instructions...")

    if target_date:
        now = datetime.strptime(target_date, "%Y-%m-%d").replace(tzinfo=TZ_ISTANBUL)
    else:
        now = datetime.now(tz=TZ_ISTANBUL)

    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    today_str = today_start.strftime("%Y-%m-%d")

    load_items = _extract_items(raw_data.get("load_estimation"))
    cons_items = _extract_items(raw_data.get("realtime_consumption"))
    gen_items  = _extract_items(raw_data.get("realtime_generation"))
    dpp_items  = _extract_items(raw_data.get("dpp"))
    outages    = raw_data.get("outages")

    finance_raw = raw_data.get("finance", {}) or {}
    yal_items = _extract_items(finance_raw.get("yal"))
    sys_dir_items = _extract_items(finance_raw.get("system_direction"))

    def net_at(key: str) -> float | None:
        return _find_value(yal_items, key, ["net"])

    def physical_at(key: str) -> float | None:
        """Physical deviation without solar: (consumption - LEP) - (generation - DPP)."""
        r_cons = _find_value(cons_items, key, ["consumption", "value"])
        e_cons = _find_value(load_items, key, ["lep", "llesValue", "value"])
        r_gen  = _non_solar(gen_items, key, ["total", "value"], ["sun"])
        d_gen  = _non_solar(dpp_items, key, ["toplam", "total", "value"], ["gunes"])
        if None in (r_cons, e_cons, r_gen, d_gen):
            return None
        return (r_cons - e_cons) - (r_gen - d_gen)

    past_days = [today_start - timedelta(days=d) for d in range(1, BASELINE_DAYS + 1)]
    baselines_mw: dict[str, float] = {}
    magnitudes_mw: dict[str, float] = {}
    baseline_counts: dict[str, int] = {}
    for h in range(24):
        hour_str = f"{h:02d}"
        keys = [d.strftime("%Y-%m-%d") + f"T{hour_str}" for d in past_days]
        vals = [net_at(k) for k in keys if _find_string(sys_dir_items, k, ["systemDirection"])]
        vals = [v for v in vals if v is not None]
        baselines_mw[hour_str] = sum(vals) / len(vals) if vals else 0.0
        magnitudes_mw[hour_str] = sum(abs(v) for v in vals) / len(vals) if vals else 0.0
        baseline_counts[hour_str] = len(vals)

    # Logistic regression (app/model.py). Falls back to the 7-day mean without a model.
    model = load_model()
    S = build_series({
        "ptf": _extract_items(finance_raw.get("k_ptf")),
        "smf": _extract_items(finance_raw.get("smf")),
        "load_estimation": load_items,
        "realtime_consumption": cons_items,
        "realtime_generation": gen_items,
        "dpp": dpp_items,
        "yal": yal_items,
        "system_direction": sys_dir_items,
    }) if model else None
    # "Now": the current hour for today; the end of the day for a past day (each hour 1 hour ahead)
    now_hour = (now if not target_date else today_start + timedelta(days=1)).replace(
        minute=0, second=0, microsecond=0, tzinfo=None)

    hourly_predictions = []
    for h in range(24):
        hour_str = f"{h:02d}"
        t_key = f"{today_str}T{hour_str}"

        base = baselines_mw[hour_str]
        # EPİAŞ returns net=0 for hours it has not published yet, so an hour counts as realized
        # only when its direction is published too
        epias_dir = _find_string(sys_dir_items, t_key, ["systemDirection"])
        realized = net_at(t_key) if epias_dir else None
        physical = physical_at(t_key)
        outage = _calculate_outage_mw(outages, t_key)
        lep_val = _find_value(load_items, t_key, ["lep", "llesValue", "value"])
        dpp_val = _find_value(dpp_items, t_key, ["toplam", "total", "value"])

        reason = f"Son {baseline_counts[hour_str]} gün bu saat: ort. {abs(round(base))} MWh " + (
            "açık" if base > 0 else "fazla" if base < 0 else "denge")

        prob = None
        horizon = None
        missing = None
        forecast = base
        if model:
            t = today_start.replace(tzinfo=None) + timedelta(hours=h)
            horizon = max(1, int((t - now_hour).total_seconds() // 3600))
            prob, missing = predict_proba(model, features(S, t, horizon))
            # Direction from the model, size from the mean |net| of this hour over the last 7 days
            forecast = (2 * prob - 1) * magnitudes_mw[hour_str]
            reason = f"Açık olasılığı %{round(prob * 100)} ({horizon} sa önceden) | " + reason

        hourly_predictions.append({
            "hour": t_key,
            "is_forecast": realized is None,
            "forecast_delta_mw": round(forecast, 2),
            "forecast_direction": _get_direction(forecast),
            "deficit_probability": round(prob, 4) if prob is not None else None,
            "realized_delta_mw": round(realized, 2) if realized is not None else None,
            "realized_direction": epias_dir,
            "physical_delta_mw": round(physical, 2) if physical is not None else None,
            "outage_mw": round(outage, 2),
            "lep_mw": round(lep_val, 2) if lep_val is not None else None,
            "dpp_mw": round(dpp_val, 2) if dpp_val is not None else None,
            "plan_delta_mw": round(lep_val - dpp_val, 2) if lep_val is not None and dpp_val is not None else None,
            "reason_parts": {
                "baseline_mw": round(base, 2),
                "baseline_days": baseline_counts[hour_str],
                "probability": round(prob, 4) if prob is not None else None,
                "horizon_h": horizon,
                "missing_features": missing,
                "physical_mw": round(physical, 2) if physical is not None else None,
                "outage_mw": round(outage, 2),
            },
            "reasoning": reason,
        })

    return {
        "model": {"type": model["type"], "trained_at": model["trained_at"], "input_count": len(FEATURES),
                  "walk_forward_accuracy": model["walk_forward"]["model"],
                  "baseline_accuracy": model["walk_forward"].get("net7_baseline"),
                  "accuracy_by_confidence": model["walk_forward"].get("by_confidence", [])} if model else None,
        "stale_fields": raw_data.get("stale_fields", []),
        "historical_baselines_mw": {k: round(v, 2) for k, v in baselines_mw.items()},
        "hourly_predictions": hourly_predictions,
        "calculated_at": now.isoformat()
    }
