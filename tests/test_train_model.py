# Quick offline checks for the training pipeline

from collections import defaultdict
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("sklearn")

from app import model  # noqa: E402
from scripts import train_model as train  # noqa: E402


def _history(target, *, as_of=None):
    # build fake 10-day history; swap values for hours not yet published at `as_of`
    items = defaultdict(list)
    start = target.replace(hour=0) - timedelta(days=9)

    for i in range(10 * 24):
        hour = start + timedelta(hours=i)
        date = hour.isoformat()

        # day-ahead stays static
        items["ptf"].append({"date": date, "price": 50 + hour.hour})
        items["load_estimation"].append({"date": date, "lep": 100})
        items["dpp"].append({
            "date": date,
            "toplam": 90,
            "gunes": 5,
            "ruzgar": 10,
            "dogalgaz": 15,
            "barajli": 20,
            "akarsu": 10,
            "ithalKomur": 20,
            "linyit": 10,
        })

        # simulate lag: 6h for net/price data, 2h for physical readings
        late_net = as_of is not None and hour + timedelta(hours=6) > as_of
        late_phys = as_of is not None and hour + timedelta(hours=2) > as_of

        items["system_direction"].append({
            "date": date,
            "systemDirection": "FAZLA" if late_net else "AÇIK",
        })
        items["yal"].append({"date": date, "net": -i - 1 if late_net else i + 1})
        items["smf"].append({"date": date, "systemMarginalPrice": 500 if late_net else 60})

        items["realtime_consumption"].append({
            "date": date,
            "consumption": 300 if late_phys else 105,
        })
        items["realtime_generation"].append({
            "date": date,
            "total": 120 if late_phys else 91,
            "sun": 10 if late_phys else 5,
            "wind": 40 if late_phys else 11,
        })

    return model.build_series(items)


@pytest.mark.parametrize("k", train.HORIZONS)
def test_training_inputs_ignore_unpublished_observations(monkeypatch, k):
    target = datetime(2026, 1, 10, 12)
    cutoff = target - timedelta(hours=k)

    monkeypatch.setattr(train, "HORIZONS", [k])

    X, y, _ = train.rows(_history(target), [target])
    X_dirty, y_dirty, _ = train.rows(_history(target, as_of=cutoff), [target])

    # target flips, so we know the fake late data actually landed
    assert y.tolist() == [1]
    assert y_dirty.tolist() == [0]

    assert X.shape == (1, len(model.FEATURES))

    # features shouldn't leak anything published after the cutoff
    np.testing.assert_array_equal(X_dirty, X)


@pytest.fixture
def training_rows():
    # Three observations per month, with both directions in every training window.
    months = np.repeat([202601, 202602, 202603, 202604, 202605, 202606], 3)
    X = np.random.default_rng(42).normal(size=(len(months), len(model.FEATURES)))
    y = np.tile([0, 1, 1], 6)
    return X, y, months


def test_walk_forward_trains_only_on_earlier_months(training_rows):
    X, y, months = training_rows
    with patch.object(train, "fit", wraps=train.fit) as fit:
        report = train.walk_forward(X, y, months)

    assert [row["month"] for row in report["monthly"]] == [202605, 202606]
    assert fit.call_count == 2

    # May uses January-April. Only the June fit may include May.
    for call, stop in zip(fit.call_args_list, [12, 15]):
        np.testing.assert_array_equal(call.args[0], X[:stop])
        np.testing.assert_array_equal(call.args[1], y[:stop])


@pytest.mark.parametrize("prob, actual, low, high, accuracy", [
    (0.30, 0, 0.70, 1.00, 1.0),  # 70% confident in surplus
    (0.50, 0, 0.50, 0.55, 1.0),
    (0.55, 1, 0.55, 0.60, 1.0),
    (0.60, 0, 0.60, 0.70, 0.0),
    (0.70, 1, 0.70, 1.00, 1.0),
    (1.00, 1, 0.70, 1.00, 1.0),
])
def test_confidence_counts_each_boundary_once(prob, actual, low, high, accuracy):
    bands = train.accuracy_by_confidence(np.array([prob]), np.array([actual]))
    assert bands == [{"from": low, "to": high, "n": 1, "accuracy": accuracy}]


def test_exported_model_matches_sklearn(training_rows, tmp_path, monkeypatch):
    # Redirect model output to a temp file and stub CLI args
    model_file = tmp_path / "model.json"
    monkeypatch.setattr(train, "MODEL_PATH", model_file)
    monkeypatch.setattr(model, "MODEL_PATH", model_file)
    monkeypatch.setattr("sys.argv", ["train_model.py"])

    # Run the training pipeline using our fixture data instead of pulling live data
    with (
        patch.object(train, "pull", return_value={}),
        patch.object(train, "rows", return_value=training_rows),
    ):
        train.main()

    exported = model.load_model()
    assert exported is not None

    # Train a reference sklearn model on the exact same data
    X, y, _ = training_rows
    scaler, clf = train.fit(X, y)

    # Compare predictions on a few random synthetic rows
    rng = np.random.default_rng(7)
    samples = rng.normal(size=(5, len(model.FEATURES)))
    expected_probs = clf.predict_proba(scaler.transform(samples))[:, 1]

    for row, expected_prob in zip(samples, expected_probs):
        features = dict(zip(model.FEATURES, row))
        actual_prob, missing_count = model.predict_proba(exported, features)

        assert missing_count == 0
        # Tolerance accounts for 6-decimal rounding in the exported JSON
        assert actual_prob == pytest.approx(expected_prob, abs=1e-5)


def test_fit_alpha_matches_the_old_c():
    from sklearn.linear_model import LogisticRegression

    rng = np.random.default_rng(0)
    X = rng.normal(size=(200, len(model.FEATURES)))
    y = (X[:, 0] + X[:, 1] > 0).astype(int)

    scaler, clf = train.fit(X, y)
    old = LogisticRegression(max_iter=5000, C=train.C_REG)
    old.fit(scaler.transform(X), y)

    np.testing.assert_allclose(clf.coef_, old.coef_)
    np.testing.assert_allclose(clf.intercept_, old.intercept_)
