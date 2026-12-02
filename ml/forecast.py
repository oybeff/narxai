"""Price forecast: direct CatBoost models per horizon + baselines + rolling backtest + scenarios.

Horizons 1/3/6/12 months are modelled DIRECTLY: target = log(p[t+h] / p[t]), features known at t only.
Rolling-origin backtest (train rows need t+h <= origin) compares:
  naive        p[t+h] = p[t]
  snaive_drift p[t+h] = p[t] * p[t+h-12] / p[t-12]        (seasonal naive with drift)
  catboost     global model over all products and regions
Best method per horizon by WAPE is used for the forecast. Interval = backtest log-error quantiles.

Beyond 12 months there is no validated model -> SCENARIOS (kind='scenario'), built from the
product's 3-year trend and the factor elasticities from ml.factors:
  base         — trend continues
  devaluation  — USD/UZS +20% over the year (pass-through via the product's USD elasticity)
  high_infl    — general food inflation +5 pp/year above trend (via market elasticity)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

HORIZONS = [1, 3, 6, 12]
CAT_FEATURES = ["product_id", "region"]
MIN_HISTORY = 24  # months; agrees with ml.factors.MIN_TRAIN
LONG_HORIZON = 12  # from this horizon on: market/CPI features and target clipping


def _region_returns(p: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """region -> (period x product) matrix of Δlog price, for the `market` feature."""
    out = {}
    for reg, g in p.groupby("region", sort=False):
        w = g.pivot_table(index="period", columns="product_id", values="price").sort_index().asfreq("MS")
        out[reg] = np.log(w.where(w > 0)).diff()
    return out


WEEKLY_COLS = ["wk_ret_1w", "wk_ret_4w", "wk_end_vs_mean", "wk_gap"]


def weekly_month_features(weekly: pd.DataFrame) -> dict[tuple[str, str], pd.DataFrame]:
    """NarxStat weekly prices -> per (product, region) monthly features, using ONLY weeks dated inside
    month t for month t (the same information date as the SIAT monthly value: no look-ahead).

      wk_ret_1w       last week's log change (as of the last week of month t)
      wk_ret_4w       log change over the last 4 weeks
      wk_end_vs_mean  last week of t vs the mean of t's weeks: SIAT is a monthly average, the end-of-month
                      level says where the next month starts
      wk_gap          mean of t's weeks vs the SIAT price of t (two official sources drifting apart)
    """
    out = {}
    w = weekly.copy()
    w["t"] = pd.to_datetime(w["observed_at"])
    for (pid, reg), g in w.groupby(["product_id", "region"], sort=False):
        s = g.set_index("t")["price"].sort_index()
        s = s[~s.index.duplicated()]
        ls = np.log(s.where(s > 0))
        f = pd.DataFrame({"wk_ret_1w": (ls - ls.shift(1)).resample("MS").last(),
                          "wk_ret_4w": (ls - ls.shift(4)).resample("MS").last(),
                          "wk_last": ls.resample("MS").last(),
                          "wk_mean": np.log(s.resample("MS").mean())})
        f["wk_end_vs_mean"] = f["wk_last"] - f["wk_mean"]
        out[(pid, reg)] = f
    return out


def make_features(panel: pd.DataFrame, fac: pd.DataFrame, weekly: pd.DataFrame | None = None) -> pd.DataFrame:
    """panel: product_id, region, period, price  (monthly). Adds features + future targets.
    weekly (optional): NarxStat rows product_id (= SIAT canonical id), region, observed_at, price."""
    wk = weekly_month_features(weekly) if weekly is not None and len(weekly) else {}
    p = panel[["product_id", "region", "period", "price"]].copy()
    p = p[p["price"] > 0].sort_values(["product_id", "region", "period"])
    reg_returns = _region_returns(p)
    full = []
    for (pid, reg), g in p.groupby(["product_id", "region"], sort=False):
        g = g.set_index("period").asfreq("MS")
        g["product_id"] = g["product_id"].ffill().bfill()
        g["region"] = g["region"].ffill().bfill()
        lp = np.log(g["price"])
        r = lp.diff()
        f = pd.DataFrame(index=g.index)
        f["product_id"], f["region"], f["price"] = g["product_id"], g["region"], g["price"]
        f["n_obs"] = g["price"].notna().cumsum()
        for k in (1, 2, 3, 6, 12):
            f[f"ret_l{k}"] = lp - lp.shift(k)
        f["vol12"] = r.rolling(12, min_periods=6).std()
        f["dev12"] = lp - lp.rolling(12, min_periods=6).mean()
        # general food inflation around this product: median Δlog of the OTHER products of the
        # region (same definition as ml.factors). Month t is observed at t -> no future leakage.
        market = reg_returns[reg].drop(columns=pid, errors="ignore").median(axis=1, skipna=True).reindex(f.index)
        f["market"] = market
        f["market_l1"] = market.shift(1)
        f["market_l2"] = market.shift(2)
        f["market_3m"] = market.rolling(3).sum()
        wf = wk.get((pid, reg))
        if wf is not None:
            wf = wf.reindex(f.index)
            for c in ("wk_ret_1w", "wk_ret_4w", "wk_end_vs_mean"):
                f[c] = wf[c]
            f["wk_gap"] = wf["wk_mean"] - lp
        else:
            for c in WEEKLY_COLS:
                f[c] = np.nan
        for h in HORIZONS:
            f[f"y_h{h}"] = lp.shift(-h) - lp
            # last year's move over the same future window: log p[t+h-12] - log p[t-12]
            f[f"seas_h{h}"] = lp.shift(12 - h) - lp.shift(12)
        full.append(f)
    X = pd.concat(full)
    X["month"] = X.index.month
    usd = fac["usd_dlog"]
    X["usd_3m"] = usd.rolling(3).sum().reindex(X.index).to_numpy()
    X["usd_12m"] = usd.rolling(12).sum().reindex(X.index).to_numpy()
    # CPI, % to previous month, SIAT dataset 1286 (only from 2021; NaN before — CatBoost handles it).
    # Shifted one month: the CPI of month t is published during t+1, so at t only t-1 is known.
    cpi = np.log(fac["cpi_mom"].astype(float) / 100).shift(1)
    X["cpi_l1"] = cpi.reindex(X.index).to_numpy()
    X["cpi_3m"] = cpi.rolling(3).sum().reindex(X.index).to_numpy()
    X["cpi_12m"] = cpi.rolling(12).sum().reindex(X.index).to_numpy()
    return X.reset_index(names="period")


# NarxStat weekly features (CatBoost treats NaN = series without weekly data). Used only where the
# A/B backtest (python -m ml.eval_weekly) shows a gain: h=1 WAPE 2.37% -> 2.17%, h=12 12.68% -> 12.33%;
# at h=3 (5.47% -> 5.79%) and h=6 (9.40% -> 9.96%) they hurt, so they are off there.
WEEKLY_HORIZONS = {1, 12}


def feature_cols(h: int) -> list[str]:
    """Market and CPI features are used only at h=12: they help there (WAPE 12.07% -> 11.74%)
    and hurt the short horizons slightly (h=1 2.42% -> 2.48%). See docs/METHODOLOGY.md."""
    cols = CAT_FEATURES + ["ret_l1", "ret_l2", "ret_l3", "ret_l6", "ret_l12", "vol12", "dev12",
                           f"seas_h{h}", "month", "usd_3m", "usd_12m"]
    if h >= LONG_HORIZON:
        cols += ["market", "market_l1", "market_l2", "market_3m", "cpi_l1", "cpi_3m", "cpi_12m"]
    if h in WEEKLY_HORIZONS:
        cols += WEEKLY_COLS
    return cols


def _fit(train: pd.DataFrame, h: int, iterations: int = 400):
    from catboost import CatBoostRegressor

    cols = feature_cols(h)
    # target clipping (1/99 percentiles of the training target) was tried at h=12 and made WAPE
    # worse — 11.74% -> 12.07%: it teaches the model to under-shoot exactly the large moves that
    # dominate WAPE. See docs/METHODOLOGY.md.
    m = CatBoostRegressor(iterations=iterations, depth=6, learning_rate=0.06, loss_function="MAE",
                          verbose=False, random_seed=7, thread_count=-1, allow_writing_files=False)
    m.fit(train[cols], train[f"y_h{h}"], cat_features=CAT_FEATURES)
    return m


def _wape(actual: np.ndarray, pred: np.ndarray) -> float:
    return float(np.abs(actual - pred).sum() / np.abs(actual).sum())


def backtest(X: pd.DataFrame, origins: list[pd.Timestamp], iterations: int = 400) -> tuple[dict, dict]:
    """Returns metrics[h][method] and log-error samples[h][method]."""
    metrics, errors = {}, {}
    for h in HORIZONS:
        rows = {"naive": [], "snaive_drift": [], "catboost": [], "actual": []}
        for o in origins:
            train = X[(X["period"] + pd.DateOffset(months=h) <= o)].dropna(subset=[f"y_h{h}", "ret_l1"])
            test = X[(X["period"] == o)].dropna(subset=[f"y_h{h}", "ret_l1"])
            if len(train) < 500 or test.empty:
                continue
            m = _fit(train, h, iterations)
            p0 = test["price"].to_numpy()
            actual = p0 * np.exp(test[f"y_h{h}"].to_numpy())
            seas = test[f"seas_h{h}"].fillna(0).to_numpy()
            rows["actual"].append(actual)
            rows["naive"].append(p0)
            rows["snaive_drift"].append(p0 * np.exp(seas))
            rows["catboost"].append(p0 * np.exp(m.predict(test[feature_cols(h)])))
        if not rows["actual"]:
            continue
        a = np.concatenate(rows["actual"])
        metrics[h], errors[h] = {}, {}
        for meth in ("naive", "snaive_drift", "catboost"):
            pr = np.concatenate(rows[meth])
            metrics[h][meth] = {"MAE_uzs": round(float(np.abs(a - pr).mean()), 1), "WAPE": round(_wape(a, pr), 4),
                                "n": int(len(a))}
            errors[h][meth] = np.log(a / pr)
        metrics[h]["best"] = min(("naive", "snaive_drift", "catboost"), key=lambda k: metrics[h][k]["WAPE"])
        metrics[h]["origins"] = [o.strftime("%Y-%m") for o in origins]
    return metrics, errors


def forecast_all(X: pd.DataFrame, metrics: dict, errors: dict, iterations: int = 400) -> pd.DataFrame:
    """Final forecast from the last observed month of every series, horizons 1..12 (log-interpolated).

    Series with < MIN_HISTORY observed months are skipped: no forecast row -> GET /api/forecast
    reports status=unavailable with a reason, instead of a prediction built on too little history.
    """
    last = X.dropna(subset=["ret_l1"])
    last = last[last["n_obs"] >= MIN_HISTORY]
    last = last.sort_values("period").groupby(["product_id", "region"]).tail(1)
    preds = {0: np.zeros(len(last))}
    q = {}
    for h in HORIZONS:
        if h not in metrics:
            continue
        best = metrics[h]["best"]
        if best == "catboost":
            train = X.dropna(subset=[f"y_h{h}", "ret_l1"])
            preds[h] = _fit(train, h, iterations).predict(last[feature_cols(h)])
        elif best == "snaive_drift":
            preds[h] = last[f"seas_h{h}"].fillna(0).to_numpy()
        else:
            preds[h] = np.zeros(len(last))
        e = errors[h][best]
        q[h] = (float(np.quantile(e, 0.1)), float(np.quantile(e, 0.9)), best)
    hs = sorted(preds)
    rows = []
    p0 = last["price"].to_numpy()
    for step in range(1, 13):
        lo_h = max(x for x in hs if x <= step)
        hi_h = min((x for x in hs if x >= step), default=lo_h)
        wgt = 0 if hi_h == lo_h else (step - lo_h) / (hi_h - lo_h)
        lg = preds[lo_h] * (1 - wgt) + preds[hi_h] * wgt
        qh = q[hi_h] if hi_h in q else q[max(q)]
        for i, (_, r) in enumerate(last.iterrows()):
            rows.append({
                "product_id": r["product_id"], "region": r["region"],
                "period": (r["period"] + pd.DateOffset(months=step)).strftime("%Y-%m-01"),
                "horizon": step, "kind": "model", "scenario": "model", "method": qh[2],
                "p50": float(p0[i] * np.exp(lg[i])),
                "p10": float(p0[i] * np.exp(lg[i] + qh[0] * np.sqrt(step / hi_h))),
                "p90": float(p0[i] * np.exp(lg[i] + qh[1] * np.sqrt(step / hi_h))),
            })
    return pd.DataFrame(rows)


def scenarios(model_fc: pd.DataFrame, panel: pd.DataFrame, elasticities: dict, until_months: int = 36) -> pd.DataFrame:
    """Extend each series from month 12 to `until_months` under 3 scenarios. elasticities[(region,pid)] = {usd, market}."""
    out = []
    for (pid, reg), g in model_fc.groupby(["product_id", "region"]):
        g = g.sort_values("horizon")
        end = g.iloc[-1]
        hist = panel[(panel["product_id"] == pid) & (panel["region"] == reg)].set_index("period")["price"].sort_index()
        hist = hist[hist > 0]
        if len(hist) < 48:
            continue
        g3 = float(np.log(hist.iloc[-12:].mean() / hist.iloc[-48:-36].mean()) / 3)  # avg annual log growth, 3y
        g3 = float(np.clip(g3, -0.10, 0.35))
        el = elasticities.get((reg, pid), {"usd": 0.2, "market": 0.8})
        spread12 = float(np.log(end["p90"] / end["p10"]))
        shocks = {"base": 0.0, "devaluation": el["usd"] * np.log(1.20), "high_infl": el["market"] * 0.05}
        for sc, shock in shocks.items():
            for step in range(13, until_months + 1):
                yrs = (step - 12) / 12
                lg = g3 * yrs + shock * yrs
                half = spread12 / 2 * np.sqrt(step / 12)
                p50 = end["p50"] * np.exp(lg)
                out.append({"product_id": pid, "region": reg,
                            "period": (pd.Timestamp(end["period"]) + pd.DateOffset(months=step - 12)).strftime("%Y-%m-01"),
                            "horizon": step, "kind": "scenario", "scenario": sc, "method": "trend+elasticity",
                            "p50": float(p50), "p10": float(p50 * np.exp(-half)), "p90": float(p50 * np.exp(half))})
    return pd.DataFrame(out)
