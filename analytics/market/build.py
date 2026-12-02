"""Market tables from the analytics warehouse (tasks J2, J7, J8, J9, J12).

    python analytics/market/build.py      # after analytics/warehouse/build.py

Official sources only. Weekly and monthly series are never mixed. Output: analytics/market/output/*.csv
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DW = ROOT / "analytics/warehouse/output/narxai_dw.sqlite"
OUT = Path(__file__).resolve().parent / "output"
NATIONAL = "Республика Узбекистан"
BASE = "2022-01"      # index base month
MIN_REGIONS = 12      # a month with fewer regions would fake a narrow corridor


def q(sql: str, params: tuple = ()) -> pd.DataFrame:
    with sqlite3.connect(f"file:{DW.as_posix()}?mode=ro", uri=True) as con:
        return pd.read_sql(sql, con, params=params)


def corridor(m: pd.DataFrame) -> pd.DataFrame:
    """J7: mean, minimum and maximum of the regional monthly prices."""
    d = m[(m["region"] != NATIONAL) & (m["date"] >= "2019-01-01")]
    k = ["canonical_id", "date"]
    g = d.groupby(k)["price"]
    c = pd.DataFrame({"avg_price": g.mean().round(0), "min_price": g.min(), "max_price": g.max(), "n_regions": g.size()})
    c["min_region"] = d.loc[g.idxmin()].set_index(k)["region"]
    c["max_region"] = d.loc[g.idxmax()].set_index(k)["region"]
    c = c[c["n_regions"] >= MIN_REGIONS]
    c["spread_pct"] = ((c["max_price"] / c["min_price"] - 1) * 100).round(1)
    return c.reset_index()


def supply(m: pd.DataFrame) -> pd.DataFrame:
    """J8: production against price. The price change is relative to the median product of the same year,
    otherwise general inflation would look like a shortage of everything."""
    o = q("select canonical_id, year, label, unit, output from fact_production where region = ?", (NATIONAL,))
    p = m[m["region"] == NATIONAL].assign(year=lambda x: x["date"].str[:4].astype(int))
    p = p.groupby(["canonical_id", "year"])["price"].agg(price="mean", months="size").reset_index()
    p = p[p["months"] == 12].sort_values(["canonical_id", "year"])  # full years only
    step = p.groupby("canonical_id")["year"].diff()
    p["price_chg"] = (p.groupby("canonical_id")["price"].pct_change() * 100).where(step == 1)
    p["relative_price_chg"] = p["price_chg"] - p.groupby("year")["price_chg"].transform("median")
    t = o.merge(p[["canonical_id", "year", "price", "price_chg", "relative_price_chg"]], on=["canonical_id", "year"], how="left")
    t = t.sort_values(["canonical_id", "year"])
    t["output_chg"] = (t.groupby("canonical_id")["output"].pct_change() * 100).where(t.groupby("canonical_id")["year"].diff() == 1)
    # output more than 2.5 times higher or lower than a year before is a change of unit or definition, not a harvest
    ratio = t["output"] / t.groupby("canonical_id")["output"].shift(1)
    t["output_break"] = ((ratio > 2.5) | (ratio < 0.4)).astype(int)
    t.loc[t["output_break"] == 1, "output_chg"] = np.nan
    t["tight"] = ((t["output_chg"] < 0) & (t["relative_price_chg"] > 0)).astype(int)
    t["tight_years"] = t.groupby("canonical_id")["tight"].transform(lambda s: s.groupby((s == 0).cumsum()).cumsum())
    both = t[t["relative_price_chg"].notna() & t["output_chg"].notna()].groupby("canonical_id")["year"].max()
    t["is_latest"] = (t["year"] == t["canonical_id"].map(both)).astype(int)
    return t.round(1)


def basket(m: pd.DataFrame, prod: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    """J2 + J9: fixed-basket (Lowe) index, contribution of every item, check against the official food CPI."""
    qty = prod.dropna(subset=["basket_qty"]).set_index("canonical_id")["basket_qty"]
    parts, coverage = [], {}
    for region, d in m[m["canonical_id"].isin(qty.index)].groupby("region"):
        w = d.pivot_table(index="date", columns="canonical_id", values="price").reindex(columns=qty.index)
        coverage[region] = round(float(w.loc[w.index >= f"{BASE}-01"].notna().all(axis=1).mean()), 3)
        w = w.dropna()  # only months where every item is observed, nothing is imputed
        if f"{BASE}-01" not in w.index:
            continue
        cost = (w * qty).sum(axis=1)
        parts.append(pd.DataFrame({"date": cost.index, "region": region, "basket_cost": cost.round(0).values,
                                   "index_value": (cost / cost[f"{BASE}-01"] * 100).round(2).values}))
    idx = pd.concat(parts, ignore_index=True)
    w = m[(m["region"] == NATIONAL) & m["canonical_id"].isin(qty.index)].pivot_table(index="date", columns="canonical_id", values="price")
    w = w.reindex(columns=qty.index).dropna()
    items = []
    for k in (1, 12):
        prev_date = (pd.Timestamp(w.index[-1]) - pd.DateOffset(months=k)).strftime("%Y-%m-%d")
        if prev_date not in w.index:
            continue
        now, prev = w.iloc[-1], w.loc[prev_date]
        cost = float((qty * prev).sum())
        items.append(pd.DataFrame({"canonical_id": qty.index, "months": k, "price_prev": prev.values, "price": now.values,
                                   "change_pct": ((now / prev - 1) * 100).round(2).values,
                                   "contribution_pp": (qty * (now - prev) / cost * 100).round(3).values}))
    contrib = pd.concat(items, ignore_index=True)
    cost = (w * qty).sum(axis=1)
    cost.index = pd.to_datetime(cost.index)
    mom = (cost / cost.shift(1) - 1) * 100
    mom = mom[cost.index.to_period("M").astype("int64") - np.r_[0, cost.index.to_period("M").astype("int64")[:-1]] == 1]
    cpi = q("select month as date, food_cpi_mom - 100 as food_cpi from fact_food_cpi")
    cpi["date"] = pd.to_datetime(cpi["date"])
    chk = mom.rename("basket").rename_axis("date").reset_index().merge(cpi, on="date").round(2)
    stats = {"items": len(qty), "base": BASE, "months_compared": len(chk), "corr_with_food_cpi": round(float(chk["basket"].corr(chk["food_cpi"])), 3),
             "mae_pp": round(float((chk["basket"] - chk["food_cpi"]).abs().mean()), 2),
             "full_month_share_by_region": coverage, "regions_with_index": int(idx["region"].nunique())}
    chk["date"] = chk["date"].dt.strftime("%Y-%m-%d")
    return idx, contrib, chk, stats


def world(m: pd.DataFrame, prod: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """J9: world price in sum and the domestic price, both as an index of the first common month."""
    wb = q("select series, period, usd from fact_world")
    fx = q("select substr(date,1,7) as period, avg(usd_uzs) as fx from fact_fx group by 1").set_index("period")["fx"]
    series, last = [], []
    for r in prod.dropna(subset=["external_series"]).itertuples():
        dom = m[(m["canonical_id"] == r.canonical_id) & (m["region"] == NATIONAL)].assign(period=lambda x: x["date"].str[:7]).set_index("period")["price"]
        usd = wb[wb["series"] == r.external_series].set_index("period")["usd"]
        t = pd.concat([dom.rename("domestic"), (usd * fx).rename("world")], axis=1).dropna().sort_index()
        if len(t) < 13:
            continue
        s = (t / t.iloc[0] * 100).round(1).reset_index(names="period")
        s.insert(0, "canonical_id", r.canonical_id)
        series.append(s)
        prev = str(pd.Period(t.index[-1], "M") - 12)
        if prev in t.index:
            d, w = ((t.iloc[-1] / t.loc[prev] - 1) * 100).round(1)[["domestic", "world"]]
            last.append({"canonical_id": r.canonical_id, "world_series": r.external_series, "period": t.index[-1],
                         "domestic_yoy_pct": d, "world_yoy_pct": w, "gap_pp": round(d - w, 1)})
    s = pd.concat(series, ignore_index=True)
    s["date"] = s.pop("period") + "-01"
    return s, pd.DataFrame(last).sort_values("gap_pp", ascending=False)


def weekly_latest() -> pd.DataFrame:
    """J12: last week of every product against the observed week 1, 4 and 52 weeks earlier."""
    d = q("select date, region, canonical_id, price from fact_price_weekly")
    w = d[d["region"] == NATIONAL].pivot_table(index="date", columns="canonical_id", values="price").sort_index()
    w.index = pd.to_datetime(w.index)

    def ago(weeks: int) -> pd.Series:
        dist = np.abs(w.index - (w.index[-1] - pd.Timedelta(weeks=weeks)))
        return w.iloc[int(dist.argmin())] if dist.min() <= pd.Timedelta(days=3) else pd.Series(np.nan, index=w.columns)

    now = w.iloc[-1]
    t = pd.DataFrame({"price": now, "week_pct": (now / ago(1) - 1) * 100, "month_pct": (now / ago(4) - 1) * 100, "year_pct": (now / ago(52) - 1) * 100})
    r = d[(d["date"] == d["date"].max()) & (d["region"] != NATIONAL)].sort_values("price").groupby("canonical_id")
    t = t.join(r.first()[["region", "price"]].set_axis(["min_region", "min_price"], axis=1))
    t = t.join(r.last()[["region", "price"]].set_axis(["max_region", "max_price"], axis=1))
    t.insert(0, "week", d["date"].max())
    return t.dropna(subset=["price"]).round(1).reset_index(names="canonical_id")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    m = q("select date, region, canonical_id, price from fact_price_monthly")
    prod = q("select * from dim_product")
    idx, contrib, chk, stats = basket(m, prod)
    ws, wl = world(m, prod)
    sup = supply(m)
    tables = {"corridor": corridor(m), "supply": sup, "index": idx, "contribution": contrib, "cpi_check": chk,
              "world": ws, "world_latest": wl, "weekly_latest": weekly_latest()}
    for n, t in tables.items():
        t.to_csv(OUT / f"{n}.csv", index=False, encoding="utf-8")
    # arithmetic checks: contributions must add up to the basket change; corridor must be ordered
    for k, g in contrib.groupby("months"):
        i = idx[idx["region"] == NATIONAL].set_index("date")["basket_cost"]
        end = i.index[-1]
        start = (pd.Timestamp(end) - pd.DateOffset(months=int(k))).strftime("%Y-%m-%d")
        assert abs(g["contribution_pp"].sum() - (i[end] / i[start] - 1) * 100) < 0.05, "contributions do not add up"
    c = tables["corridor"]
    assert ((c["min_price"] <= c["avg_price"] + 1) & (c["avg_price"] <= c["max_price"] + 1)).all(), "corridor order"
    (OUT / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print({n: len(t) for n, t in tables.items()})
    print(json.dumps(stats, ensure_ascii=False))
    name = prod.set_index("canonical_id")["name"]
    show = lambda t, n=6: print(t.assign(name=t["canonical_id"].map(name)).head(n).to_string(index=False))  # noqa: E731
    show(contrib[contrib["months"] == 1].sort_values("contribution_pp", key=abs, ascending=False))
    show(wl, 8)
    show(sup[(sup["is_latest"] == 1)].sort_values("tight_years", ascending=False)[["canonical_id", "year", "output_chg", "price_chg", "relative_price_chg", "tight_years"]], 8)
    show(tables["weekly_latest"].sort_values("month_pct", ascending=False), 5)


if __name__ == "__main__":
    main()
