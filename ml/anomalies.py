"""Robust anomaly signals on monthly aggregates (median + MAD, per ТЗ).

1. price_jump        — this month's change vs the product's own history of changes
                       (seasonally adjusted: same-month average of previous years removed).
2. regional_outlier  — region's price vs the median of all regions for the same product & month.

Every signal carries evidence (numbers + source) and is phrased as "требует проверки",
never as a violation.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ml.factors import _season


def _mad(x: np.ndarray) -> float:
    med = np.median(x)
    return float(np.median(np.abs(x - med)) * 1.4826)


def price_jumps(prices_wide: pd.DataFrame, threshold: float, since: pd.Timestamp, min_hist: int = 24) -> list[dict]:
    r = np.log(prices_wide.where(prices_wide > 0)).diff()
    out = []
    for pid in r.columns:
        s = r[pid]
        adj = (s - _season(s).fillna(0)).dropna()
        for t in adj.index[adj.index >= since]:
            hist = adj[adj.index < t].to_numpy()[-120:]
            if len(hist) < min_hist:
                continue
            mad = _mad(hist) or 1e-9
            z = (adj[t] - np.median(hist)) / mad
            if abs(z) >= threshold:
                out.append({
                    "type": "price_jump", "product_id": pid, "period": t.strftime("%Y-%m"),
                    "z": round(float(z), 2), "direction": "up" if z > 0 else "down",
                    "change_pct": round((np.exp(s[t]) - 1) * 100, 2),
                    "seasonal_norm_pct": round((np.exp(s[t] - adj[t]) - 1) * 100, 2),
                    "price": round(float(prices_wide.loc[t, pid]), 1),
                    "prev_price": round(float(prices_wide[pid].shift(1).loc[t]), 1),
                    "hist_months": int(len(hist)),
                })
    return out


def regional_outliers(panel: pd.DataFrame, threshold: float, since: pd.Timestamp, national: str,
                      min_excess: float = 0.10, hist_months: int = 36) -> list[dict]:
    """Region premium vs the median of regions, compared with THE SAME region's usual premium.

    Tashkent is structurally pricier — that is not a signal. A signal is when the premium
    jumps well above its own history: z = (prem(t) - median(prem_hist)) / MAD(prem_hist).
    """
    p = panel[panel["region"] != national]
    lp = np.log(p.pivot_table(index=["product_id", "period"], columns="region", values="price"))
    med = lp.median(axis=1)
    n_reg = lp.notna().sum(axis=1)
    prem = lp.sub(med, axis=0)
    prem = prem[n_reg >= 8]
    out = []
    for pid, g in prem.groupby(level="product_id"):
        g = g.droplevel("product_id").sort_index()
        for reg in g.columns:
            s = g[reg].dropna()
            for t in s.index[s.index >= since]:
                hist = s[(s.index < t)].to_numpy()[-hist_months:]
                if len(hist) < 12:
                    continue
                usual = float(np.median(hist))
                mad = _mad(hist) or 1e-9
                z = (s[t] - usual) / mad
                excess = np.exp(s[t] - usual) - 1
                if z >= threshold and excess >= min_excess:
                    out.append({
                        "type": "regional_outlier", "product_id": pid, "region": reg,
                        "period": t.strftime("%Y-%m"), "z": round(float(z), 2),
                        "price": round(float(np.exp(lp.loc[(pid, t), reg])), 1),
                        "regions_median": round(float(np.exp(med.loc[(pid, t)])), 1),
                        "premium_pct": round((np.exp(s[t]) - 1) * 100, 2),
                        "usual_premium_pct": round((np.exp(usual) - 1) * 100, 2),
                        "excess_premium_pct": round(excess * 100, 2),
                        "n_regions": int(n_reg.loc[(pid, t)]),
                    })
    return out
