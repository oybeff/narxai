"""Weekly signals on NarxStat prices (official weekly averages by region, since 2021-01).

weekly_jump: this week's change vs the series' own history of weekly changes, seasonally adjusted
(median change of the same calendar weeks, ±1, in earlier years), robust z with a MAD floor.
Raised only when the move is real (|change| >= MIN_WEEK_CHANGE_PCT). Each signal also says whether
the other regions moved the same week (peers_median_change_pct): a jump in one region only is a
local signal, a jump everywhere is a market-wide move.

Kept apart from the monthly SIAT detector (ТЗ: weekly and monthly series are never mixed).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

NATIONAL = "Республика Узбекистан"
MIN_WEEK_CHANGE_PCT = 3.0
MAD_FLOOR = 0.005  # 0.5 log points per week
MIN_HIST = 52


def _mad(x: np.ndarray) -> float:
    return float(np.median(np.abs(x - np.median(x))) * 1.4826)


def weekly_wide(weekly: pd.DataFrame, product_id: str) -> pd.DataFrame:
    """date x region matrix of prices for one product."""
    w = weekly[weekly["product_id"] == product_id].copy()
    w["t"] = pd.to_datetime(w["observed_at"])
    return w.pivot_table(index="t", columns="region", values="price").sort_index()


def _seasonal_norm(r: pd.Series) -> pd.Series:
    """Median change of the same ISO week (±1) in EARLIER years only (no look-ahead)."""
    wk = r.index.isocalendar().week.astype(int).to_numpy()
    yr = r.index.year.to_numpy()
    vals = r.to_numpy()
    norm = np.zeros(len(r))
    cache: dict[tuple[int, int], float] = {}
    for i, (y, k) in enumerate(zip(yr, wk)):
        key = (int(y), int(k))
        if key not in cache:
            near = np.isin((wk - k) % 52, [0, 1, 51])
            v = vals[(yr < y) & near]
            v = v[np.isfinite(v)]
            cache[key] = float(np.median(v)) if len(v) >= 3 else 0.0
        norm[i] = cache[key]
    return pd.Series(norm, index=r.index)


def weekly_jumps(weekly: pd.DataFrame, names: dict[str, str], threshold: float = 3.5,
                 last_weeks: int = 8, region: str | None = None) -> list[dict]:
    out = []
    for pid in sorted(weekly["product_id"].dropna().unique()):
        W = weekly_wide(weekly, pid)
        if W.empty:
            continue
        R = np.log(W.where(W > 0)).diff()
        recent = R.index[-last_weeks:]
        for reg in W.columns:
            if region and reg != region:
                continue
            r = R[reg].dropna()
            if len(r) < MIN_HIST + 4:
                continue
            adj = r - _seasonal_norm(r)
            for t in [x for x in recent if x in adj.index]:
                chg = (np.exp(r[t]) - 1) * 100
                if abs(chg) < MIN_WEEK_CHANGE_PCT:
                    continue
                hist = adj[adj.index < t].to_numpy()[-156:]
                if len(hist) < MIN_HIST:
                    continue
                z = (adj[t] - np.median(hist)) / max(_mad(hist), MAD_FLOOR)
                if abs(z) < threshold:
                    continue
                peers = R.loc[t].drop(labels=[reg, NATIONAL], errors="ignore").dropna()
                peer_chg = float((np.exp(peers.median()) - 1) * 100) if len(peers) else None
                local = peer_chg is not None and abs(peer_chg) < abs(chg) / 3
                prev_t = W[reg].loc[:t].dropna().index[-2]
                out.append({
                    "type": "weekly_jump", "product_id": pid, "name": names.get(pid, pid), "region": reg,
                    "week": t.date().isoformat(), "z": round(float(z), 2), "direction": "up" if chg > 0 else "down",
                    "change_pct": round(chg, 2), "price": round(float(W.at[t, reg]), 0),
                    "prev_price": round(float(W.at[prev_t, reg]), 0), "prev_week": prev_t.date().isoformat(),
                    "seasonal_norm_pct": round(float(np.exp(r[t] - adj[t]) - 1) * 100, 2),
                    "peers_median_change_pct": round(peer_chg, 2) if peer_chg is not None else None,
                    "scope": "local" if local else "market-wide",
                    "severity": "high" if abs(z) >= 6 and local else "medium",
                    "source": "NarxStat weekly (narx.stat.uz)",
                })
    return sorted(out, key=lambda s: (s["week"], abs(s["z"])), reverse=True)


def weekly_latest(weekly: pd.DataFrame, names: dict[str, str], region: str = NATIONAL) -> list[dict]:
    """Latest weekly price per product with w/w, 4-week and 52-week changes."""
    rows = []
    for pid in sorted(weekly["product_id"].dropna().unique()):
        W = weekly_wide(weekly, pid)
        if region not in W.columns:
            continue
        s = W[region].dropna()
        if len(s) < 2:
            continue
        t = s.index[-1]

        def chg(k):
            return round(float(s.iloc[-1] / s.iloc[-1 - k] - 1) * 100, 2) if len(s) > k else None
        reg = W.loc[t].drop(labels=[NATIONAL], errors="ignore").dropna()
        rows.append({"product_id": pid, "name": names.get(pid, pid), "region": region, "week": t.date().isoformat(),
                     "price": round(float(s.iloc[-1]), 0), "wow_pct": chg(1), "m4w_pct": chg(4), "y52w_pct": chg(52),
                     "min_region": reg.idxmin() if len(reg) else None, "min_price": round(float(reg.min()), 0) if len(reg) else None,
                     "max_region": reg.idxmax() if len(reg) else None, "max_price": round(float(reg.max()), 0) if len(reg) else None})
    return rows


def weekly_series(weekly: pd.DataFrame, product_id: str, region: str = NATIONAL, last_n: int = 156) -> list[dict]:
    """Weekly price of one product in one region + the corridor across regions that week."""
    W = weekly_wide(weekly, product_id)
    if region not in W.columns:
        return []
    regs = W.drop(columns=[NATIONAL], errors="ignore")
    out = []
    for t, v in W[region].dropna().items():
        rr = regs.loc[t].dropna()
        out.append({"week": t.date().isoformat(), "price": round(float(v), 0),
                    "min": round(float(rr.min()), 0) if len(rr) else None, "min_region": rr.idxmin() if len(rr) else None,
                    "max": round(float(rr.max()), 0) if len(rr) else None, "max_region": rr.idxmax() if len(rr) else None})
    return out[-last_n:]
