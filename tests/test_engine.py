"""Deterministic, network-free tests for the forecasting engine (issue #5)."""

import json
from datetime import datetime
from pathlib import Path

import pytest

from app import engine
from app.model import build_series, predict_proba

TARGET = "2026-12-22"
BANDS = [{"from": 0.7, "to": 1.0, "n": 100, "accuracy": 0.75}]


def _raw_with_history(values):
    yal, direction = [], []
    for offset, value in enumerate(values, start=1):
        day = 22 - offset
        for hour in range(24):
            date = f"2026-12-{day:02d}T{hour:02d}:00:00"
            yal.append({"date": date, "net": value})
            direction.append({"date": date, "systemDirection": "AÇIK" if value > 0 else "FAZLA"})
    return {"finance": {"yal": {"items": yal}, "system_direction": {"items": direction}}}


@pytest.fixture(autouse=True)
def no_trained_model(monkeypatch):
    monkeypatch.setattr(engine, "load_model", lambda: None)


@pytest.mark.parametrize(("delta", "expected"), [(10, "deficit"), (-10, "surplus"), (0, "balanced")])
def test_get_direction_from_signed_delta(delta, expected):
    assert engine._get_direction(delta) == expected


@pytest.mark.parametrize(("payload", "expected"), [({"body": {"items": [{"a": 1}]}}, [{"a": 1}]), ({"items": [{"a": 1}]}, [{"a": 1}]), ({"body": {}}, []), ({}, []), (None, [])])
def test_extract_items_accepts_known_envelopes(payload, expected):
    assert engine._extract_items(payload) == expected


def test_find_value_and_non_solar_handle_missing_fields():
    items = [{"date": "2026-12-22T03:00:00", "net": "12.5", "total": 100, "sun": 30}]
    assert engine._find_value(items, "2026-12-22T03", ["missing", "net"]) == 12.5
    assert engine._find_value(items, "2026-12-22T04", ["net"]) is None
    assert engine._find_value(None, "2026-12-22T03", ["net"]) is None
    assert engine._non_solar(items, "2026-12-22T03", ["total"], ["sun"]) == 70
    assert engine._non_solar([], "2026-12-22T03", ["total"], ["sun"]) is None


def _outage(load_kw, start, end):
    """An outage record with the field names EPİAŞ really sends."""
    return {"hourlyLoadAvg": load_kw, "startTime": f"2026-12-{start}:00+03:00", "endTime": f"2026-12-{end}:00+03:00"}


def test_outage_mw_only_counts_overlapping_active_outages():
    outages = {
        "planned": {"items": [_outage(7000, "22T00:00", "22T23:00"), _outage(9000, "20T00:00", "20T01:00")]},
        "unplanned": {"items": [_outage(1000, "22T03:30", "22T04:00"), _outage(0, "22T03:00", "22T04:00")]},
    }
    # 7000 kW for the whole hour + 1000 kW for half of it = 7.5 MW
    assert engine._calculate_outage_mw(outages, "2026-12-22T03") == 7.5
    # an outage that ends at 04:00 is over in the hour that starts at 04:00
    assert engine._calculate_outage_mw(outages, "2026-12-22T04") == 7.0
    assert engine._calculate_outage_mw(None, "2026-12-22T03") == 0.0
    assert engine._calculate_outage_mw(outages, "garbage") == 0.0


def test_broken_outage_records_are_skipped():
    items = [{"hourlyLoadAvg": 500}, {"hourlyLoadAvg": "x", "startTime": "a", "endTime": "b"},
             {"hourlyLoadAvg": 500, "startTime": None, "endTime": None}, _outage(2000, "22T03:00", "22T04:00")]
    assert engine._calculate_outage_mw({"planned": {"items": items}}, "2026-12-22T03") == 2.0


def test_result_reports_the_fields_kept_from_an_older_fetch():
    assert engine.calculate_daily_forecast({}, TARGET)["stale_fields"] == []
    raw = {"stale_fields": ["finance.smf"]}
    assert engine.calculate_daily_forecast(raw, TARGET)["stale_fields"] == ["finance.smf"]


def test_empty_input_yields_24_balanced_zero_forecasts():
    result = engine.calculate_daily_forecast({}, TARGET)
    assert result["model"] is None
    predictions = result["hourly_predictions"]
    assert [p["hour"] for p in predictions] == [f"2026-12-22T{h:02d}" for h in range(24)]
    for prediction in predictions:
        assert prediction["forecast_delta_mw"] == 0
        
        assert prediction["forecast_direction"] == "balanced"         
        assert "reasoning" not in prediction
        assert prediction["deficit_probability"] is None
        assert prediction["reason_parts"]["baseline_mw"] == 0
        assert prediction["reason_parts"]["baseline_days"] == 0


def test_missing_fields_do_not_crash():
    raw = {"finance": {"yal": {"items": [{"date": "bad"}, {"net": 5}, {}, {"date": "2026-12-21T00:00:00"}]}}}
    result = engine.calculate_daily_forecast(raw, TARGET)
    assert len(result["hourly_predictions"]) == 24
    assert all(p["forecast_delta_mw"] == 0 for p in result["hourly_predictions"])


def test_baseline_fallback_averages_same_hour_of_past_week():
    result = engine.calculate_daily_forecast(_raw_with_history([70, 60, 50, 40, 30, 20, 10]), TARGET)
    assert result["historical_baselines_mw"] == {f"{h:02d}": 40.0 for h in range(24)}
    for prediction in result["hourly_predictions"]:
        assert prediction["forecast_delta_mw"] == 40.0
        assert prediction["forecast_direction"] == "deficit"
        assert prediction["deficit_probability"] is None
        assert prediction["reason_parts"]["baseline_days"] == 7


def test_negative_baseline_is_surplus():
    result = engine.calculate_daily_forecast(_raw_with_history([-10] * 7), TARGET)
    assert {p["forecast_direction"] for p in result["hourly_predictions"]} == {"surplus"}
    assert {p["forecast_delta_mw"] for p in result["hourly_predictions"]} == {-10.0}


def test_unpublished_direction_hours_are_excluded_from_baseline():
    raw = _raw_with_history([100] * 7)
    raw["finance"]["system_direction"] = {"items": []}
    result = engine.calculate_daily_forecast(raw, TARGET)
    assert set(result["historical_baselines_mw"].values()) == {0.0}


def test_model_probability_scales_forecast_by_magnitude(monkeypatch):
    model = {"type": "logreg", "trained_at": "2026-12-01", "features": ["x"] * 31, "walk_forward": {"model": 0.7, "net7_baseline": 0.6, "by_confidence": BANDS}}
    monkeypatch.setattr(engine, "load_model", lambda: model)
    monkeypatch.setattr(engine, "build_series", lambda raw: {})
    monkeypatch.setattr(engine, "features", lambda series, target, horizon: {})
    monkeypatch.setattr(engine, "predict_proba", lambda m, feats: (0.75, 0))
    result = engine.calculate_daily_forecast(_raw_with_history([100, -100, 100, -100, 0, 0, 0]), TARGET)
    assert result["model"] == {"type": "logreg", "trained_at": "2026-12-01", "input_count": len(json.loads(Path(engine.__file__).with_name("model.json").read_text())["features"]), "walk_forward_accuracy": 0.7,
                               "baseline_accuracy": 0.6, "accuracy_by_confidence": BANDS}
    for prediction in result["hourly_predictions"]:
        assert prediction["forecast_delta_mw"] == pytest.approx(200 / 7, abs=0.01)
        assert prediction["deficit_probability"] == 0.75
        assert prediction["forecast_direction"] == "deficit"
        assert prediction["reason_parts"]["baseline_mw"] == 0


def test_predict_proba_is_sigmoid_and_ignores_missing_features():
    model = {"features": ["x"], "intercept": 0.0, "coef": [1.0], "mean": [0.0], "scale": [1.0]}
    assert predict_proba(model, {"x": 0.0})[0] == pytest.approx(0.5)
    assert predict_proba(model, {})[0] == pytest.approx(0.5)
    assert predict_proba(model, {"x": 2.0})[0] > 0.5
    assert predict_proba(model, {"x": -2.0})[0] < 0.5


def test_build_series_maps_epias_fields_to_hour_keys():
    series = build_series({"ptf": [{"date": "2026-12-22T03:00:00", "price": 123.0}], "yal": [{"date": "2026-12-22T03:00:00", "net": -45.0}], "system_direction": [{"date": "2026-12-22T03:00:00", "systemDirection": "FAZLA"}]})
    assert series["ptf"]["2026-12-22T03"] == 123.0
    assert series["net"]["2026-12-22T03"] == -45.0


def test_missing_hours_are_left_out_of_the_average():
    raw = _raw_with_history([70, 60, 50, 40, 30, 20, 10])
    raw["finance"]["yal"]["items"] = [i for i in raw["finance"]["yal"]["items"] if i["date"] != "2026-12-21T05:00:00"]
    predictions = engine.calculate_daily_forecast(raw, TARGET)["hourly_predictions"]
    assert predictions[5]["reason_parts"]["baseline_days"] == 6
    assert predictions[5]["forecast_delta_mw"] == 35.0
    assert predictions[6]["reason_parts"]["baseline_days"] == 7


class _Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 22, 14, 35, tzinfo=tz)


@pytest.mark.parametrize(("target", "horizons"), [(None, [1] * 16 + list(range(2, 10))), (TARGET, [1] * 24)])
def test_horizon_counts_from_the_current_hour_today_and_is_one_hour_for_a_given_date(monkeypatch, target, horizons):
    model = {"type": "logreg", "trained_at": "2026-12-01", "features": ["x"] * 31, "walk_forward": {"model": 0.7}}
    monkeypatch.setattr(engine, "datetime", _Clock)
    monkeypatch.setattr(engine, "load_model", lambda: model)
    monkeypatch.setattr(engine, "features", lambda series, hour, horizon: {})
    monkeypatch.setattr(engine, "predict_proba", lambda m, feats: (0.5, 0))
    predictions = engine.calculate_daily_forecast({}, target)["hourly_predictions"]
    assert [p["reason_parts"]["horizon_h"] for p in predictions] == horizons


def test_only_hours_with_a_published_direction_count_as_realized():
    raw = _raw_with_history([10] * 7)
    hours = [f"2026-12-22T{hour:02d}:00:00" for hour in range(24)]
    raw["finance"]["yal"]["items"] += [{"date": hour, "net": -25 if i < 14 else 0} for i, hour in enumerate(hours)]
    raw["finance"]["system_direction"]["items"] += [{"date": hour, "systemDirection": "FAZLA"} for hour in hours[:14]]
    predictions = engine.calculate_daily_forecast(raw, TARGET)["hourly_predictions"]
    assert [p["is_forecast"] for p in predictions] == [False] * 14 + [True] * 10
    assert [p["realized_delta_mw"] for p in predictions] == [-25.0] * 14 + [None] * 10
    assert {p["forecast_delta_mw"] for p in predictions} == {10.0}
