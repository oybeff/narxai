"""Fixed-basket price index (Lowe):  I(t) = sum p(t)*q / sum p(0)*q * 100.

q are the OFFICIAL monthly basket quantities (NarxStat, period b), prices are compared with the base
month 0 = 2022-01; quantities from a period b != 0 make this a Lowe index, not Laspeyres
(ILO/IMF CPI Manual 2020, ch. 1 and 15; docs/METHODOLOGY.md §6).

NOT the official CPI — an internal monitoring index on SIAT dehkan-market prices.
Rules (ТЗ): same basket and units for every region; show coverage and base period;
a product missing in month t is NOT imputed — coverage drops and is reported.
"""
from __future__ import annotations

import pandas as pd

# Default basket: the OFFICIAL consumer basket of the National Statistics Committee,
# published at https://narx.stat.uz/data -> GET /api/basket (product code + monthly quantity;
# names and units from GET /api/products). Read 2026-12-02, data dated 2026-11-25.
# q = the official monthly quantity per product, used as published. Every one of the 29
# official positions maps 1:1 to a SIAT product; three are left out because the SIAT regional
# series have gaps and the TZ forbids imputing a missing month (see docs/METHODOLOGY.md §6):
# siat-026 fish, siat-049 grapes, siat-059 aubergine -- together 8.4% of official food spend.
# The remaining 26 are observed in every month in all 15 regions, so the base period is
# 2022-01 and coverage is 1.000 everywhere.
DEFAULT_BASKET: dict[str, float] = {
    # grain and bread
    "siat-001": 1.2243,   # Guruch / рис, kg
    "siat-011": 0.4341,   # Oliy navli bug'doy uni / мука в/с, kg
    "siat-0012": 0.4341,  # Birinchi navli bug'doy uni / мука 1 сорта, kg
    "siat-013": 2.8779,   # 1-navli bug'doy unidan non / хлеб, kg
    # meat
    "siat-017": 1.3474,   # Mol go'shti / говядина, kg
    "siat-0020": 0.4575,  # Qo'y go'shti / баранина, kg
    "siat-022": 1.8705,   # Tovuq go'shti / мясо птицы, kg
    # dairy and eggs
    "siat-027": 3.9447,   # Yangi sog'ilgan sut / молоко, l
    "siat-034": 2.7000,   # Tuxum / яйца, 10 pcs
    # oils and fats
    "siat-035": 0.7745,   # Paxta yog'i / масло хлопковое, l
    "siat-0036": 0.7745,  # Kungaboqar yog'i / масло подсолнечное, l
    "siat-037": 0.7712,   # Sariyog' / масло сливочное, kg
    # fruit
    "siat-039": 0.1487,   # Limon / лимоны, kg
    "siat-0040": 2.9193,  # Olma / яблоки, kg
    "siat-041": 1.4254,   # Nok / груши, kg
    # vegetables
    "siat-055": 1.4869,   # Karam / капуста, kg
    "siat-057": 0.8109,   # Bodring / огурцы, kg
    "siat-058": 1.4598,   # Pomidor / помидоры, kg
    "siat-0060": 0.5086,  # Bulg'or qalampiri / перец болгарский, kg
    "siat-063": 1.2640,   # Sabzi / морковь, kg
    "siat-066": 1.0749,   # Piyoz / лук, kg
    "siat-069": 4.0327,   # Kartoshka / картофель, kg
    # pulses
    "siat-0070": 0.1391,  # Loviya / фасоль, kg
    "siat-071": 0.1391,   # No'xat / горох, kg
    "siat-0072": 0.1669,  # Mosh / маш, kg
    # sugar
    "siat-073": 0.5890,   # Shakar / сахар, kg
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
        # chain-free Lowe index on the observed subset, coverage = weight share observed
        num = (pt[ok] * w[ok]).sum()
        den = (p0[ok] * w[ok]).sum()
        coverage = float((p0[ok] * w[ok]).sum() / (p0 * w).sum())
        rows.append({"period": t, "index": round(100 * num / den, 2), "coverage": round(coverage, 3),
                     "n_items": int(ok.sum())})
    out = pd.DataFrame(rows)
    out.attrs["base_period"] = base.strftime("%Y-%m")
    out.attrs["basket"] = basket
    return out
