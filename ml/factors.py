"""Factor decomposition of price growth + "growth without factors" detector.

For every (region, product) monthly series we model the log price change

    r(t) - season(t) = a + b1*usd(t) + b2*usd(t-1) + b3*market(t) + e(t)

(season enters as a fixed offset: pooled out-of-sample R² 0.65 national vs 0.52 with a free
 season coefficient — see docs/METHODOLOGY.md)

  usd     — Δlog official USD/UZS rate (CBU): imported goods, fuel, feed, fertiliser pass-through
  market  — median Δlog of ALL OTHER products in the same region (general food inflation:
            wages, energy, transport, money supply — everything that lifts all prices at once)
  season  — average change of THIS product in the same calendar month in PREVIOUS years only
            (harvest / winter storage cycle)
  a       — the product's own long-run drift (structural trend)
  e(t)    — what the factors do NOT explain  ->  candidate for artificial / unjustified increase

Models are refit every January on data strictly BEFORE that year (expanding window), so e(t)
is out-of-sample: the model never saw the month it judges. No future leakage.

A rise is flagged "рост без объясняющих факторов" when the out-of-sample residual is a robust
outlier: z = (e - median(e_train)) / (1.4826 * MAD(e_train)) >= threshold AND the price went up.
This is a SIGNAL for a specialist, never a legal finding.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

FEATURES = ["usd0", "usd1", "market"]  # season = fixed offset
FACTOR_LABELS = {
    "trend": "Собственный тренд товара",
    "usd": "Курс USD/UZS (ЦБ)",
    "market": "Общий рост цен на продукты",
    "season": "Сезонность",
    "unexplained": "Не объяснено факторами",
}
MIN_TRAIN = 24
RIDGE = 1e-3


@dataclass
class FitResult:
    frame: pd.DataFrame  # period-indexed: r, pred, resid, z, contrib_*
    coefs: dict          # year -> coefficient dict


def _season(r: pd.Series) -> pd.Series:
    """Seasonal effect of the calendar month, using strictly previous observations.

    = (mean change in the same month of previous years) - (mean change over all previous months).
    Centred so that the product's drift stays in the trend term and is not mislabelled as season.
    """
    df = pd.DataFrame({"r": r, "m": r.index.month})
    same_month = df.groupby("m")["r"].transform(lambda s: s.expanding().mean().shift(1))
    overall = df["r"].expanding().mean().shift(1)
    return same_month - overall


def design(prices_wide: pd.DataFrame, fac: pd.DataFrame) -> dict[str, pd.DataFrame]:
    logp = np.log(prices_wide.where(prices_wide > 0))
    r = logp.diff()
    usd = fac["usd_dlog"].reindex(r.index)
    out = {}
    for pid in r.columns:
        market = r.drop(columns=pid).median(axis=1, skipna=True)
        d = pd.DataFrame({
            "r": r[pid], "usd0": usd, "usd1": usd.shift(1), "market": market,
            # first year has no past same-month data -> no seasonal prior (0), keeps short series usable
            "season": _season(r[pid]).fillna(0.0),
        })
        out[pid] = d
    return out


def _robust_z(x: np.ndarray, ref: np.ndarray) -> np.ndarray:
    med = np.median(ref)
    mad = np.median(np.abs(ref - med)) * 1.4826
    if mad < 1e-9:
        mad = np.std(ref) or 1e-9
    return (x - med) / mad


def fit_series(d: pd.DataFrame) -> FitResult | None:
    d = d.dropna()
    if len(d) < MIN_TRAIN + 6:  # >= 30 monthly changes
        return None
    years = sorted(set(d.index.year))
    frames, coefs = [], {}
    for y in years:
        train = d[d.index.year < y]
        test = d[d.index.year == y]
        if len(train) < MIN_TRAIN or test.empty:
            continue
        X = np.column_stack([np.ones(len(train)), train[FEATURES].to_numpy()])
        A = X.T @ X + RIDGE * len(train) * np.eye(X.shape[1])
        y_tr = (train["r"] - train["season"]).to_numpy()
        beta = np.linalg.solve(A, X.T @ y_tr)
        resid_train = y_tr - X @ beta
        Xt = np.column_stack([np.ones(len(test)), test[FEATURES].to_numpy()])
        pred = Xt @ beta + test["season"].to_numpy()
        f = pd.DataFrame(index=test.index)
        f["r"] = test["r"]
        f["pred"] = pred
        f["resid"] = test["r"] - pred
        f["z"] = _robust_z(f["resid"].to_numpy(), resid_train)
        f["contrib_trend"] = beta[0]
        f["contrib_usd"] = beta[1] * test["usd0"] + beta[2] * test["usd1"]
        f["contrib_market"] = beta[3] * test["market"]
        f["contrib_season"] = test["season"]
        f["contrib_unexplained"] = f["resid"]
        frames.append(f)
        coefs[y] = {"trend": beta[0], "usd0": beta[1], "usd1": beta[2], "market": beta[3], "season": 1.0,
                    "resid_mad": float(np.median(np.abs(resid_train - np.median(resid_train))) * 1.4826),
                    "n_train": len(train)}
    if not frames:
        return None
    return FitResult(pd.concat(frames).sort_index(), coefs)


def fit_region(prices_wide: pd.DataFrame, fac: pd.DataFrame) -> dict[str, FitResult]:
    res = {}
    for pid, d in design(prices_wide, fac).items():
        fr = fit_series(d)
        if fr:
            res[pid] = fr
    return res


def decompose(fr: FitResult, months: int = 12, end: pd.Timestamp | None = None) -> dict | None:
    """Split total % change over the window into factor contributions (percentage points)."""
    f = fr.frame
    if end is not None:
        f = f[f.index <= end]
    w = f.tail(months)
    if len(w) < max(3, months // 2):
        return None
    total_log = float(w["r"].sum())
    total_pct = (np.exp(total_log) - 1) * 100
    parts = {k: float(w[f"contrib_{k}"].sum()) for k in FACTOR_LABELS}
    scale = total_pct / total_log if abs(total_log) > 1e-6 else 100.0
    contribs = [{"factor": k, "label": FACTOR_LABELS[k], "pp": round(v * scale, 2)} for k, v in parts.items()]
    explained_share = 1 - abs(parts["unexplained"]) / (sum(abs(v) for v in parts.values()) or 1)
    return {
        "from": w.index[0].strftime("%Y-%m"), "to": w.index[-1].strftime("%Y-%m"), "months": len(w),
        "total_change_pct": round(total_pct, 2), "contributions": contribs,
        "explained_share": round(explained_share, 3),
        "model_fit_r2_oos": (r2 := _r2(f)),
        # per-product fit: below 0.3 the split into factors is only indicative (pooled R2 is in /api/factors)
        "reliability": "обычная" if r2 >= 0.3 else
        "низкая: для этого товара модель объясняет цену плохо, разложение ориентировочное",
    }


def _r2(f: pd.DataFrame) -> float:
    ss_res = float((f["resid"] ** 2).sum())
    ss_tot = float(((f["r"] - f["r"].mean()) ** 2).sum())
    return round(1 - ss_res / ss_tot, 3) if ss_tot > 0 else 0.0


def unexplained_signals(fr: FitResult, threshold: float, since: pd.Timestamp) -> list[dict]:
    f = fr.frame[fr.frame.index >= since]
    out = []
    for t, row in f.iterrows():
        if row["z"] >= threshold and row["r"] > 0:
            out.append({
                "period": t.strftime("%Y-%m"),
                "change_pct": round((np.exp(row["r"]) - 1) * 100, 2),
                "expected_pct": round((np.exp(row["pred"]) - 1) * 100, 2),
                "unexplained_pct": round((np.exp(row["resid"]) - 1) * 100, 2),
                "z": round(float(row["z"]), 2),
                "factors_pp": {
                    "trend": round(row["contrib_trend"] * 100, 2), "usd": round(row["contrib_usd"] * 100, 2),
                    "market": round(row["contrib_market"] * 100, 2), "season": round(row["contrib_season"] * 100, 2),
                },
            })
    return out


def pooled_r2(fits: dict[str, FitResult]) -> float | None:
    """Out-of-sample R² over all products of a region (model quality shown in the UI)."""
    if not fits:
        return None
    f = pd.concat([fr.frame for fr in fits.values()])
    return _r2(f)
