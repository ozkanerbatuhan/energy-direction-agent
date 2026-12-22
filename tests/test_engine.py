"""Deterministic, network-free tests for the forecasting engine (issue #5)."""

import pytest

from app import engine
from app.model import build_series, predict_proba

TARGET = "2026-12-22"


def _raw_with_history(values):
    items = []
    for offset, value in enumerate(values, start=1):
        day = 22 - offset
        for hour in range(24):
            items.append({"date": f"2026-12-{day:02d}T{hour:02d}:00:00", "net": value})
    return {"yal": items}


@pytest.fixture(autouse=True)
def no_trained_model(monkeypatch):
    monkeypatch.setattr(engine, "load_model", lambda: None)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("AÇIK", "AÇIK"),
        ("acik", "AÇIK"),
        ("Sistem Açık", "AÇIK"),
        ("FAZLA", "FAZLA"),
        ("fazla", "FAZLA"),
        ("DENGELİ", "DENGELİ"),
        ("", "DENGELİ"),
        (None, "DENGELİ"),
        ("something-else", "DENGELİ"),
    ],
)
def test_get_direction_maps_known_and_unknown_values(raw, expected):
    assert engine._get_direction(raw) == expected


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ([{"a": 1}], [{"a": 1}]),
        ({"items": [{"a": 1}]}, [{"a": 1}]),
        ({"data": [{"a": 1}]}, [{"a": 1}]),
        ({"result": [{"a": 1}]}, [{"a": 1}]),
        ({"items": "not-a-list"}, []),
        (None, []),
        ("nope", []),
    ],
)
def test_extract_items_accepts_known_envelopes(payload, expected):
    assert engine._extract_items(payload) == expected


def test_find_value_is_case_insensitive_and_skips_missing():
    item = {"Net": 12.5, "other": None}
    assert engine._find_value(item, ["missing", "net"]) == 12.5
    assert engine._find_value(item, ["missing"]) is None
    assert engine._find_value({"net": "bad"}, ["net"]) is None


def test_parse_date_and_hour_key_reject_garbage():
    assert engine._parse_date("2026-12-22T03:00:00").hour == 3
    assert engine._parse_date("not-a-date") is None
    assert engine._parse_date(None) is None
    assert engine._hour_key({"date": "2026-12-22T03:00:00"}) == "2026-12-22T03"
    assert engine._hour_key({}) is None


def test_non_solar_subtracts_solar_from_total():
    assert engine._non_solar({"total": 100, "sun": 30}) == 70
    assert engine._non_solar({"total": 100}) == 100
    assert engine._non_solar({}) is None


def test_empty_input_yields_24_balanced_zero_forecasts():
    result = engine.calculate_daily_forecast({}, TARGET)
    assert result["date"] == TARGET
    assert result["model"] is None
    assert len(result["predictions"]) == 24
    assert [p["hour"] for p in result["predictions"]] == list(range(24))
    for prediction in result["predictions"]:
        assert prediction["forecast_net"] == 0
        assert prediction["baseline_net"] == 0
        assert prediction["direction"] == "DENGELİ"
        assert prediction["prob_deficit"] is None


def test_missing_fields_do_not_crash():
    raw = {"yal": [{"date": "bad"}, {"net": 5}, {}, {"date": "2026-12-21T00:00:00"}]}
    result = engine.calculate_daily_forecast(raw, TARGET)
    assert len(result["predictions"]) == 24
    assert all(p["forecast_net"] == 0 for p in result["predictions"])


def test_baseline_fallback_averages_same_hour_of_past_week():
    result = engine.calculate_daily_forecast(_raw_with_history([70, 60, 50, 40, 30, 20, 10]), TARGET)
    for prediction in result["predictions"]:
        assert prediction["baseline_net"] == 40.0
        assert prediction["forecast_net"] == 40.0
        assert prediction["magnitude"] == 40.0
        assert prediction["direction"] == "AÇIK"
        assert prediction["prob_deficit"] is None
        assert prediction["confidence"] == 0.04
        assert prediction["confidence_level"] == "low"


def test_negative_baseline_is_surplus():
    result = engine.calculate_daily_forecast(_raw_with_history([-10] * 7), TARGET)
    assert {p["direction"] for p in result["predictions"]} == {"FAZLA"}
    assert {p["forecast_net"] for p in result["predictions"]} == {-10.0}


def test_model_probability_scales_forecast_by_magnitude(monkeypatch):
    model = {"type": "logreg", "trained_at": "2026-12-01", "walk_forward": {"acc": 0.7}}
    monkeypatch.setattr(engine, "load_model", lambda: model)
    monkeypatch.setattr(engine, "build_series", lambda raw: {})
    monkeypatch.setattr(engine, "features", lambda series, now, target: {})
    monkeypatch.setattr(engine, "predict_proba", lambda m, feats: (0.75, 0))
    result = engine.calculate_daily_forecast(_raw_with_history([100, -100, 100, -100, 0, 0, 0]), TARGET)
    assert result["model"]["type"] == "logreg"
    for prediction in result["predictions"]:
        assert prediction["baseline_net"] == 0
        assert prediction["magnitude"] == pytest.approx(400 / 7, abs=0.01)
        assert prediction["forecast_net"] == pytest.approx(200 / 7, abs=0.01)
        assert prediction["prob_deficit"] == 0.75
        assert prediction["direction"] == "AÇIK"
        assert prediction["confidence"] == 0.5
        assert prediction["confidence_level"] == "medium"


def test_predict_proba_is_sigmoid_and_ignores_missing_features():
    model = {"intercept": 0.0, "coef": {"x": 1.0}, "mean": {"x": 0.0}, "scale": {"x": 1.0}}
    assert predict_proba(model, {"x": 0.0})[0] == pytest.approx(0.5)
    assert predict_proba(model, {})[0] == pytest.approx(0.5)
    assert predict_proba(model, {"x": 2.0})[0] > 0.5
    assert predict_proba(model, {"x": -2.0})[0] < 0.5


def test_build_series_maps_epias_fields_to_hour_keys():
    series = build_series({"ptf": [{"date": "2026-12-22T03:00:00", "price": 123.0}], "yal": [{"date": "2026-12-22T03:00:00", "net": -45.0, "direction": "FAZLA"}]})
    assert series["ptf"]["2026-12-22T03"] == 123.0
    assert series["net"]["2026-12-22T03"] == -45.0
    assert series["acik"]["2026-12-22T03"] == 0.0
