"""Market screens (OECD-style) on monthly SIAT aggregates.

A *screen* is not a verdict. It narrows where a specialist should look.
OECD splits screens into structural (where collusion is *likely*) and behavioural
(where it may have *happened*), and concludes a combination works best
(DAF/COMP(2013)27; "Data Screening Tools for Competition Investigations", 2022).
The same OECD work names the three methods implemented here: a variance/dispersion
screen, a structural-break screen, and tests of price co-movement and transmission.

What we can and cannot do with this data, stated up front:

- SIAT gives a **regional average** per product per month, not individual sellers.
  A real cartel screen compares *firms*. Across regions we can only say that
  regional markets moved as one, which has innocent explanations too: a single
  national supplier, a regulated price, or one import channel. So every output
  here is phrased as "requires checking", per the ТЗ.
- A price-parallelism screen on residual correlation is deliberately **not**
  implemented: regions are not competitors, so calling their co-movement a
  collusion signal would overclaim. It belongs with store-level data.

Three screens:

1. `dispersion`   — how far apart the 15 regions are for one product, over time.
                    Unusually *low* dispersion = markets unusually aligned.
                    Also returns min/median/max with the region that holds each,
                    which is what the price band chart draws.
2. `level_breaks`  — sustained shifts in level, as opposed to a one-month spike.
                    Complements `ml/anomalies.price_jumps`, which only sees a
                    single month's change.
3. `transmission`  — asymmetric cost pass-through ("rockets and feathers"):
                    does a cost rise reach the shelf faster than a cost fall?
                    Slow pass-through of falling costs is a classic competition
                    question, not proof of anything by itself.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

NATIONAL = "Республика Узбекистан"


# ------------------------------------------------------------------ helpers
def _mad(x: np.ndarray) -> float:
    """Median absolute deviation, scaled to be comparable with a standard deviation."""
    if x.size == 0:
        return float("nan")
    med = float(np.median(x))
    return float(np.median(np.abs(x - med)) * 1.4826)


def _robust_z(value: float, hist: np.ndarray) -> float | None:
    """How far `value` sits from the history, in MAD units. None when history is too thin."""
    h = hist[np.isfinite(hist)]
    if h.size < 24:
        return None
    s = _mad(h)
    if not np.isfinite(s) or s <= 0:
        return None
    return float((value - np.median(h)) / s)


def _ols_hc0(y: np.ndarray, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """OLS with heteroskedasticity-robust (HC0) covariance. Returns (beta, cov)."""
    xtx_inv = np.linalg.pinv(X.T @ X)
    beta = xtx_inv @ X.T @ y
    resid = y - X @ beta
    meat = (X * (resid ** 2)[:, None]).T @ X
    return beta, xtx_inv @ meat @ xtx_inv


# -------------------------------------------------------------- 1. dispersion
def dispersion(panel: pd.DataFrame, product_id: str, min_regions: int = 8) -> pd.DataFrame:
    """Cross-region spread for one product, month by month.

    panel: product_id, region, period, price. The national aggregate is excluded,
    because it is a mean of the regions and would shrink the spread it measures.

    Returns per period: n_regions, min / median / max with the region holding each,
    `spread_pct` (max over min), `cv_pct` (MAD / median) and `z` — how unusual the
    current spread is against this product's own history. A negative z means the
    regions are closer together than usual.
    """
    d = panel[(panel["product_id"] == product_id) & (panel["region"] != NATIONAL)]
    d = d[d["price"] > 0]
    rows = []
    for period, g in d.groupby("period", sort=True):
        if len(g) < min_regions:
            continue
        p = g["price"].to_numpy(dtype=float)
        lo, hi = g.loc[g["price"].idxmin()], g.loc[g["price"].idxmax()]
        med = float(np.median(p))
        rows.append({
            "period": period,
            "n_regions": int(len(g)),
            "min_price": float(lo["price"]), "min_region": str(lo["region"]),
            "median_price": med,
            "max_price": float(hi["price"]), "max_region": str(hi["region"]),
            "spread_pct": round((float(hi["price"]) / float(lo["price"]) - 1) * 100, 2),
            "cv_pct": round(_mad(p) / med * 100, 2) if med > 0 else None,
        })
    out = pd.DataFrame(rows)
    if out.empty:
        return out
    cv = out["cv_pct"].to_numpy(dtype=float)
    out["z"] = [
        (lambda z: None if z is None else round(z, 2))(_robust_z(cv[i], cv[:i]))
        for i in range(len(cv))
    ]
    return out


def dispersion_screen(panel: pd.DataFrame, since: str, z_low: float = -2.0,
                      min_months: int = 2) -> list[dict]:
    """Products whose regional prices became unusually aligned recently.

    Flags a product when `z` of its cross-region spread falls below `z_low` for at
    least `min_months` months at or after `since`. Innocent explanations are listed
    in the module docstring; this is a pointer, not a finding.
    """
    out = []
    for pid, g in panel[panel["region"] != NATIONAL].groupby("product_id"):
        if g.empty:
            continue
        d = dispersion(panel, str(pid))
        if d.empty or d["z"].isna().all():
            continue
        recent = d[d["period"] >= pd.Timestamp(since)]
        hit = recent[recent["z"].astype(float) <= z_low] if not recent.empty else recent
        if len(hit) < min_months:
            continue
        last = d.iloc[-1]
        worst = hit.loc[hit["z"].astype(float).idxmin()]
        out.append({
            "type": "dispersion_low",
            "product_id": str(pid),
            "name": str(g["name_ru"].iloc[0]) if "name_ru" in g else str(pid),
            "months_flagged": int(len(hit)),
            "period": worst["period"].strftime("%Y-%m") if hasattr(worst["period"], "strftime") else str(worst["period"]),
            "z": float(worst["z"]),
            "cv_pct": float(worst["cv_pct"]),
            "cv_median_pct": round(float(np.median(d["cv_pct"].dropna())), 2),
            "spread_pct": float(worst["spread_pct"]),
            "last_period": last["period"].strftime("%Y-%m") if hasattr(last["period"], "strftime") else str(last["period"]),
            "last_min_region": str(last["min_region"]), "last_min_price": float(last["min_price"]),
            "last_max_region": str(last["max_region"]), "last_max_price": float(last["max_price"]),
            "source": "SIAT monthly",
        })
    return sorted(out, key=lambda r: r["z"])


# ------------------------------------------------------------ 2. level breaks
def level_breaks(prices_wide: pd.DataFrame, since: pd.Timestamp, window: int = 4,
                 min_shift_pct: float = 5.0, z_min: float = 3.0) -> list[dict]:
    """Sustained level shifts: the level before and after a month differ and *stay* apart.

    For each candidate month t we compare the mean log price over [t, t+window) with
    the mean over [t-window, t) and scale the gap by the series' own MAD of monthly
    changes. A one-month spike that comes straight back does not qualify, because the
    window mean absorbs it — that is the difference from `anomalies.price_jumps`.
    """
    lp = np.log(prices_wide.where(prices_wide > 0))
    out = []
    for pid in lp.columns:
        s = lp[pid].dropna()
        if len(s) < window * 3 + 12:
            continue
        r = s.diff().dropna().to_numpy()
        scale = _mad(r)
        if not np.isfinite(scale) or scale <= 0:
            continue
        idx = s.index
        for i in range(window, len(s) - window):
            t = idx[i]
            if t < since:
                continue
            before = s.iloc[i - window:i].mean()
            after = s.iloc[i:i + window].mean()
            gap = float(after - before)
            shift_pct = (np.exp(gap) - 1) * 100
            if abs(shift_pct) < min_shift_pct:
                continue
            z = gap / (scale * np.sqrt(2.0 / window))  # s.e. of a difference of two means
            if abs(z) < z_min:
                continue
            out.append({
                "type": "level_break",
                "product_id": str(pid),
                "period": t.strftime("%Y-%m"),
                "shift_pct": round(float(shift_pct), 2),
                "direction": "up" if gap > 0 else "down",
                "z": round(float(z), 2),
                "level_before": round(float(np.exp(before)), 0),
                "level_after": round(float(np.exp(after)), 0),
                "window_months": window,
                "source": "SIAT monthly",
            })
    # keep the strongest break per product: neighbouring months describe one event
    best: dict[str, dict] = {}
    for r in out:
        k = r["product_id"]
        if k not in best or abs(r["z"]) > abs(best[k]["z"]):
            best[k] = r
    return sorted(best.values(), key=lambda r: -abs(r["z"]))


# ------------------------------------------------------------- 3. transmission
def transmission(prices_wide: pd.DataFrame, fac: pd.DataFrame, lags: int = 3,
                 min_obs: int = 60) -> list[dict]:
    """Asymmetric cost pass-through per product ("rockets and feathers").

    Model, on monthly log changes:

        dp_t = a + sum_{k=0..L} b+_k * max(dx_{t-k}, 0)
                 + sum_{k=0..L} b-_k * min(dx_{t-k}, 0)
                 + c * dp_{t-1} + e_t

    `dx` is the change in log USD/UZS — the cost driver we actually observe for
    imported goods, fuel, feed and fertiliser (see §1 of docs/METHODOLOGY.md).
    The lagged dependent variable absorbs most of the serial correlation; standard
    errors are heteroskedasticity-robust (HC0).

    Reported: the cumulative pass-through of a cost *rise* (`up_sum`) and of a cost
    *fall* (`down_sum`), their difference and a robust t-statistic for it. A positive,
    significant difference means rises reach the shelf more fully than falls.

    This is a screen, not a finding: asymmetry also arises from menu costs,
    inventories and contracts.
    """
    if "usd_dlog" not in fac.columns:
        return []
    dx = fac["usd_dlog"].reindex(prices_wide.index)
    out = []
    for pid in prices_wide.columns:
        dp = np.log(prices_wide[pid].where(prices_wide[pid] > 0)).diff()
        cols = {"dp": dp, "dp1": dp.shift(1)}
        for k in range(lags + 1):
            z = dx.shift(k)
            cols[f"up{k}"] = z.clip(lower=0)
            cols[f"dn{k}"] = z.clip(upper=0)
        d = pd.DataFrame(cols).dropna()
        if len(d) < min_obs:
            continue
        up = [f"up{k}" for k in range(lags + 1)]
        dn = [f"dn{k}" for k in range(lags + 1)]
        names = up + dn + ["dp1"]
        X = np.column_stack([np.ones(len(d))] + [d[c].to_numpy() for c in names])
        y = d["dp"].to_numpy()
        try:
            beta, cov = _ols_hc0(y, X)
        except np.linalg.LinAlgError:
            continue
        # contrast vector for (sum of up coefficients) - (sum of down coefficients)
        c = np.zeros(X.shape[1])
        c[1:1 + len(up)] = 1.0
        c[1 + len(up):1 + len(up) + len(dn)] = -1.0
        diff = float(c @ beta)
        var = float(c @ cov @ c)
        se = float(np.sqrt(var)) if var > 0 else float("nan")
        out.append({
            "product_id": str(pid),
            "n_obs": int(len(d)),
            "up_sum": round(float(beta[1:1 + len(up)].sum()), 3),
            "down_sum": round(float(beta[1 + len(up):1 + len(up) + len(dn)].sum()), 3),
            "diff": round(diff, 3),
            "se": round(se, 3) if np.isfinite(se) else None,
            "t": round(diff / se, 2) if np.isfinite(se) and se > 0 else None,
            "lags": lags,
            "driver": "USD/UZS",
        })
    return out


def transmission_screen(prices_wide: pd.DataFrame, fac: pd.DataFrame, t_min: float = 1.96,
                        **kw) -> list[dict]:
    """Only the products where the asymmetry is statistically distinguishable from zero."""
    rows = [r for r in transmission(prices_wide, fac, **kw)
            if r["t"] is not None and r["t"] >= t_min]
    return sorted(rows, key=lambda r: -r["t"])
