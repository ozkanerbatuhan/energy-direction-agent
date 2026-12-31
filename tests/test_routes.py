"""Day-boundary behaviour of the today endpoints (no network)."""

from datetime import datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app import history, main
from app.config import settings
from app.fetcher import TZ_ISTANBUL

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def _empty_history_state():
    history._held.clear()
    history._fetches.clear()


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
    cached = {"realtime_consumption": [1], "load_estimation": {"items": [7]}, "date_range": {"end": "2026-12-10T00:00:00+03:00"}}
    monkeypatch.setattr(history, "read_history_cache", AsyncMock(return_value=cached))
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
    monkeypatch.setattr(history, "read_history_cache", AsyncMock(return_value=raw))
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
        monkeypatch.setattr(history, "read_history_cache", AsyncMock(return_value=None))
        monkeypatch.setattr(history, "fetch_all_data", AsyncMock(return_value=raw))
        monkeypatch.setattr(history, "write_history_cache", AsyncMock())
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


def test_refresh_parameter_does_not_skip_the_cache(monkeypatch):
    past = _yesterday()
    fetch = AsyncMock()
    monkeypatch.setattr(history, "read_history_cache", AsyncMock(return_value=_raw_day_payload(past)))
    monkeypatch.setattr(history, "fetch_all_data", fetch)
    monkeypatch.setattr(main, "calculate_daily_forecast", lambda _raw, target_date: _prediction(target_date))

    for route in ("prediction", "raw-data/load_estimation"):
        for query in (f"date={past}&refresh=true", f"refresh=1&date={past}", f"date={past}&REFRESH=true",
                      f"date={past}&refresh=false&refresh=true", f"date={past}&nocache=1"):
            assert client.get(f"/api/v1/{route}?{query}").status_code == 200
    fetch.assert_not_awaited()


def test_day_that_is_not_a_past_calendar_day_is_rejected_without_a_fetch(monkeypatch):
    tomorrow = (datetime.now(tz=TZ_ISTANBUL) + timedelta(days=1)).strftime("%Y-%m-%d")
    fetch = AsyncMock()
    monkeypatch.setattr(history, "fetch_all_data", fetch)
    # strptime in the fetcher accepts 2026-1-5, but the cache does not know that name
    for day in (tomorrow, "9999-12-31", "2026-1-5", "20260105", "2026-W01-1", "2026-02-30", "2026-01-05T00",
                "2026-01-05%20", "..%2Fx", "yesterday"):
        for route in ("prediction", "raw-data/load_estimation"):
            res = client.get(f"/api/v1/{route}?date={day}")
            assert res.status_code == 400, day
            assert res.headers["cache-control"] == "no-store"
    fetch.assert_not_awaited()


def test_fetch_limit_answers_503_with_retry_after(monkeypatch):
    monkeypatch.setattr(main, "load_past_day", AsyncMock(side_effect=history.FetchLimitReached(120)))
    for route in ("prediction", "raw-data/load_estimation"):
        res = client.get(f"/api/v1/{route}?date={_yesterday()}")
        assert res.status_code == 503
        assert res.headers["retry-after"] == "120"
        assert res.headers["cache-control"] == "no-store"


def test_error_responses_are_not_cached(monkeypatch):
    past = _yesterday()
    monkeypatch.setattr(main, "read_data", AsyncMock(return_value={}))
    monkeypatch.setattr(history, "read_history_cache", AsyncMock(return_value=None))
    monkeypatch.setattr(history, "fetch_all_data", AsyncMock(return_value=None))
    for day in (_today(), past):
        not_found_raw = client.get(f"/api/v1/raw-data/missing?date={day}")
        assert not_found_raw.status_code == 404
        assert not_found_raw.headers["cache-control"] == "no-store"
        assert "load_estimation" in not_found_raw.text
    main.read_data.assert_not_awaited()
    history.read_history_cache.assert_not_awaited()
    history.fetch_all_data.assert_not_awaited()

    monkeypatch.setattr(history, "write_history_cache", AsyncMock())
    upstream_pred = client.get(f"/api/v1/prediction?date={past}")
    assert upstream_pred.status_code == 502
    assert upstream_pred.headers["cache-control"] == "no-store"

    monkeypatch.setattr(history, "read_history_cache", AsyncMock(side_effect=RuntimeError("boom")))
    err_pred = client.get(f"/api/v1/prediction?date={past}")
    assert err_pred.status_code == 500
    assert err_pred.headers["cache-control"] == "no-store"

    err_raw = client.get(f"/api/v1/raw-data/load_estimation?date={past}")
    assert err_raw.status_code == 500
    assert err_raw.headers["cache-control"] == "no-store"


def test_past_day_without_required_data_answers_502(monkeypatch):
    raw = {"realtime_consumption": None, "load_estimation": [{"date": "x"}]}
    monkeypatch.setattr(main, "load_past_day", AsyncMock(return_value=raw))
    for route in ("prediction", "raw-data/load_estimation"):
        res = client.get(f"/api/v1/{route}?date={_yesterday()}")
        assert res.status_code == 502
        assert res.json()["error"]
        assert res.headers["cache-control"] == "no-store"


def test_past_day_with_required_data_still_answers(monkeypatch):
    raw = {"realtime_consumption": [{"date": "x"}], "load_estimation": [{"date": "x"}]}
    monkeypatch.setattr(main, "load_past_day", AsyncMock(return_value=raw))
    res = client.get(f"/api/v1/raw-data/load_estimation?date={_yesterday()}")
    assert res.status_code == 200
    assert res.json() == [{"date": "x"}]

def test_dates_before_2015_are_rejected():
    for path in ("prediction", "raw-data/load_estimation"):
        response = client.get(f"/api/v1/{path}?date=2014-12-31")
        assert response.status_code == 400, path





def test_health_without_data(monkeypatch):
    read = AsyncMock(return_value={})
    refresh = AsyncMock(
        side_effect=RuntimeError("LOGIN_SECRET_SENTINEL")
    )
    fetch = AsyncMock(
        side_effect=RuntimeError("EPIAS_ERROR_SENTINEL")
    )

    monkeypatch.setattr(main, "read_data", read)
    monkeypatch.setattr(main, "refresh_tgt", refresh)
    monkeypatch.setattr(main, "fetch_and_process", fetch)

    response = client.get("/")

    assert response.status_code == 200

    body = response.json()
    assert body["status"] == "ok"
    assert body["fetched_at"] is None
    assert body["data_age_minutes"] is None
    assert body["data_fresh"] is False

    refresh.assert_not_awaited()
    fetch.assert_not_awaited()

    assert "LOGIN_SECRET_SENTINEL" not in response.text
    assert "EPIAS_ERROR_SENTINEL" not in response.text


def test_health_with_fresh_data(monkeypatch):
    fetched_at = (
        datetime.now(tz=TZ_ISTANBUL) - timedelta(minutes=5)
    ).isoformat()

    monkeypatch.setattr(
        main,
        "read_data",
        AsyncMock(return_value={
            "raw_data": {"fetched_at": fetched_at}
        }),
    )

    response = client.get("/")

    assert response.status_code == 200

    body = response.json()
    assert body["fetched_at"] == fetched_at
    assert body["data_age_minutes"] >= 5
    assert body["data_fresh"] is True


def test_health_with_stale_data(monkeypatch):
    stale_minutes = settings.FETCH_INTERVAL_MINUTES * 3 + 1

    fetched_at = (
        datetime.now(tz=TZ_ISTANBUL)
        - timedelta(minutes=stale_minutes)
    ).isoformat()

    monkeypatch.setattr(
        main,
        "read_data",
        AsyncMock(return_value={
            "raw_data": {"fetched_at": fetched_at}
        }),
    )

    response = client.get("/")

    assert response.status_code == 200

    body = response.json()
    assert body["fetched_at"] == fetched_at
    assert body["data_age_minutes"] >= stale_minutes
    assert body["data_fresh"] is False
