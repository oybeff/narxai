"""Build the analytics warehouse (SQLite star schema) from the four official sources.

    python analytics/warehouse/build.py

Works from the saved snapshots in data/ (no network), so the result is repeatable.
Data-quality checks run before anything is published: if a blocking check fails, the
previous warehouse stays in place and the script exits with code 1.
Suspicious prices are flagged, never deleted or imputed. Weekly and monthly prices stay in separate tables.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "analytics" / "eda")]
import eda  # noqa: E402
from backend.app.collectors.siat import parse_period  # noqa: E402
from ml.index import DEFAULT_BASKET  # noqa: E402

OUT = Path(__file__).resolve().parent / "output"
DW = OUT / "narxai_dw.sqlite"
RAW = {
    "narxstat": ROOT / "data/raw/narxstat_dataset.json",
    "cbu": ROOT / "data/analytics/fx_daily.csv",
    "worldbank": ROOT / "data/raw/wb_pink_monthly.csv",
    "siat_cpi": ROOT / "data/raw/siat_1286.json",
    "siat_production": ROOT / "data/raw/siat_production.csv",
}


def food_cpi() -> pd.DataFrame:
    """Official food CPI, % to previous month (SIAT 1286, row 1.02)."""
    raw = json.loads(RAW["siat_cpi"].read_text(encoding="utf-8"))
    raw = raw[0] if isinstance(raw, list) else raw
    row = next(r for r in raw["data"] if "1.02" in r.values())
    out = [(parse_period(k)[:10], float(v)) for k, v in row.items() if parse_period(k) and v not in (None, "")]
    return pd.DataFrame(out, columns=["month", "food_cpi_mom"])


def features(w: pd.DataFrame, fx: pd.DataFrame) -> pd.DataFrame:
    """Region x product x week features; every value uses that week or earlier only."""
    f = w[w["region"] != eda.NATIONAL][["date", "canonical_id", "region", "price"]].copy()
    f["ln_price"] = np.log(f["price"])
    f["peer_ln"] = f.groupby(["canonical_id", "date"])["ln_price"].transform("median")
    f["gap"] = f["ln_price"] - f["peer_ln"]
    f = f.sort_values(["canonical_id", "region", "date"])
    g = f.groupby(["canonical_id", "region"])
    f["days_since_prev"] = g["date"].diff().dt.days
    ok1, ok4 = f["days_since_prev"] <= eda.MAX_STEP_DAYS, g["date"].diff(4).dt.days <= 4 * eda.MAX_STEP_DAYS
    f["d1"], f["d4"] = g["ln_price"].diff().where(ok1), g["ln_price"].diff(4).where(ok4)
    f["gap_d1"], f["gap_d4"] = g["gap"].diff().where(ok1), g["gap"].diff(4).where(ok4)
    f["gap_base26"] = g["gap"].transform(lambda s: s.shift(1).rolling(26, min_periods=13).median())
    rate = fx.set_index("date")["usd_uzs"].sort_index()
    f["usd_uzs"] = rate.reindex(rate.index.union(f["date"].unique())).ffill().reindex(f["date"]).values
    return f


def checks(w: pd.DataFrame, m: pd.DataFrame, n_weeks: int) -> pd.DataFrame:
    raw = json.loads(RAW["narxstat"].read_text(encoding="utf-8"))
    rows = []

    def add(name: str, value, limit: str, ok: bool, blocking: bool = True) -> None:
        rows.append((name, str(value), limit, int(ok), int(blocking)))

    # decoded national price in the last week against the price the API itself reports
    latest = {eda.PRODUCT_MAP[int(p["productId"])]: p["price"] for p in raw["products"] if int(p["productId"]) in eda.PRODUCT_MAP}
    last = w[(w["region"] == eda.NATIONAL) & (w["date"] == pd.Timestamp(raw["allDates"][-1]))].set_index("canonical_id")["price"]
    same = sum(c in last.index and abs(last[c] - v) <= 1 for c, v in latest.items())
    add("narxstat_latest_price_matches_api", f"{same}/{len(latest)}", "all", same == len(latest))
    dup = int(w.duplicated(eda.KEY + ["date"]).sum()) + int(m.duplicated(eda.KEY + ["date"]).sum())
    add("duplicate_keys", dup, "0", dup == 0)
    bad = int((w["price"] <= 0).sum() + (m["price"] <= 0).sum())
    add("non_positive_prices", bad, "0", bad == 0)
    a = w.assign(month=w["date"].dt.to_period("M")).groupby(eda.KEY + ["month"])["price"].mean().rename("weekly").reset_index()
    a = a.merge(m.assign(month=m["date"].dt.to_period("M")).rename(columns={"price": "siat"})[eda.KEY + ["month", "siat"]],
                on=eda.KEY + ["month"])
    dev = (a["weekly"] / a["siat"] - 1).abs()
    add("weekly_vs_siat_mean_gap", f"{dev.mean():.4f}", "<= 0.02", dev.mean() <= 0.02)
    worst = dev.groupby(a["canonical_id"]).mean()
    add("weekly_vs_siat_worst_product_gap", f"{worst.max():.4f} ({worst.idxmax()})", "<= 0.05", worst.max() <= 0.05)
    add("weeks_in_snapshot", n_weeks, ">= 300", n_weeks >= 300)
    by = w.groupby(eda.KEY)
    jumps = int((by["price"].pct_change().where(by["date"].diff().dt.days <= eda.MAX_STEP_DAYS).abs() > eda.JUMP).sum())
    add("weekly_changes_over_50pct_flagged", jumps, "info", True, blocking=False)
    return pd.DataFrame(rows, columns=["check_name", "value", "limit_rule", "passed", "blocking"])


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    w, n_weeks = eda.load_weekly()
    m = eda.load_monthly()
    q = checks(w, m, n_weeks)
    print(q.to_string(index=False))
    if ((q["passed"] == 0) & (q["blocking"] == 1)).any():
        print("BLOCKED: data-quality check failed, warehouse not updated")
        return 1

    g = w.groupby(eda.KEY)
    w["change"] = g["price"].pct_change().where(g["date"].diff().dt.days <= eda.MAX_STEP_DAYS)
    w["suspicious"] = (w["change"].abs() > eda.JUMP).astype(int)
    fx = pd.read_csv(RAW["cbu"], parse_dates=["date"])
    fx = fx[fx["ccy"] == "USD"].assign(usd_uzs=lambda d: d["uzs_per_unit"] / d["nominal"])[["date", "usd_uzs", "rate_date"]]
    wb = pd.read_csv(RAW["worldbank"])[["series", "period", "usd", "unit"]].drop_duplicates(["series", "period"])
    eda.main()  # the audit must come from the same snapshot as the prices
    audit = pd.read_csv(eda.OUT / "product_audit.csv")

    prod = audit[["canonical_id", "name", "unit", "model_ready", "volatile", "external_series"]].copy()
    with sqlite3.connect(f"file:{(ROOT / 'data/narxai.db').as_posix()}?mode=ro", uri=True) as con:
        names = pd.read_sql("select canonical_id, max(name_raw) as name, max(unit) as unit from prices "
                            "where source_id like 'siat:%' group by canonical_id", con)
    extra = names[~names["canonical_id"].isin(prod["canonical_id"])]  # monthly-only products
    prod = pd.concat([prod, extra.assign(model_ready=False, volatile=False)], ignore_index=True)
    prod[["model_ready", "volatile"]] = prod[["model_ready", "volatile"]].astype(bool).astype(int)
    prod["basket_qty"] = prod["canonical_id"].map(DEFAULT_BASKET)
    regions = pd.DataFrame({"region": sorted(w["region"].unique())})
    regions["is_national"] = (regions["region"] == eda.NATIONAL).astype(int)
    days = pd.DataFrame({"date": pd.date_range(m["date"].min(), max(w["date"].max(), fx["date"].max()))})
    days = days.assign(year=days["date"].dt.year, month=days["date"].dt.month,
                       iso_week=days["date"].dt.isocalendar().week.astype(int))
    built = datetime.now(timezone.utc).isoformat(timespec="seconds")
    raw_log = pd.DataFrame([(k, p.relative_to(ROOT).as_posix(), hashlib.sha256(p.read_bytes()).hexdigest(),
                             p.stat().st_size, built) for k, p in RAW.items()],
                           columns=["source", "path", "sha256", "bytes", "loaded_at"])
    tables = {
        "dim_product": prod, "dim_region": regions, "dim_date": days,
        "fact_price_weekly": w[["date", "region", "canonical_id", "price", "change", "suspicious"]],
        "fact_price_monthly": m[["date", "region", "canonical_id", "price"]],
        "fact_fx": fx, "fact_world": wb, "fact_food_cpi": food_cpi(),
        "fact_production": pd.read_csv(RAW["siat_production"]).rename(columns={"product_id": "canonical_id", "value": "output"}),
        "feature_weekly": features(w, fx),
        "dq_check": q.assign(built_at=built), "raw_file": raw_log,
    }
    tmp = DW.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    for name, df in tables.items():
        df = df.copy()
        for c in df.select_dtypes("datetime").columns:
            df[c] = df[c].dt.strftime("%Y-%m-%d")
        df.to_sql(name, con, index=False)
    for name in ("fact_price_weekly", "fact_price_monthly", "feature_weekly"):
        con.execute(f"create unique index ux_{name} on {name}(canonical_id, region, date)")
    con.execute("create unique index ux_product on dim_product(canonical_id)")
    con.commit()
    for name in tables:
        print(f"{name:20s} {con.execute(f'select count(*) from {name}').fetchone()[0]:>8}")
    con.close()
    tmp.replace(DW)
    print("OK", DW)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
