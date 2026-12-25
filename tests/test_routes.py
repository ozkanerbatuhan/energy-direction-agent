"""Day-boundary behaviour of the today endpoints (no network)."""

from datetime import datetime, timedelta
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from app import main
from app.fetcher import TZ_ISTANBUL

client = TestClient(main.app)


def _today() -> str:
    return datetime.now(tz=TZ_ISTANBUL).strftime("%Y-%m-%d")


def _yesterday() -> str:
    return (datetime.now(tz=TZ_ISTANBUL) - timedelta(days=1)).strftime("%Y-%m-%d")


def _prediction(day: str) -> dict:
    return {
        "calculated_at": f"{day}T00:05:00+03:00",
        "hourly_predictions": [{"hour": f"{day}T00"}],
    }


def test_forecast_day_converts_to_istanbul_time():
    assert main._forecast_day({"calculated_at": "2026-12-22T23:30:00+00:00"}) == "2026-12-23"
    assert main._forecast_day({"calculated_at": "2026-12-22T20:59:00+00:00"}) == "2026-12-22"
    assert main._forecast_day({"hourly_predictions": [{"hour": "2026-12-22T05"}]}) == "2026-12-22"
    assert main._forecast_day({}) is None


def test_prediction_from_yesterday_answers_waiting(monkeypatch):
    monkeypatch.setattr(main, "read_data", AsyncMock(return_value={
        "prediction": _prediction(_yesterday()),
    }))
    response = client.get("/api/v1/prediction")
    assert response.status_code == 200
    assert response.json()["status"] == "waiting"
    assert "hourly_predictions" not in response.json()


def test_prediction_from_today_is_returned(monkeypatch):
    prediction = _prediction(_today())
    monkeypatch.setattr(main, "read_data", AsyncMock(return_value={"prediction": prediction}))
    response = client.get("/api/v1/prediction")
    assert response.status_code == 200
    assert response.json() == prediction


def test_prediction_for_explicit_today_date_is_still_checked(monkeypatch):
    monkeypatch.setattr(main, "read_data", AsyncMock(return_value={
        "prediction": _prediction(_yesterday()),
    }))
    response = client.get(f"/api/v1/prediction?date={_today()}")
    assert response.status_code == 200
    assert response.json()["status"] == "waiting"


def test_raw_data_from_yesterday_answers_waiting(monkeypatch):
    monkeypatch.setattr(main, "read_data", AsyncMock(return_value={
        "raw_data": {
            "load_estimation": {"items": [1]},
            "date_range": {"start": _yesterday(), "end": f"{_yesterday()}T00:00:00+03:00"},
        },
    }))
    response = client.get("/api/v1/raw-data/load_estimation")
    assert response.status_code == 200
    assert response.json()["status"] == "waiting"


def test_raw_data_from_today_is_returned(monkeypatch):
    monkeypatch.setattr(main, "read_data", AsyncMock(return_value={
        "raw_data": {
            "load_estimation": {"items": [1, 2]},
            "date_range": {"start": _yesterday(), "end": f"{_today()}T00:00:00+03:00"},
        },
    }))
    response = client.get("/api/v1/raw-data/load_estimation")
    assert response.status_code == 200
    assert response.json() == {"items": [1, 2]}


def test_raw_data_falls_back_to_fetched_at_when_date_range_is_missing(monkeypatch):
    monkeypatch.setattr(main, "read_data", AsyncMock(return_value={
        "raw_data": {
            "load_estimation": {"items": [1]},
            "fetched_at": f"{_today()}T08:00:00+03:00",
        },
    }))
    response = client.get("/api/v1/raw-data/load_estimation")
    assert response.status_code == 200
    assert response.json() == {"items": [1]}


def test_past_day_cache_path_is_unchanged(monkeypatch):
    cached = {"load_estimation": {"items": [7]}, "date_range": {"end": "2026-12-10T00:00:00+03:00"}}
    monkeypatch.setattr(main, "read_history_cache", AsyncMock(return_value=cached))
    response = client.get("/api/v1/raw-data/load_estimation?date=2026-12-10")
    assert response.status_code == 200
    assert response.json() == {"items": [7]}


def _raw_day_payload(day: str, *, hours: int = 24, missing: str | None = None) -> dict:
    directions = [
        {"date": f"{day}T{hour:02}:00:00+03:00", "systemDirection": "DENGE"}
        for hour in range(hours)
    ]
    payload = {
        "realtime_generation": [1],
        "realtime_consumption": [1],
        "load_estimation": {"items": [1]},
        "dpp": {"items": [1]},
        "finance": {
            "system_direction": {"items": directions},
            "yal": {"items": [1]},
            "k_ptf": {"items": [1]},
            "smf": {"items": [1]},
        },
    }
    if missing:
        holder, _, key = missing.rpartition(".")
        (payload[holder] if holder else payload)[key] = None
    return payload


def test_complete_past_day_is_cacheable_on_both_routes(monkeypatch):
    past = _yesterday()
    raw = _raw_day_payload(past)
    monkeypatch.setattr(main, "read_history_cache", AsyncMock(return_value=raw))
    monkeypatch.setattr(main, "calculate_daily_forecast", lambda _raw, target_date: _prediction(target_date))

    pred_res = client.get(f"/api/v1/prediction?date={past}")
    assert pred_res.status_code == 200
    assert pred_res.headers["cache-control"] == main.CACHE_COMPLETE_DAY

    raw_res = client.get(f"/api/v1/raw-data/load_estimation?date={past}")
    assert raw_res.status_code == 200
    assert raw_res.headers["cache-control"] == main.CACHE_COMPLETE_DAY


def test_incomplete_past_day_is_not_cached_on_both_routes(monkeypatch):
    past = _yesterday()
    for raw in (_raw_day_payload(past, hours=18), _raw_day_payload(past, missing="finance.yal")):
        monkeypatch.setattr(main, "read_history_cache", AsyncMock(return_value=None))
        monkeypatch.setattr(main, "fetch_all_data", AsyncMock(return_value=raw))
        monkeypatch.setattr(main, "write_history_cache", AsyncMock())
        monkeypatch.setattr(main, "calculate_daily_forecast", lambda _raw, target_date: _prediction(target_date))

        pred_res = client.get(f"/api/v1/prediction?date={past}")
        assert pred_res.status_code == 200
        assert pred_res.headers["cache-control"] == "no-store"

        raw_res = client.get(f"/api/v1/raw-data/load_estimation?date={past}")
        assert raw_res.status_code == 200
        assert raw_res.headers["cache-control"] == "no-store"


def test_today_and_waiting_responses_are_not_cached(monkeypatch):
    today = _today()
    monkeypatch.setattr(main, "read_data", AsyncMock(return_value={
        "prediction": _prediction(today),
        "raw_data": {
            "load_estimation": {"items": [1]},
            "date_range": {"end": f"{today}T00:00:00+03:00"},
        },
    }))
    for url in (
        "/api/v1/prediction",
        f"/api/v1/prediction?date={today}",
        "/api/v1/raw-data/load_estimation",
        f"/api/v1/raw-data/load_estimation?date={today}",
    ):
        res = client.get(url)
        assert res.status_code == 200
        assert res.headers["cache-control"] == "no-store"

    monkeypatch.setattr(main, "read_data", AsyncMock(return_value={}))
    for url in ("/api/v1/prediction", "/api/v1/raw-data/load_estimation"):
        res = client.get(url)
        assert res.status_code == 200
        assert res.json()["status"] == "waiting"
        assert res.headers["cache-control"] == "no-store"


def test_refresh_true_never_caches_and_fetches_fresh_data(monkeypatch):
    past = _yesterday()
    complete_raw = _raw_day_payload(past)
    read_cache = AsyncMock(return_value=complete_raw)
    fetch = AsyncMock(return_value=complete_raw)
    monkeypatch.setattr(main, "read_history_cache", read_cache)
    monkeypatch.setattr(main, "fetch_all_data", fetch)
    monkeypatch.setattr(main, "write_history_cache", AsyncMock())
    monkeypatch.setattr(main, "calculate_daily_forecast", lambda _raw, target_date: _prediction(target_date))

    pred_res = client.get(f"/api/v1/prediction?date={past}&refresh=true")
    assert pred_res.status_code == 200
    assert pred_res.headers["cache-control"] == "no-store"

    raw_res = client.get(f"/api/v1/raw-data/load_estimation?date={past}&refresh=true")
    assert raw_res.status_code == 200
    assert raw_res.headers["cache-control"] == "no-store"

    read_cache.assert_not_awaited()
    assert fetch.await_count == 2

    # Pressing Refresh on an incomplete past day fetches updated data and stays no-store.
    incomplete_v1 = _raw_day_payload(past, hours=12)
    incomplete_v2 = _raw_day_payload(past, hours=20)
    monkeypatch.setattr(main, "read_history_cache", AsyncMock(return_value=None))
    monkeypatch.setattr(main, "fetch_all_data", AsyncMock(side_effect=[incomplete_v1, incomplete_v2]))
    monkeypatch.setattr(
        main,
        "calculate_daily_forecast",
        lambda raw, target_date: {
            "target_date": target_date,
            "published_hours": len(raw["finance"]["system_direction"]["items"]),
        },
    )

    first = client.get(f"/api/v1/prediction?date={past}")
    assert first.status_code == 200
    assert first.json()["published_hours"] == 12
    assert first.headers["cache-control"] == "no-store"

    refreshed = client.get(f"/api/v1/prediction?date={past}&refresh=true")
    assert refreshed.status_code == 200
    assert refreshed.json()["published_hours"] == 20
    assert refreshed.headers["cache-control"] == "no-store"


def test_future_date_is_not_cached(monkeypatch):
    tomorrow = (datetime.now(tz=TZ_ISTANBUL) + timedelta(days=1)).strftime("%Y-%m-%d")
    monkeypatch.setattr(main, "read_history_cache", AsyncMock(return_value=_raw_day_payload(tomorrow)))
    monkeypatch.setattr(main, "calculate_daily_forecast", lambda _raw, target_date: _prediction(target_date))

    res = client.get(f"/api/v1/prediction?date={tomorrow}")
    assert res.status_code == 200
    assert res.headers["cache-control"] == "no-store"


def test_error_responses_are_not_cached(monkeypatch):
    past = _yesterday()
    monkeypatch.setattr(main, "read_history_cache", AsyncMock(return_value=_raw_day_payload(past)))
    not_found_raw = client.get(f"/api/v1/raw-data/missing?date={past}")
    assert not_found_raw.status_code == 404
    assert not_found_raw.headers["cache-control"] == "no-store"

    monkeypatch.setattr(main, "read_history_cache", AsyncMock(return_value=None))
    monkeypatch.setattr(main, "fetch_all_data", AsyncMock(return_value=None))
    monkeypatch.setattr(main, "write_history_cache", AsyncMock())
    not_found_pred = client.get(f"/api/v1/prediction?date={past}")
    assert not_found_pred.status_code == 404
    assert not_found_pred.headers["cache-control"] == "no-store"

    monkeypatch.setattr(main, "read_history_cache", AsyncMock(side_effect=RuntimeError("boom")))
    err_pred = client.get(f"/api/v1/prediction?date={past}")
    assert err_pred.status_code == 500
    assert err_pred.headers["cache-control"] == "no-store"

    err_raw = client.get(f"/api/v1/raw-data/load_estimation?date={past}")
    assert err_raw.status_code == 500
    assert err_raw.headers["cache-control"] == "no-store"
