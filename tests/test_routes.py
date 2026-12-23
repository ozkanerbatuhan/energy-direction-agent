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
