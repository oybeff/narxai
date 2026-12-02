"""Robust anomaly signals on monthly aggregates (median + MAD, per ТЗ).

1. price_jump        — this month's change vs the product's own history of changes
                       (seasonally adjusted: same-month average of previous years removed).
2. regional_outlier  — region's price vs the median of all regions for the same product & month.

Every signal carries evidence (numbers + source) and is phrased as "требует проверки",
never as a violation.

Fixes after the manual review of real signals (docs/SIGNAL_REVIEW.md, J4):
* a frozen price is not a jump: no price_jump when |change| < MIN_CHANGE_PCT, and the MAD has a
  floor (MAD_FLOOR in log points) so a near-constant history does not blow z up (bread at 5 000 sum
  for 17 months had z = -10);
* a spike and its correction are one episode: when this month undoes a spike of the previous one or
  two months, the signal says so (reversal_of / peak_period / peak_price) instead of presenting the
  return to normal as the anomaly (pumpkin, Karakalpakstan, June peak -> July -59%).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ml.factors import _season


def _mad(x: np.ndarray) -> float:
    med = np.median(x)
    return float(np.median(np.abs(x - med)) * 1.4826)


MIN_CHANGE_PCT = 0.5   # |month-on-month change| below this is never a "jump"
MAD_FLOOR = 0.01       # 1 log point: minimum spread of the history of changes


def _reversal(lp: pd.Series, t: pd.Timestamp) -> dict | None:
    """Does the move at t undo a spike that peaked at t-1 or t-2? lp = log prices (monthly)."""
    d_t = lp.get(t) - lp.get(t - pd.DateOffset(months=1)) if (t - pd.DateOffset(months=1)) in lp.index else np.nan
    if not np.isfinite(d_t):
        return None
    for k in (1, 2):
        peak = t - pd.DateOffset(months=k)
        base = peak - pd.DateOffset(months=1)
        if peak not in lp.index or base not in lp.index:
            continue
        rise = lp[peak] - lp[base]                    # the spike
        if not (np.isfinite(rise) and abs(rise) >= np.log(1.15) and np.sign(rise) != np.sign(d_t)):
            continue
        left = lp[t] - lp[base]                      # what is left of the spike now
        if left * np.sign(rise) <= abs(rise) / 2:  # at least half of the spike is gone (or overshot)
            return {"reversal_of": peak.strftime("%Y-%m"), "peak_period": peak.strftime("%Y-%m"),
                    "peak_price": round(float(np.exp(lp[peak])), 1),
                    "pre_peak_price": round(float(np.exp(lp[base])), 1),
                    "peak_change_pct": round(float(np.exp(rise) - 1) * 100, 2),
                    "note": "Эпизод: резкий скачок в {} и возврат к прежнему уровню; аномалия — месяц-пик, "
                            "а не возврат".format(peak.strftime("%Y-%m"))}
    return None


def price_jumps(prices_wide: pd.DataFrame, threshold: float, since: pd.Timestamp, min_hist: int = 24) -> list[dict]:
    lpw = np.log(prices_wide.where(prices_wide > 0))
    r = lpw.diff()
    out = []
    for pid in r.columns:
        s = r[pid]
        adj = (s - _season(s).fillna(0)).dropna()
        for t in adj.index[adj.index >= since]:
            hist = adj[adj.index < t].to_numpy()[-120:]
            if len(hist) < min_hist:
                continue
            change_pct = (np.exp(s[t]) - 1) * 100
            if abs(change_pct) < MIN_CHANGE_PCT:
                continue  # the price did not move: not a jump, whatever the seasonal norm says
            mad = max(_mad(hist), MAD_FLOOR)
            z = (adj[t] - np.median(hist)) / mad
            if abs(z) >= threshold:
                rev = _reversal(lpw[pid].dropna(), t)
                out.append({
                    "type": "price_jump", "product_id": pid, "period": t.strftime("%Y-%m"),
                    "z": round(float(z), 2), "direction": "up" if z > 0 else "down",
                    "change_pct": round((np.exp(s[t]) - 1) * 100, 2),
                    "seasonal_norm_pct": round((np.exp(s[t] - adj[t]) - 1) * 100, 2),
                    "price": round(float(prices_wide.loc[t, pid]), 1),
                    "prev_price": round(float(prices_wide[pid].shift(1).loc[t]), 1),
                    "hist_months": int(len(hist)),
                    **(rev or {}),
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
