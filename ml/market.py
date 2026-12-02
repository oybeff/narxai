"""Market analytics asked for by the mentors: price corridor, supply vs demand, product inflation and
its reconciliation with the official CPI, world prices, neighbouring countries, >20% rise flags.

Pure functions over pandas frames; loaders live in backend/app/collectors/market_sources.py.
Every output carries its source and frequency; monthly SIAT series are never mixed with daily
store prices or annual production.

Methods (textbook, cited in docs/METHODOLOGY.md §10):
* Contribution of item i to the month-on-month change of a fixed-quantity (Laspeyres/Young) basket
  index: C_i = q_i (p_i,t - p_i,t-1) / Σ_j q_j p_j,t-1 × 100. The C_i add up exactly to the index
  change (ILO/IMF/Eurostat/World Bank CPI Manual 2020, ch. 8 "contributions to change"; ONS and
  Eurostat publish the same decomposition).
* Supply vs demand from the co-movement of price and quantity (sign identification, as in
  Working 1927; Uhlig 2005; Baumeister & Hamilton 2019): price up with output down = supply shock,
  price up with output up = demand shock, and so on.
* World-price pass-through: OLS of the 12-month log change of the domestic price on the 12-month
  log change of the world price converted to UZS at the CBU rate (as in IMF WP/08/164 and
  Furceri et al. 2016, "Food price pass-through").
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

NATIONAL = "Республика Узбекистан"
SUPPLY_EPS = 2.0  # %: changes within ±2% are "без изменений"
RISE_FLAG_PCT = 20.0

PRODUCTION_REGIONS = {"город Ташкент": "г. Ташкент"}
CITY_REGIONS = {"г. Ташкент"}


def _r(x, n=1):
    return None if x is None or (isinstance(x, float) and not np.isfinite(x)) else round(float(x), n)


# ---------------------------------------------------------------- 1. highest / lowest price
def regional_corridor(panel: pd.DataFrame, product_id: str, date_from: str | None = None) -> dict:
    """Monthly SIAT: national price + cheapest and most expensive region each month."""
    p = panel[panel["product_id"] == product_id]
    if date_from:
        p = p[p["period"] >= pd.Timestamp(date_from)]
    regs = p[p["region"] != NATIONAL]
    nat = p[p["region"] == NATIONAL].set_index("period")["price"]
    rows = []
    for t, g in regs.groupby("period"):
        g = g.dropna(subset=["price"])
        if g.empty:
            continue
        lo, hi = g.loc[g["price"].idxmin()], g.loc[g["price"].idxmax()]
        rows.append({"period": t.strftime("%Y-%m"), "avg": _r(nat.get(t, g["price"].median())),
                     "min": _r(lo["price"]), "min_region": lo["region"],
                     "max": _r(hi["price"]), "max_region": hi["region"],
                     "spread_pct": _r((hi["price"] / lo["price"] - 1) * 100), "n_regions": int(len(g))})
    summary = None
    if rows:
        hi = max(rows, key=lambda r: r["max"])
        lo = min(rows, key=lambda r: r["min"])
        summary = {"highest": {"price": hi["max"], "period": hi["period"], "region": hi["max_region"]},
                   "lowest": {"price": lo["min"], "period": lo["period"], "region": lo["min_region"]},
                   "avg_first": rows[0]["avg"], "avg_last": rows[-1]["avg"],
                   "avg_change_pct": _r((rows[-1]["avg"] / rows[0]["avg"] - 1) * 100) if rows[0]["avg"] else None}
    return {"source": "SIAT (stat.uz)", "frequency": "monthly", "basis": "разброс средних цен по 14 регионам",
            "series": rows, "summary": summary}


def store_corridor(daily: pd.DataFrame, canonical_id: str, date_from: str | None = None) -> dict:
    """Daily store prices (price actually charged, promo included): min / mean / max across stores."""
    d = daily[daily["canonical_id"] == canonical_id].copy()
    if d.empty:
        return {"source": None, "series": [], "summary": None}
    if date_from:
        d = d[d["observed_at"] >= date_from]
    rows = []
    for t, g in d.groupby("observed_at"):
        lo, hi = g.loc[g["price_uzs"].idxmin()], g.loc[g["price_uzs"].idxmax()]
        rows.append({"date": t, "avg": _r(g["price_uzs"].mean()), "min": _r(lo["price_uzs"]), "min_store": lo["store"],
                     "max": _r(hi["price_uzs"]), "max_store": hi["store"], "n_stores": int(g["store"].nunique())})
    hi = max(rows, key=lambda r: r["max"])
    lo = min(rows, key=lambda r: r["min"])
    return {"source": ", ".join(sorted(d["source_id"].unique())), "frequency": "daily",
            "is_demo": bool(d["is_demo"].max()), "basis": "разброс цен между магазинами",
            "series": rows,
            "summary": {"highest": {"price": hi["max"], "date": hi["date"], "store": hi["max_store"]},
                        "lowest": {"price": lo["min"], "date": lo["date"], "store": lo["min_store"]}}}


# ---------------------------------------------------------------- 2-4. supply vs demand
STATES = {
    (1, -1): ("supply_shock", "Предложение сократилось: производство упало, цена выросла"),
    (1, 1): ("demand_growth", "Спрос растёт быстрее предложения: производство и цена растут"),
    (-1, 1): ("oversupply", "Избыток предложения: производство выросло, цена снизилась"),
    (-1, -1): ("demand_drop", "Спрос снижается: падают и производство, и цена"),
}


def _sign(x: float | None) -> int:
    if x is None or not np.isfinite(x) or abs(x) < SUPPLY_EPS:
        return 0
    return 1 if x > 0 else -1


def market_state(price_chg: float | None, output_chg: float | None) -> dict:
    sp, so = _sign(price_chg), _sign(output_chg)
    if sp == 0 and so == 0:
        return {"state": "stable", "label": "Рынок стабилен: цена и производство почти не изменились"}
    if sp == 0:
        return {"state": "volume_only", "label": "Производство " + ("выросло" if so > 0 else "снизилось")
                + ", цена почти не изменилась"}
    if so == 0:
        return {"state": "price_only", "label": "Цена " + ("выросла" if sp > 0 else "снизилась")
                + " при неизменном производстве: причина вне объёмов (издержки, курс, импорт)"}
    code, label = STATES[(sp, so)]
    return {"state": code, "label": label}


def supply_demand(production: pd.DataFrame, panel: pd.DataFrame, product_id: str, region: str = NATIONAL) -> dict:
    """Annual output (SIAT) next to the annual average price (SIAT monthly -> calendar-year mean)."""
    prod = production[production["product_id"] == product_id].copy()
    if prod.empty:
        return {"product_id": product_id, "status": "no_production_data", "years": []}
    prod["region"] = prod["region"].replace(PRODUCTION_REGIONS)
    prod = prod[prod["region"] == region]
    p = panel[(panel["product_id"] == product_id) & (panel["region"] == region)]
    yearly_price = p.groupby(p["period"].dt.year)["price"].agg(["mean", "size"])
    yearly_price = yearly_price[yearly_price["size"] == 12]["mean"]  # full years only
    out, prev = [], None
    for _, r in prod.sort_values("year").iterrows():
        y = int(r["year"])
        price = yearly_price.get(y)
        row = {"year": y, "output": _r(r["value"], 1), "price_avg": _r(price)}
        if prev is not None:
            row["output_chg_pct"] = _r((r["value"] / prev["value"] - 1) * 100) if prev["value"] else None
            pp = yearly_price.get(prev["year"])
            row["price_chg_pct"] = _r((price / pp - 1) * 100) if price is not None and pp else None
            if row["output_chg_pct"] is not None and row["price_chg_pct"] is not None:
                row.update(market_state(row["price_chg_pct"], row["output_chg_pct"]))
        out.append(row)
        prev = {"year": y, "value": r["value"]}
    last = next((r for r in reversed(out) if "state" in r), None)
    streak = 0
    if last and last["state"] in ("supply_shock", "demand_growth"):
        for r in reversed(out):
            if r.get("state") in ("supply_shock", "demand_growth"):
                streak += 1
            elif "state" in r:
                break
    unit = prod["unit"].iloc[0] if len(prod) else None
    return {"product_id": product_id, "region": region, "label": prod["label"].iloc[0] if len(prod) else None,
            "unit": unit, "source": f"SIAT, производство (набор {int(prod['dataset'].iloc[0])}); цены SIAT",
            "frequency": "annual",
            "note": "Объём проданного в тоннах SIAT по товарам не публикует. Производство — это внутреннее "
                    "предложение; без импорта и экспорта. Состояние рынка определяется по совместному "
                    "движению цены и объёма и требует проверки.",
            "years": out, "latest": last, "pressure_years": streak}


def supply_overview(production: pd.DataFrame, panel: pd.DataFrame, names: dict[str, str]) -> list[dict]:
    """Latest market state per product, ranked: persistent shortage first (investment-need hint)."""
    rows = []
    for pid in sorted(production["product_id"].unique()):
        sd = supply_demand(production, panel, pid)
        if not sd.get("latest"):
            continue
        l = sd["latest"]
        rows.append({"product_id": pid, "name": names.get(pid, pid), "year": l["year"], "state": l["state"],
                     "label": l["label"], "output_chg_pct": l.get("output_chg_pct"),
                     "price_chg_pct": l.get("price_chg_pct"), "pressure_years": sd["pressure_years"],
                     "invest_signal": sd["pressure_years"] >= 2 and l["state"] in ("supply_shock", "demand_growth")})
    order = {"supply_shock": 0, "demand_growth": 1, "price_only": 2, "volume_only": 3, "stable": 4,
             "demand_drop": 5, "oversupply": 6}
    return sorted(rows, key=lambda r: (not r["invest_signal"], order.get(r["state"], 9), -(r["price_chg_pct"] or 0)))


def regional_supply(production: pd.DataFrame, panel: pd.DataFrame, product_id: str, year: int | None = None) -> dict:
    """Where is MORE / LESS produced, next to the price there (one product, one year, 14 regions).

    Sales volumes by region are not published anywhere (SIAT, NarxStat), so OUTPUT is the volume
    measure. Price = calendar-year mean of SIAT monthly prices in the region (full 12 months only).
    Check: the sum of the regions is reconciled with the republic total (reconciliation_gap_pct).
    Flags (hypotheses for a specialist, never conclusions):
      deficit_high_price   output share below the median region AND price >= 5% above the republic
      surplus_high_price   output share in the top third AND price >= 5% above the republic
                           (produced locally but still expensive: exports / logistics / market power?)
    """
    prod = production[production["product_id"] == product_id].copy()
    if prod.empty:
        return {"product_id": product_id, "status": "no_production_data", "regions": []}
    prod["region"] = prod["region"].replace(PRODUCTION_REGIONS)
    measure, unit = str(prod["label"].iloc[0]), str(prod["unit"].iloc[0])
    reg = prod[prod["region"] != NATIONAL]
    years_ok = reg.groupby("year")["region"].nunique()
    years_ok = sorted(years_ok[years_ok >= 0.7 * years_ok.max()].index)  # a year with most regions reported
    if not years_ok:
        return {"product_id": product_id, "status": "no_regional_data", "regions": []}
    year = int(year) if year and year in years_ok else int(years_ok[-1])
    cur = reg[reg["year"] == year].set_index("region")["value"].astype(float)
    prev = reg[reg["year"] == year - 1].set_index("region")["value"].astype(float)
    nat_row = prod[(prod["region"] == NATIONAL) & (prod["year"] == year)]["value"]
    total = float(nat_row.iloc[0]) if len(nat_row) else float(cur.sum())
    gap = (cur.sum() / total - 1) * 100 if total else None

    p = panel[(panel["product_id"] == product_id) & (panel["period"].dt.year == year)]
    full = p.groupby("region")["price"].agg(["mean", "size"])
    price = full[full["size"] == 12]["mean"]
    nat_price = price.get(NATIONAL)
    share = cur / total * 100 if total else cur * np.nan
    rural = share.drop(labels=list(CITY_REGIONS), errors="ignore")
    med_share = float(rural.median())
    top_third = float(rural.quantile(2 / 3))
    rows = []
    for r, v in cur.sort_values(ascending=False).items():
        pr = price.get(r)
        vs_nat = (pr / nat_price - 1) * 100 if pr is not None and nat_price else None
        flag = None
        if r in CITY_REGIONS:
            flag = "city"  # a city does not farm: low output there is expected, not a signal
        elif vs_nat is not None and vs_nat >= 5:
            if share[r] < med_share:
                flag = "deficit_high_price"
            elif share[r] >= top_third:
                flag = "surplus_high_price"
        rows.append({"region": r, "output": _r(v, 1), "share_pct": _r(share[r], 1),
                     "output_chg_pct": _r((v / prev[r] - 1) * 100) if r in prev.index and prev[r] else None,
                     "price_avg": _r(pr, 0), "price_vs_republic_pct": _r(vs_nat), "flag": flag})
    for i, row in enumerate(rows, 1):
        row["rank_output"] = i
    labels = {"city": "город: производства почти нет, товар ввозится — не сигнал",
              "deficit_high_price": "мало производят и дороже республики — требует проверки",
              "surplus_high_price": "производят много, но дороже республики — требует проверки"}
    return {"product_id": product_id, "year": year, "years_available": [int(y) for y in years_ok],
            "measure": measure, "unit": unit, "republic_output": _r(total, 1),
            "republic_price_avg": _r(nat_price, 0), "regions_sum": _r(float(cur.sum()), 1),
            "reconciliation_gap_pct": _r(gap, 2), "n_regions": int(len(cur)),
            "top": rows[0]["region"] if rows else None, "bottom": rows[-1]["region"] if rows else None,
            "flag_labels": labels, "regions": rows,
            "price_note": None if len(price) else f"нет полных 12 месяцев цен за {year}",
            "note": "Продажи по регионам не публикуются; объём = производство (SIAT). Цена — средняя за год (SIAT, месячные)."}


# ---------------------------------------------------------------- 5. product inflation + CPI check
def official_cpi(raw_path: Path) -> pd.DataFrame:
    """SIAT dataset 1286: CPI vs previous month (%), rows 'Сводный индекс' and 'Продукты питания'."""
    import re
    d = json.loads(raw_path.read_text(encoding="utf-8"))
    d = d[0] if isinstance(d, list) else d
    want = {"1": "cpi_all", "1.02": "cpi_food"}
    out: dict[str, dict] = {}
    for r in d.get("data", []):
        key = want.get(str(r.get("Code")))
        if not key:
            continue
        for col, v in r.items():
            m = re.match(r"^(\d{4})-[MМ](\d{2})$", str(col))
            if m and v not in (None, ""):
                out.setdefault(f"{m.group(1)}-{m.group(2)}", {})[key] = float(v) - 100.0
    return pd.DataFrame.from_dict(out, orient="index").sort_index()


def contributions(prices_wide: pd.DataFrame, basket: dict[str, float], t: pd.Timestamp,
                  months: int = 1) -> tuple[float | None, list[dict]]:
    """Index change between t-months and t, and each item's additive contribution (p.p.)."""
    t0 = t - pd.DateOffset(months=months)
    if t not in prices_wide.index or t0 not in prices_wide.index:
        return None, []
    cols = [c for c in basket if c in prices_wide.columns]
    p1, p0 = prices_wide.loc[t, cols], prices_wide.loc[t0, cols]
    ok = p1.notna() & p0.notna()
    q = pd.Series(basket)[cols][ok]
    den = float((q * p0[ok]).sum())
    if den <= 0:
        return None, []
    items = []
    for c in q.index:
        items.append({"product_id": c, "price_prev": _r(p0[c]), "price": _r(p1[c]),
                      "change_pct": _r((p1[c] / p0[c] - 1) * 100, 2),
                      "weight_pct": _r(q[c] * p0[c] / den * 100, 2),
                      "contribution_pp": _r(q[c] * (p1[c] - p0[c]) / den * 100, 3)})
    total = float((q * p1[ok]).sum() / den - 1) * 100
    return round(total, 3), sorted(items, key=lambda x: -abs(x["contribution_pp"]))


def basket_vs_cpi(prices_wide: pd.DataFrame, basket: dict[str, float], cpi: pd.DataFrame, last_n: int = 36) -> dict:
    """Our basket's m/m change next to the official food CPI m/m — does the formula track the CPI?"""
    rows = []
    for t in prices_wide.index[1:]:
        chg, _ = contributions(prices_wide, basket, t)
        key = t.strftime("%Y-%m")
        off = cpi.loc[key] if key in cpi.index else None
        rows.append({"period": key, "basket_mom": _r(chg, 2),
                     "cpi_food_mom": _r(off.get("cpi_food"), 2) if off is not None else None,
                     "cpi_all_mom": _r(off.get("cpi_all"), 2) if off is not None else None})
    both = [r for r in rows if r["basket_mom"] is not None and r["cpi_food_mom"] is not None][-last_n:]
    stats = None
    if len(both) >= 12:
        a = np.array([r["basket_mom"] for r in both])
        b = np.array([r["cpi_food_mom"] for r in both])
        same_sign = float(np.mean(np.sign(a) == np.sign(b)))
        ya = float(np.prod(1 + a[-12:] / 100) - 1) * 100
        yb = float(np.prod(1 + b[-12:] / 100) - 1) * 100
        stats = {"months": len(both), "from": both[0]["period"], "to": both[-1]["period"],
                 "corr": _r(np.corrcoef(a, b)[0, 1], 3), "mae_pp": _r(np.mean(np.abs(a - b)), 2),
                 "same_direction_share": _r(same_sign, 3),
                 "basket_12m_pct": _r(ya, 2), "cpi_food_12m_pct": _r(yb, 2), "gap_12m_pp": _r(ya - yb, 2)}
    return {"series": rows[-last_n:], "stats": stats,
            "note": "Наша корзина — 28 продуктов на рынках (дехканские рынки, SIAT); официальный продовольственный "
                    "ИПЦ шире (магазины, все продукты). Совпадение направления и близкий уровень за 12 месяцев "
                    "подтверждают формулу; точного равенства не ожидается."}


def product_inflation(wide_region: pd.DataFrame, product_id: str, last_n: int = 36) -> list[dict]:
    s = wide_region.get(product_id)
    if s is None:
        return []
    s = s.dropna()
    mom = (s / s.shift(1) - 1) * 100
    yoy = (s / s.shift(12) - 1) * 100
    return [{"period": t.strftime("%Y-%m"), "price": _r(v), "mom_pct": _r(mom.get(t), 2), "yoy_pct": _r(yoy.get(t), 2)}
            for t, v in s.items()][-last_n:]


# ---------------------------------------------------------------- 6. world prices
def world_compare(world: pd.DataFrame, wide_nat: pd.DataFrame, usd: pd.Series, product_id: str) -> dict:
    w = world[world["products"].fillna("").str.split(",").apply(lambda xs: product_id in xs)]
    if w.empty:
        return {"product_id": product_id, "status": "no_world_series"}
    name, unit = w["series"].iloc[0], w["unit"].iloc[0]
    ws = w.set_index(pd.to_datetime(w["period"]))["usd"].sort_index()
    rate = usd.reindex(ws.index)
    w_uzs = ws * rate
    dom = wide_nat.get(product_id)
    dom = dom.dropna() if dom is not None else pd.Series(dtype=float)
    rows = [{"period": t.strftime("%Y-%m"), "world_usd": _r(v, 2), "world_uzs": _r(w_uzs.get(t), 0),
             "domestic_uzs": _r(dom.get(t))} for t, v in ws.items()]
    # pass-through on 12-month log changes, overlapping sample
    d12 = np.log(dom).diff(12)
    w12 = np.log(w_uzs).diff(12)
    j = pd.concat([d12.rename("d"), w12.rename("w")], axis=1).dropna()
    beta = r2 = None
    if len(j) >= 24:
        X = np.column_stack([np.ones(len(j)), j["w"].values])
        coef, *_ = np.linalg.lstsq(X, j["d"].values, rcond=None)
        resid = j["d"].values - X @ coef
        r2 = 1 - resid.var() / j["d"].values.var()
        beta = coef[1]
    last = j.index.max() if len(j) else None
    latest = None
    if last is not None:
        wy = float(np.exp(j.loc[last, "w"]) - 1) * 100
        dy = float(np.exp(j.loc[last, "d"]) - 1) * 100
        wy_usd = float(ws.get(last) / ws.get(last - pd.DateOffset(years=1)) - 1) * 100 \
            if (last - pd.DateOffset(years=1)) in ws.index else None
        if dy - wy > 10:
            verdict = "Внутренняя цена растёт заметно быстрее мировой (в сумах): мировой рынок рост не объясняет — требует проверки"
        elif wy - dy > 10:
            verdict = "Мировая цена выросла сильнее внутренней: давление на цену может прийти позже (импорт, запасы)"
        else:
            verdict = "Внутренняя цена движется вместе с мировой (в сумах)"
        latest = {"period": last.strftime("%Y-%m"), "world_yoy_usd_pct": _r(wy_usd), "world_yoy_uzs_pct": _r(wy),
                  "domestic_yoy_pct": _r(dy), "gap_pp": _r(dy - wy), "verdict": verdict}
    return {"product_id": product_id, "world_series": name, "world_unit": unit,
            "source": "World Bank Commodity Price Data (Pink Sheet), курс ЦБ РУз; внутренняя цена SIAT",
            "frequency": "monthly", "series": rows[-60:], "latest": latest,
            "pass_through": {"beta": _r(beta, 2), "r2": _r(r2, 2), "months": int(len(j)),
                             "meaning": "на сколько % в среднем меняется внутренняя цена за год при изменении "
                                        "мировой цены в сумах на 1%"} if beta is not None else None}


# ---------------------------------------------------------------- 7. neighbouring countries
def neighbours_compare(nb: pd.DataFrame, usd: pd.Series, product_id: str) -> dict:
    d = nb[nb["product_id"] == product_id].copy()
    if d.empty:
        return {"product_id": product_id, "status": "no_data"}
    d["t"] = pd.to_datetime(d["period"])
    d["uzs"] = d["usd"] * usd.reindex(d["t"]).values
    series = {}
    latest = []
    for c, g in d.groupby("country"):
        g = g.set_index("t").sort_index()
        series[c] = [{"period": t.strftime("%Y-%m"), "usd": _r(r["usd"], 2), "uzs": _r(r["uzs"], 0),
                      "local": _r(r["local"], 2)} for t, r in g.iterrows()][-60:]
        t = g.index.max()
        prev = t - pd.DateOffset(years=1)
        yoy_usd = (g.loc[t, "usd"] / g.loc[prev, "usd"] - 1) * 100 if prev in g.index else None
        yoy_loc = (g.loc[t, "local"] / g.loc[prev, "local"] - 1) * 100 if prev in g.index else None
        latest.append({"country": c, "country_ru": g["country_ru"].iloc[0], "period": t.strftime("%Y-%m"),
                       "price_usd": _r(g.loc[t, "usd"], 2), "price_uzs": _r(g.loc[t, "uzs"], 0),
                       "local": _r(g.loc[t, "local"], 2), "currency": g["currency"].iloc[0],
                       "yoy_usd_pct": _r(yoy_usd), "yoy_local_pct": _r(yoy_loc),
                       "commodity": g["commodity"].iloc[0], "unit": g["unit"].iloc[0]})
    uz = next((x for x in latest if x["country"] == "UZB"), None)
    others = [x for x in latest if x["country"] != "UZB" and x["yoy_usd_pct"] is not None]
    verdict = None
    if uz and uz["yoy_usd_pct"] is not None and others:
        med = float(np.median([x["yoy_usd_pct"] for x in others]))
        gap = uz["yoy_usd_pct"] - med
        if gap > 10:
            verdict = f"В Узбекистане за год цена выросла на {gap:.1f} п.п. сильнее, чем в среднем у соседей (в долларах) — рост не региональный, требует проверки"
        elif gap < -10:
            verdict = f"В Узбекистане рост на {-gap:.1f} п.п. слабее, чем у соседей (в долларах)"
        else:
            verdict = "Динамика цены в Узбекистане близка к соседям: изменение региональное, а не местное"
        verdict = {"text": verdict, "uz_yoy_usd_pct": uz["yoy_usd_pct"], "neighbours_median_yoy_usd_pct": _r(med),
                   "gap_pp": _r(gap)}
    return {"product_id": product_id, "source": "FAO GIEWS FPMA (данные статслужб стран), курс ЦБ РУз",
            "frequency": "monthly", "note": "Сравнение в долларах убирает девальвацию валют соседей; в сумах — по курсу ЦБ РУз.",
            "latest": sorted(latest, key=lambda x: x["price_usd"] or 0), "series": series, "verdict": verdict}


# ---------------------------------------------------------------- 8. >20% rises
def rise_flags(panel: pd.DataFrame, names: dict[str, str], threshold: float = RISE_FLAG_PCT,
               region: str = NATIONAL) -> list[dict]:
    """Products whose price rose by more than `threshold` % year on year (latest month)."""
    p = panel[panel["region"] == region]
    w = p.pivot_table(index="period", columns="product_id", values="price").sort_index()
    if len(w) < 13:
        return []
    t = w.index.max()
    prev = t - pd.DateOffset(years=1)
    out = []
    for pid in w.columns:
        a, b = w.at[prev, pid] if prev in w.index else np.nan, w.at[t, pid]
        m1 = w[pid].shift(1).get(t)
        if not (np.isfinite(a) and np.isfinite(b)) or a <= 0:
            continue
        yoy = (b / a - 1) * 100
        if yoy >= threshold:
            out.append({"product_id": pid, "name": names.get(pid, pid), "region": region, "period": t.strftime("%Y-%m"),
                        "price": _r(b), "price_year_ago": _r(a), "yoy_pct": _r(yoy),
                        "mom_pct": _r((b / m1 - 1) * 100) if m1 and np.isfinite(m1) else None,
                        "flag": f"Рост более {threshold:.0f}% за год: возможен дефицит или основание для мер "
                                "ценового регулирования — требует проверки"})
    return sorted(out, key=lambda x: -x["yoy_pct"])
