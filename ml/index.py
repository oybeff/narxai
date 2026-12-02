"""Fixed-basket price index (Laspeyres):  I(t) = sum p(t)*q / sum p(0)*q * 100.

NOT the official CPI — an internal monitoring index on SIAT dehkan-market prices.
Rules (ТЗ): same basket and units for every region; show coverage and base period;
a product missing in month t is NOT imputed — coverage drops and is reported.
"""
from __future__ import annotations

import pandas as pd

# Default basket: staples with full history in all regions. Weights q = monthly consumption
# per household (kg / l / 10 pcs) — PLACEHOLDER, economist replaces with official CPI weights.
DEFAULT_BASKET: dict[str, float] = {
    "siat-001": 8.0,    # рис
    "siat-011": 20.0,   # мука в/с
    "siat-017": 6.0,    # говядина
    "siat-022": 4.0,    # мясо птицы
    "siat-027": 30.0,   # молоко, л
    "siat-034": 9.0,    # яйца, 10 шт
    "siat-0036": 5.0,   # масло подсолнечное, л
    "siat-073": 6.0,    # сахар
    "siat-069": 15.0,   # картофель
    "siat-066": 8.0,    # лук
    "siat-063": 8.0,    # морковь
    "siat-058": 8.0,    # помидоры
}


def basket_index(prices_wide: pd.DataFrame, basket: dict[str, float] | None = None,
                 base_period: str | None = None) -> pd.DataFrame:
    """prices_wide: period x product_id. Returns period, index, coverage, n_items."""
    basket = basket or DEFAULT_BASKET
    cols = [c for c in basket if c in prices_wide.columns]
    w = pd.Series({c: basket[c] for c in cols})
    p = prices_wide[cols]
    # base = first period where every basket item is observed (or explicit)
    full = p.dropna()
    if full.empty:
        return pd.DataFrame(columns=["period", "index", "coverage", "n_items"])
    base = pd.Timestamp(base_period) if base_period else full.index[0]
    p0 = p.loc[base]
    rows = []
    for t, pt in p[p.index >= base].iterrows():  # the index starts at its base period
        ok = pt.notna() & p0.notna()
        if not ok.any():
            continue
        # chain-free Laspeyres on the observed subset, coverage = weight share observed
        num = (pt[ok] * w[ok]).sum()
        den = (p0[ok] * w[ok]).sum()
        coverage = float((p0[ok] * w[ok]).sum() / (p0 * w).sum())
        rows.append({"period": t, "index": round(100 * num / den, 2), "coverage": round(coverage, 3),
                     "n_items": int(ok.sum())})
    out = pd.DataFrame(rows)
    out.attrs["base_period"] = base.strftime("%Y-%m")
    out.attrs["basket"] = basket
    return out
