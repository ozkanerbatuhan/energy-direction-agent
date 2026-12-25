# Quick offline checks for the training pipeline

from collections import defaultdict
from datetime import datetime, timedelta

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
