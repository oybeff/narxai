"""Warehouse results for the website: analytics outputs -> frontend/src/data/*.json (bundled by Vite, no backend change).

    python analytics/site/export.py     # after analytics/run_all.py
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DW = ROOT / "analytics/warehouse/output/narxai_dw.sqlite"
MARKET = ROOT / "analytics/market/output"
OUT = ROOT / "frontend/src/data"
NATIONAL = "Республика Узбекистан"
WEEKS = 156


def clean(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    return v.item() if hasattr(v, "item") else v


def records(df: pd.DataFrame) -> list[dict]:
    return [{k: clean(v) for k, v in r.items()} for r in df.to_dict("records")]


def dump(name: str, obj) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / f"{name}.json"
    p.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    print(f"{p.name:16s} {p.stat().st_size / 1024:8.0f} KB")


def main() -> None:
    with sqlite3.connect(f"file:{DW.as_posix()}?mode=ro", uri=True) as con:
        prod = pd.read_sql("select canonical_id, name, unit from dim_product", con)
        w = pd.read_sql("select date, region, canonical_id, price from fact_price_weekly", con)
        checks = pd.read_sql("select check_name, value, passed from dq_check", con)
    with sqlite3.connect(f"file:{(ROOT / 'data/narxai.db').as_posix()}?mode=ro", uri=True) as con:
        ru = pd.read_sql("select canonical_id, max(name_raw) as ru from prices where source_id like 'siat:%' group by 1", con).set_index("canonical_id")["ru"]
    names = {r.canonical_id: {"ru": ru.get(r.canonical_id, r.name), "uz": r.name} for r in prod.itertuples()}

    c = pd.read_csv(MARKET / "corridor.csv")
    regions = sorted(set(c["min_region"]) | set(c["max_region"]))
    ix = {r: i for i, r in enumerate(regions)}
    dump("corridor", {"regions": regions, "series": {
        pid: [[r.date[:7], round(r.avg_price), round(r.min_price), round(r.max_price), ix[r.min_region], ix[r.max_region], int(r.n_regions)] for r in g.itertuples()]
        for pid, g in c.groupby("canonical_id")}})

    s = pd.read_csv(MARKET / "supply.csv")
    latest = s[s["is_latest"] == 1].sort_values(["tight_years", "relative_price_chg"], ascending=False)
    cols = ["canonical_id", "label", "year", "output_chg", "price_chg", "relative_price_chg", "tight_years"]
    dump("supply", {"names": names, "latest": records(latest[cols]), "series": {
        pid: records(g[["year", "output", "price", "output_chg", "relative_price_chg", "output_break"]]) for pid, g in s.groupby("canonical_id")},
        "unit": {pid: g["unit"].iloc[0] for pid, g in s.groupby("canonical_id")}, "label": {pid: g["label"].iloc[0] for pid, g in s.groupby("canonical_id")}})

    contrib, idx = pd.read_csv(MARKET / "contribution.csv"), pd.read_csv(MARKET / "index.csv")
    nat = idx[idx["region"] == NATIONAL]
    stats = json.loads((MARKET / "stats.json").read_text(encoding="utf-8"))
    month = contrib[contrib["months"] == 1].sort_values("contribution_pp", key=abs, ascending=False)
    dump("inflation", {"names": names, "period": nat["date"].iloc[-1][:7], "base": stats["base"], "items": stats["items"],
                       "index": float(nat["index_value"].iloc[-1]), "basket_change_pct": round(float(month["contribution_pp"].sum()), 2),
                       "contribution": records(month[["canonical_id", "change_pct", "contribution_pp"]]),
                       "cpi": records(pd.read_csv(MARKET / "cpi_check.csv").tail(36)), "months_compared": stats["months_compared"],
                       "corr": stats["corr_with_food_cpi"], "mae": stats["mae_pp"]})

    wl, ws = pd.read_csv(MARKET / "world_latest.csv"), pd.read_csv(MARKET / "world.csv")
    dump("world", {"names": names, "latest": records(wl), "series": {
        pid: [[r.date[:7], r.domestic, r.world] for r in g.itertuples()] for pid, g in ws.groupby("canonical_id")}})

    t = pd.read_csv(MARKET / "weekly_latest.csv").sort_values("month_pct", ascending=False)
    nat_w = w[w["region"] == NATIONAL].pivot_table(index="date", columns="canonical_id", values="price").sort_index().tail(WEEKS)
    band = w[w["region"] != NATIONAL].groupby(["date", "canonical_id"])["price"].agg(["min", "max"]).unstack()
    lo, hi = band["min"].reindex(nat_w.index), band["max"].reindex(nat_w.index)
    num = lambda v: None if pd.isna(v) else round(float(v))  # noqa: E731
    series = {p: [[num(nat_w[p][d]), num(lo[p][d]), num(hi[p][d])] for d in nat_w.index] for p in nat_w.columns}
    sig = pd.read_csv(ROOT / "analytics/anomaly/output/signals.csv")
    last = pd.Timestamp(w["date"].max())
    # seasonal label per product, not per series: most of its regional series must be volatile
    seasonal = sig.assign(v=sig["group"] == "volatile").groupby("canonical_id")["v"].mean() >= 0.5
    sig["group"] = sig["canonical_id"].map(seasonal).map({True: "volatile", False: "stable"})
    # J12: over the episode (week before first_week -> last_week), did the other regions rise at least half as much?
    pr = w[w["region"] != NATIONAL].pivot_table(index="date", columns=["canonical_id", "region"], values="price").sort_index()
    def market_wide(r) -> bool:
        p = pr.get(r["canonical_id"])
        if p is None or r["region"] not in p or r["first_week"] not in p.index or r["last_week"] not in p.index:
            return False
        i = p.index.get_loc(r["first_week"])
        if i == 0:
            return False
        change = p.loc[r["last_week"]] / p.iloc[i - 1] - 1
        own, others = change[r["region"]], change.drop(r["region"]).dropna().median()
        return bool(own > 0 and others >= 0.5 * own)
    sig["scope_label"] = sig.apply(lambda r: "весь рынок" if market_wide(r) else "только этот регион", axis=1)
    sig = sig[(sig["scope"] == "region") & (pd.to_datetime(sig["last_week"]) > last - pd.Timedelta(weeks=26))].sort_values("last_week", ascending=False)
    am = json.loads((ROOT / "analytics/anomaly/output/metrics.json").read_text(encoding="utf-8"))
    test = {r["method"]: r for r in am["regional"] if r["group"] == "stable"}
    dump("weekly", {"names": names, "week": w["date"].max(), "items": records(t.drop(columns="week")), "weeks": list(nat_w.index), "series": series,
                    "signals": records(sig[["first_week", "last_week", "region", "canonical_id", "price", "expected", "excess_pct", "strength", "group", "scope_label", "reason_1", "reason_2"]].round(2)),
                    "checks": {"passed": int(checks["passed"].sum()), "total": len(checks)},
                    "test": {"slow_boost": round(test["boosting"]["ramp4_10"] * 100), "slow_simple": round(test["weekly rise"]["ramp4_10"] * 100),
                             "common_boost": round(am["hard_negative_15pct_in_all_regions"]["boosting"] * 100, 1),
                             "common_simple": round(am["hard_negative_15pct_in_all_regions"]["weekly rise"] * 100, 1)}})


if __name__ == "__main__":
    main()
