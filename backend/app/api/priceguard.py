"""Inspector dashboard endpoints, served from the analytic tables in data/narxai/pbi/.

Built by scripts/build_dataset.py + scripts/powerbi_analytics.py. Real tables come from
NarxStat (weekly) and SIAT (monthly); `demo_*` tables are synthetic and always returned
with is_demo=true. A score ranks what to check first. It is not a probability and not a
finding of a violation.
"""
from __future__ import annotations

import json
from functools import lru_cache

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException, Query

from backend.app.core import db
from backend.app.core.config import DATA_DIR

router = APIRouter(prefix="/api/priceguard", tags=["priceguard"])

DIR = DATA_DIR / "narxai" / "pbi"
NATIONAL = "Республика Узбекистан"
PARTS = ["c_local", "c_move", "c_gap", "c_persist"]
DISCLAIMER = ("Балл показывает, что проверить в первую очередь. Это не вероятность и не вывод о нарушении.")


@lru_cache(maxsize=8)
def table(name: str) -> pd.DataFrame:
    path = DIR / f"{name}.csv"
    if not path.exists():
        raise HTTPException(503, "Аналитические таблицы не построены: python scripts/powerbi_analytics.py")
    df = pd.read_csv(path, low_memory=False)
    if "product_name" in df.columns and "canonical_product_id" in df.columns:
        df["product_name"] = df["canonical_product_id"].map(russian_names()).fillna(df["product_name"])
    return df


@lru_cache(maxsize=1)
def russian_names() -> dict:
    """The UI is in Russian and translates names itself; weekly sources carry Uzbek names."""
    with db.session() as con:
        rows = con.execute("select distinct canonical_id, name_ru from prices where source_id like 'siat:%'").fetchall()
    return {r[0]: r[1] for r in rows}


def records(df: pd.DataFrame) -> list[dict]:
    """JSON-safe rows: missing values become null."""
    return json.loads(df.replace([np.inf, -np.inf], np.nan).to_json(orient="records", force_ascii=False))


@router.get("/meta")
def meta():
    w = table("weekly")
    return {"products": records(table("dim_product")), "regions": sorted(w["region"].unique()),
            "last_date": w["date"].max(), "first_date": w["date"].min(), "disclaimer": DISCLAIMER}


@router.get("/overview")
def overview(product_id: str, region: str = NATIONAL, threshold: int = Query(60, ge=20, le=95)):
    w = table("weekly")
    product = w[w["canonical_product_id"] == product_id]
    if product.empty:
        raise HTTPException(404, f"unknown product {product_id}")

    idx = table("index")
    series = idx[idx["region"] == region][["date", "basket_index", "change_year_pct"]]
    if series.empty:
        raise HTTPException(404, f"no index for {region}")

    g = product.groupby("date")["current_price"]
    band = pd.DataFrame({"min": g.min(), "median": g.median(), "max": g.max()})
    low = product.loc[g.idxmin(), ["date", "region"]].set_index("date")["region"]
    high = product.loc[g.idxmax(), ["date", "region"]].set_index("date")["region"]
    band = band.assign(min_region=low, max_region=high).reset_index()

    latest = w[w["is_latest"] == 1]
    worst = latest.loc[latest.groupby("region")["risk_score"].idxmax(),
                       ["region", "risk_score", "product_name", "canonical_product_id", "date"]]
    points = worst.merge(table("dim_region"), on="region", how="left")
    return {
        "region": region, "index": records(series), "last_index": records(series.tail(1))[0],
        "band": records(band.tail(156)), "map": records(points),
        "counts": {"first": int((latest["risk_score"] >= threshold).sum()),
                   "watch": int(((latest["risk_score"] >= threshold - 20) & (latest["risk_score"] < threshold)).sum()),
                   "series": int(len(latest))},
    }


@router.get("/queue")
def queue(threshold: int = Query(60, ge=20, le=95), region: str | None = None, product_id: str | None = None,
          limit: int = Query(15, ge=5, le=100)):
    """One row per product and region: its highest score over the latest four weeks."""
    w = table("weekly")
    latest = w[(w["is_latest"] == 1) & (w["risk_score"] >= threshold - 20)]
    if region and region != NATIONAL:
        latest = latest[latest["region"] == region]
    if product_id:
        latest = latest[latest["canonical_product_id"] == product_id]
    best = (latest.sort_values(["risk_score", "date"], ascending=False)
            .drop_duplicates(["region", "canonical_product_id"]))
    cols = ["date", "region", "canonical_product_id", "product_name", "unit", "current_price", "change_week_pct",
            "change_4w_pct", "gap_to_median_pct", "risk_score", "reasons", "usd_uzs", "external_price_idx"] + PARTS
    return {"total": int(len(best)), "rows": records(best[cols].head(limit)), "disclaimer": DISCLAIMER}


@router.get("/history")
def history(region: str, product_id: str, weeks: int = Query(104, ge=12, le=208)):
    w = table("weekly")
    d = w[(w["region"] == region) & (w["canonical_product_id"] == product_id)].sort_values("date")
    if d.empty:
        raise HTTPException(404, "no series")
    others = w[w["canonical_product_id"] == product_id].groupby("date")["current_price"].median()
    d = d.assign(median_regions=d["date"].map(others))
    return {"rows": records(d[["date", "current_price", "median_regions", "risk_score", "usd_uzs"]].tail(weeks)),
            "source": "NarxStat (narx.stat.uz), еженедельные средние цены по региону"}


@router.get("/passthrough")
def passthrough():
    return {"rows": records(table("passthrough")),
            "method": "Региональные фиксированные эффекты, помесячные данные SIAT с 2019 г., "
                      "ошибки кластеризованы по месяцам. Связь статистическая, не доказательство причины."}


@router.get("/demo")
def demo(limit: int = Query(12, ge=5, le=100)):
    """Fake discounts and simultaneous rises on SYNTHETIC shops."""
    a = table("demo_alerts")
    flagged = a[(a["action"] != "Норма") & (a["period"] == "проверка")]
    top = flagged.sort_values(["model_score", "date"], ascending=False).head(limit)
    cols = ["date", "region", "canonical_product_id", "product_name", "merchant_id", "current_price", "old_price", "min_price_30d",
            "others_rose", "model_score", "action", "reasons"]
    return {"is_demo": True, "rows": records(top[cols]), "metrics": records(table("demo_metrics")),
            "counts": {"fake_discount": int(a["rule_fake_discount"].sum()), "sync": int(a["rule_sync"].sum()),
                       "flagged_test": int(len(flagged))},
            "note": "Магазины, акции и события вымышлены. Качество измерено на тестовом стенде, а не на рынке; "
                    "правило 30 дней повторяет то, как заложены случаи, поэтому его оценка высока по построению."}
