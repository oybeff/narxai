"""Fixed-basket price index (Laspeyres):  I(t) = sum p(t)*q / sum p(0)*q * 100.

NOT the official CPI — an internal monitoring index on SIAT dehkan-market prices.
Rules (ТЗ): same basket and units for every region; show coverage and base period;
a product missing in month t is NOT imputed — coverage drops and is reported.
"""
from __future__ import annotations

import pandas as pd

# Default basket: the 28 food items observed in every month in all 15 regions since 2022-01.
# q = s * 1 000 000 / p(2022-01), where s is the official expenditure share below, so the
# formula below evaluates as a Young index on official weights (see docs/METHODOLOGY.md §6).
# s = group weight (stat.uz SIAT dataset 1287 "ИПЦ, динамика удельных весов", year 2020)
# split equally inside the group, then renormalised over the seven groups (38.007% of all
# consumer spending). Group weights, 2020: bread/cereals 6.857, meat+fish 10.235, dairy 3.446,
# eggs 0.851, oils+fats 2.969, fruit+vegetables 7.728, sugar/tea/confectionery 5.921.
DEFAULT_BASKET: dict[str, float] = {
    # bread and cereals — 4.51% each
    "siat-011": 7.980,    # мука пшеничная высшего сорта
    "siat-0012": 10.418,  # мука пшеничная первого сорта
    "siat-001": 4.829,    # рис
    "siat-013": 13.589,   # хлеб пшеничный из муки 1-го сорта
    # meat — 8.98% each (fish siat-026 excluded: not observed in Самаркандская область)
    "siat-017": 1.412,    # говядина
    "siat-0020": 1.342,   # баранина
    "siat-022": 3.748,    # мясо птицы
    # dairy — 9.07%
    "siat-027": 17.389,   # молоко свежее, л
    # eggs — 2.24%
    "siat-034": 2.210,    # яйца, 10 шт
    # oils and fats — 2.60% each
    "siat-0036": 1.366,   # масло подсолнечное, л
    "siat-035": 1.563,    # масло хлопковое, л
    "siat-037": 0.538,    # масло сливочное
    # fruit and vegetables — 1.36% each (grapes, melon, eggplant, pumpkin excluded:
    # seasonal gaps in most regions, and the ТЗ forbids imputing a missing month)
    "siat-069": 2.974,    # картофель
    "siat-066": 6.381,    # лук репчатый
    "siat-063": 6.144,    # морковь
    "siat-058": 0.976,    # помидоры
    "siat-057": 0.883,    # огурцы
    "siat-055": 3.053,    # капуста
    "siat-0060": 0.784,   # перец болгарский
    "siat-065": 0.520,    # чеснок
    "siat-0070": 1.048,   # фасоль
    "siat-071": 0.809,    # горох
    "siat-0072": 1.075,   # маш
    "siat-0040": 1.253,   # яблоки
    "siat-041": 0.606,    # груши
    "siat-053": 0.407,    # кишмиш
    "siat-039": 0.698,    # лимоны
    # sugar, tea, confectionery and other foods — 15.58%, carried by sugar alone.
    # We have no tea or confectionery prices, so sugar stands in for the whole group:
    # the single largest approximation in this basket. See docs/METHODOLOGY.md §6.
    "siat-073": 17.249,   # сахар песок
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
