"""
First ML model on long-horizon history: walk-forward by year (research only).

Reads strategy_lab/data/market_history.db. Never touches sentinel_history.db
and never places orders.

Design (fixed before looking at results, to limit data-snooping):
  - One row per (day, symbol). Features use data up to day t close only.
  - Target: next 5-day return divided by trailing 20-day volatility.
  - Models: Ridge (linear) and HistGradientBoosting (non-linear), both
    with fixed, untuned hyperparameters.
  - Walk-forward: for each test year Y, train on all rows whose 5-day
    target window ends before Jan 1 of Y; test on year Y.
  - Position at day t close, held over day t+1:
        clip(prediction / std(train predictions), -1, 1) * vol scale
    where vol scale is the same 1%-daily vol target used in baselines_v1.
  - Costs: identical to baselines_v1 (fee, half spread, funding).
"""

import sqlite3

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

import baselines_v1 as bl

HORIZON_DAYS = 5
VOL_WINDOW = 20
FIRST_TEST_YEAR = 2022
RANDOM_STATE = 7


def build_features(close, funding):
    """Return a long DataFrame indexed by (day, symbol) with feature
    columns and the 'target' column. Every feature at day t only uses
    information available at day t close."""
    ret1 = close.pct_change()
    vol = ret1.rolling(VOL_WINDOW, min_periods=VOL_WINDOW).std()
    vol60 = ret1.rolling(60, min_periods=60).std()
    feats = {}
    for n in (1, 5, 20, 60, 120):
        feats[f"mom_{n}"] = (close / close.shift(n) - 1) / (vol * np.sqrt(n))
    feats["vol_20"] = vol
    feats["vol_ratio"] = vol / vol60
    feats["dist_high_60"] = close / close.rolling(60, min_periods=60).max() - 1
    feats["dist_low_60"] = close / close.rolling(60, min_periods=60).min() - 1
    for n in (20, 60):
        feats[f"rank_mom_{n}"] = feats[f"mom_{n}"].rank(axis=1, pct=True)
    btc = close["BTC"]
    btc_vol = btc.pct_change().rolling(VOL_WINDOW, min_periods=VOL_WINDOW).std()
    for n in (20, 60):
        btc_mom = (btc / btc.shift(n) - 1) / (btc_vol * np.sqrt(n))
        feats[f"btc_mom_{n}"] = pd.DataFrame(
            np.repeat(btc_mom.values[:, None], close.shape[1], axis=1),
            index=close.index, columns=close.columns)
    f3 = funding.rolling(3, min_periods=3).mean()
    f30 = funding.rolling(30, min_periods=20).mean()
    feats["funding_3d"] = f3
    feats["funding_30d"] = f30
    feats["funding_change"] = f3 - f30
    feats["funding_rank"] = f3.rank(axis=1, pct=True)

    fwd = close.shift(-HORIZON_DAYS) / close - 1
    feats["target"] = fwd / (vol * np.sqrt(HORIZON_DAYS))
    feats["vol_scale"] = (bl.TARGET_DAILY_VOL / vol).clip(upper=1.0)

    eligible = close.notna().cumsum() >= bl.MIN_HISTORY_DAYS
    frame = pd.concat(
        {k: v.where(eligible).stack(future_stack=True) for k, v in feats.items()},
        axis=1)
    frame.index.names = ["day", "symbol"]
    return frame.dropna(subset=["mom_120", "vol_ratio", "dist_high_60"])


FEATURES = [
    "mom_1", "mom_5", "mom_20", "mom_60", "mom_120", "vol_20", "vol_ratio",
    "dist_high_60", "dist_low_60", "rank_mom_20", "rank_mom_60",
    "btc_mom_20", "btc_mom_60", "funding_3d", "funding_30d",
    "funding_change", "funding_rank",
]


def make_models():
    return {
        "RIDGE": make_pipeline(StandardScaler(), Ridge(alpha=10.0)),
        "HGB": HistGradientBoostingRegressor(
            max_depth=3, learning_rate=0.05, max_iter=200,
            min_samples_leaf=200, l2_regularization=1.0,
            random_state=RANDOM_STATE),
    }


def prepare_x(model_name, x):
    if model_name == "RIDGE":
        # Linear model cannot use NaN: funding is missing before 2023.
        return x.fillna(0.0)
    return x


def walk_forward(frame, test_years):
    """Return {model: predictions Series indexed like frame} and an
    information-coefficient table."""
    preds = {name: pd.Series(np.nan, index=frame.index) for name in make_models()}
    ic_rows = []
    days = frame.index.get_level_values("day")
    for year in test_years:
        test_start = pd.Timestamp(f"{year}-01-01")
        test_end = pd.Timestamp(f"{year + 1}-01-01")
        # Embargo: the target window of a training row must end before
        # the test year starts.
        train_mask = (days < test_start - pd.Timedelta(days=HORIZON_DAYS)) \
            & frame.target.notna().values
        test_mask = (days >= test_start) & (days < test_end)
        if train_mask.sum() < 1000 or test_mask.sum() == 0:
            continue
        x_train = frame.loc[train_mask, FEATURES]
        y_train = frame.loc[train_mask, "target"].clip(-5, 5)
        x_test = frame.loc[test_mask, FEATURES]
        for name, model in make_models().items():
            model.fit(prepare_x(name, x_train), y_train)
            train_pred = model.predict(prepare_x(name, x_train))
            scale = train_pred.std() or 1.0
            test_pred = model.predict(prepare_x(name, x_test)) / scale
            preds[name].loc[x_test.index] = test_pred
            realized = frame.loc[test_mask, "target"]
            ok = realized.notna()
            ic = pd.Series(test_pred[ok.values]).corr(
                pd.Series(realized[ok].values), method="spearman")
            ic_rows.append({"model": name, "year": year, "ic": round(ic, 4),
                            "train_rows": int(train_mask.sum())})
    return preds, pd.DataFrame(ic_rows)


def positions_from_predictions(pred, frame, close):
    position = (pred.clip(-1, 1) * frame.vol_scale).unstack("symbol")
    return position.reindex(index=close.index, columns=close.columns)


def main():
    with sqlite3.connect(bl.DB_PATH) as conn:
        close, funding = bl.load_daily(conn)
    frame = build_features(close, funding)
    years = list(range(FIRST_TEST_YEAR, close.index.max().year + 1))
    preds, ic = walk_forward(frame, years)

    print("Out-of-sample Spearman IC (prediction vs realized 5d target):")
    print(ic.pivot(index="model", columns="year", values="ic").to_string())
    print()

    baseline_positions = bl.strategies(close, funding)
    candidates = {f"ML_{k}": positions_from_predictions(v, frame, close)
                  for k, v in preds.items()}
    for key in ("BUY_HOLD", "TREND_60", "TREND_60_VT"):
        candidates[key] = baseline_positions[key]

    test_start = pd.Timestamp(f"{FIRST_TEST_YEAR}-01-01")
    rows = []
    for name, position in candidates.items():
        position = position.copy()
        position.loc[position.index < test_start] = np.nan
        daily, turnover, _ = bl.run(position, close, funding)
        daily = daily[daily.index >= test_start]
        gross, _, _ = run_gross(position, close)
        gross = gross[gross.index >= test_start]
        rows.append({"strategy": name, "period": "OOS",
                     "gross_sharpe": bl.summarize(gross).get("sharpe"),
                     "avg_daily_turnover": round(
                         turnover[turnover.index >= test_start].mean(), 3),
                     **bl.summarize(daily)})
        for year, chunk in daily.groupby(daily.index.year):
            rows.append({"strategy": name, "period": str(year),
                         **bl.summarize(chunk)})
    table = pd.DataFrame(rows)
    print("Net Sharpe by year (out of sample, same costs as baselines):")
    print(table.pivot(index="strategy", columns="period",
                      values="sharpe").to_string())
    print()
    print(table[table.period == "OOS"].to_string(index=False))

    # Which features does the linear model lean on (last fit)?
    model = make_models()["RIDGE"]
    full = frame[frame.target.notna()]
    model.fit(prepare_x("RIDGE", full[FEATURES]), full.target.clip(-5, 5))
    coefs = pd.Series(model[-1].coef_, index=FEATURES).sort_values()
    print()
    print("Ridge coefficients (standardized, fit on all data, descriptive only):")
    print(coefs.round(4).to_string())


def run_gross(position, close):
    zero = pd.DataFrame(0.0, index=close.index, columns=close.columns)
    saved = bl.FEE_PER_SIDE_PCT, bl.INJECTIVE_SPREAD_PCT, bl.DEFAULT_SPREAD_PCT
    bl.FEE_PER_SIDE_PCT, bl.INJECTIVE_SPREAD_PCT, bl.DEFAULT_SPREAD_PCT = 0.0, {}, 0.0
    try:
        return bl.run(position, close, zero)
    finally:
        bl.FEE_PER_SIDE_PCT, bl.INJECTIVE_SPREAD_PCT, bl.DEFAULT_SPREAD_PCT = saved


if __name__ == "__main__":
    main()
