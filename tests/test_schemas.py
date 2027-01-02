"""Tests verifying typed OpenAPI schemas and unchanged response payloads."""

from datetime import datetime
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from app import main
from app.fetcher import TZ_ISTANBUL

client = TestClient(main.app)


def _today() -> str:
    return datetime.now(tz=TZ_ISTANBUL).strftime("%Y-%m-%d")


def _full_forecast(day: str) -> dict:
    return {
        "model": {
            "type": "logistic_regression",
            "trained_at": "2026-12-23T06:44:50",
            "walk_forward_accuracy": 0.6508,
            "baseline_accuracy": 0.5998,
            "accuracy_by_confidence": [
                {"from": 0.5, "to": 0.55, "n": 7859, "accuracy": 0.5274},
                {"from": 0.7, "to": 1.0, "n": 17817, "accuracy": 0.7457},
            ],
        },
        "stale_fields": ["outages"],
        "historical_baselines_mw": {f"{h:02d}": round(h * 1.5, 2) for h in range(24)},
        "hourly_predictions": [
            {
                "hour": f"{day}T00",
                "is_forecast": True,
                "forecast_delta_mw": 142.85,
                "forecast_direction": "deficit",
                "deficit_probability": 0.6412,
                "realized_delta_mw": None,
                "realized_direction": None,
                "physical_delta_mw": 84.2,
                "outage_mw": 12.5,
                "lep_mw": 38420.0,
                "dpp_mw": 38190.0,
                "plan_delta_mw": 230.0,
                "reason_parts": {
                    "baseline_mw": -125.4,
                    "baseline_days": 7,
                    "probability": 0.6412,
                    "horizon_h": 3,
                    "missing_features": 0,
                    "physical_mw": 84.2,
                    "outage_mw": 12.5,
                },
            }
        ],
        "calculated_at": f"{day}T00:05:00+03:00",
    }


def _missing_data_forecast(day: str) -> dict:
    return {
        "model": None,
        "stale_fields": ["load_estimation", "realtime_generation"],
        "historical_baselines_mw": {"00": 0.0},
        "hourly_predictions": [
            {
                "hour": f"{day}T00",
                "is_forecast": True,
                "forecast_delta_mw": 0.0,
                "forecast_direction": "balanced",
                "deficit_probability": None,
                "realized_delta_mw": None,
                "realized_direction": None,
                "physical_delta_mw": None,
                "outage_mw": 0.0,
                "lep_mw": None,
                "dpp_mw": None,
                "plan_delta_mw": None,
                "reason_parts": {
                    "baseline_mw": 0.0,
                    "baseline_days": 0,
                    "probability": None,
                    "horizon_h": None,
                    "missing_features": None,
                    "physical_mw": None,
                    "outage_mw": 0.0,
                },
            }
        ],
        "calculated_at": f"{day}T00:05:00+03:00",
    }


def _legacy_forecast(day: str) -> dict:
    """Older data.json shape missing newer fields like model, stale_fields, and reason_parts."""
    return {
        "calculated_at": f"{day}T00:05:00+03:00",
        "hourly_predictions": [{"hour": f"{day}T00", "forecast_delta_mw": 50.0}],
    }


def test_full_forecast_json_unchanged(monkeypatch):
    payload = _full_forecast(_today())
    monkeypatch.setattr(main, "read_data", AsyncMock(return_value={"prediction": payload}))
    response = client.get("/api/v1/prediction")
    assert response.status_code == 200
    assert response.json() == payload


def test_missing_data_forecast_json_unchanged(monkeypatch):
    payload = _missing_data_forecast(_today())
    monkeypatch.setattr(main, "read_data", AsyncMock(return_value={"prediction": payload}))
    response = client.get("/api/v1/prediction")
    assert response.status_code == 200
    assert response.json() == payload


def test_legacy_forecast_json_unchanged(monkeypatch):
    payload = _legacy_forecast(_today())
    monkeypatch.setattr(main, "read_data", AsyncMock(return_value={"prediction": payload}))
    response = client.get("/api/v1/prediction")
    assert response.status_code == 200
    assert response.json() == payload


def test_raw_dataset_passes_through_unknown_epias_fields(monkeypatch):
    raw_items = {"items": [{"date": f"{_today()}T00:00:00+03:00", "newEpiasField": 42}], "extraKey": "ok"}
    monkeypatch.setattr(
        main,
        "read_data",
        AsyncMock(
            return_value={
                "raw_data": {
                    "load_estimation": raw_items,
                    "fetched_at": f"{_today()}T01:00:00+03:00",
                }
            }
        ),
    )
    response = client.get("/api/v1/raw-data/load_estimation")
    assert response.status_code == 200
    assert response.json() == raw_items


def test_no_route_has_empty_response_schema():
    openapi = main.app.openapi()
    schemas = openapi["components"]["schemas"]

    for path, methods in openapi["paths"].items():
        for method, operation in methods.items():
            for status_code, spec in operation.get("responses", {}).items():
                if status_code == "422":
                    continue
                content = spec.get("content", {})
                assert "application/json" in content, f"{method.upper()} {path} {status_code} missing JSON schema"
                schema = content["application/json"].get("schema", {})
                assert schema and schema != {}, f"{method.upper()} {path} {status_code} has empty schema"

    # Verify key forecast fields carry descriptions and units
    hourly_props = schemas["HourlyPrediction"]["properties"]
    assert "MW" in hourly_props["forecast_delta_mw"]["description"]
    assert "Europe/Istanbul" in hourly_props["hour"]["description"]
    assert "TL/MWh" in schemas["RawDatasetResponse"]["description"]

    # Verify 502 upstream error response is documented on both data routes
    assert "502" in openapi["paths"]["/api/v1/prediction"]["get"]["responses"]
    assert "502" in openapi["paths"]["/api/v1/raw-data/{dataset}"]["get"]["responses"]
