import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research"))

import ml_walkforward_v1 as ml  # noqa: E402

SYMBOLS = ["BTC", "ETH", "SOL", "INJ", "XRP"]


def make_market(days=900, seed=0):
    rng = np.random.default_rng(seed)
    index = pd.date_range("2021-01-01", periods=days, freq="D")
    rets = rng.normal(0.0005, 0.03, size=(days, len(SYMBOLS)))
    close = pd.DataFrame(100 * np.exp(np.cumsum(rets, axis=0)),
                         index=index, columns=SYMBOLS)
    funding = pd.DataFrame(rng.normal(1e-4, 5e-5, size=close.shape) * 24,
                           index=index, columns=SYMBOLS)
    funding.iloc[:400] = np.nan  # funding history starts later
    return close, funding


def test_features_do_not_use_future_prices():
    close, funding = make_market()
    base = ml.build_features(close, funding)
    cut = close.index[600]
    shocked = close.copy()
    shocked.loc[shocked.index > cut] *= 3.0
    after = ml.build_features(shocked, funding)
    left = base.loc[base.index.get_level_values("day") <= cut, ml.FEATURES]
    right = after.loc[after.index.get_level_values("day") <= cut, ml.FEATURES]
    pd.testing.assert_frame_equal(left, right)


def test_target_is_forward_looking_and_horizon_sized():
    close, funding = make_market()
    frame = ml.build_features(close, funding)
    day = close.index[500]
    row = frame.loc[(day, "ETH")]
    fwd = close.at[close.index[500 + ml.HORIZON_DAYS], "ETH"] / close.at[day, "ETH"] - 1
    assert np.isclose(row.target * row.vol_20 * np.sqrt(ml.HORIZON_DAYS), fwd)


def test_walk_forward_only_predicts_test_years_and_embargoes(monkeypatch):
    close, funding = make_market(days=1100)
    frame = ml.build_features(close, funding)
    seen = []
    real = ml.make_models

    def spy_models():
        models = real()
        for name, model in models.items():
            original = model.fit

            def fit(x, y, _orig=original):
                seen.append(x.index.get_level_values("day").max())
                return _orig(x, y)
            model.fit = fit
        return models

    monkeypatch.setattr(ml, "make_models", spy_models)
    preds, ic = ml.walk_forward(frame, [2023])
    test_start = pd.Timestamp("2023-01-01")
    assert seen and max(seen) < test_start - pd.Timedelta(days=ml.HORIZON_DAYS)
    for p in preds.values():
        predicted_days = p.dropna().index.get_level_values("day")
        assert predicted_days.min() >= test_start
        assert predicted_days.max() < pd.Timestamp("2024-01-01")
    assert set(ic.model) == {"RIDGE", "HGB"}
