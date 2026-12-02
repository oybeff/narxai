"""Shared loaders: monthly SIAT price panel and macro factors."""
from __future__ import annotations

import numpy as np
import pandas as pd

from backend.app.core import db


def monthly_panel(con, region: str | None = None) -> pd.DataFrame:
    """Long panel: product_id, name_ru, unit, region, period(datetime), price. SIAT aggregates only."""
    sql = ("SELECT canonical_id AS product_id, name_ru, name_uz, unit, region, observed_at, price_uzs "
           "FROM prices WHERE source_id LIKE 'siat:%' AND frequency='monthly'")
    params: tuple = ()
    if region:
        sql += " AND region=?"
        params = (region,)
    df = db.read_df(con, sql, params)
    df["period"] = pd.to_datetime(df["observed_at"])
    return df.rename(columns={"price_uzs": "price"}).drop(columns="observed_at")


def factors(con) -> pd.DataFrame:
    f = db.read_df(con, "SELECT period, usd_uzs, cpi_mom FROM factors ORDER BY period")
    f["period"] = pd.to_datetime(f["period"])
    f = f.set_index("period").sort_index()
    f["usd_dlog"] = np.log(f["usd_uzs"]).diff()
    return f


def wide(panel: pd.DataFrame) -> pd.DataFrame:
    """period x product price matrix for a single region."""
    return panel.pivot_table(index="period", columns="product_id", values="price").sort_index().asfreq("MS")


def weekly_panel(con, region: str | None = None) -> pd.DataFrame:
    """NarxStat weekly prices: product_id (= SIAT canonical id), region, observed_at, price.
    Kept separate from the monthly SIAT panel (different frequency, ТЗ)."""
    sql = ("SELECT canonical_id AS product_id, region, observed_at, price_uzs AS price FROM prices "
           "WHERE source_id='narxstat' AND frequency='weekly'")
    params: tuple = ()
    if region:
        sql += " AND region=?"
        params = (region,)
    return db.read_df(con, sql, params)
