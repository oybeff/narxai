"""Real store snapshots (data/stores/*.csv, J3) vs the market level (SIAT monthly, same region).

One observation date -> the EU Omnibus 30-day rule can NOT be checked (ml/promo.py needs a daily
series). What one snapshot does show: the struck-through ("old") price and the promo price per unit,
each as a multiple of the latest SIAT market price for the same product and region.

Flag (a hypothesis for a specialist, never a conclusion):
  discount_to_market_level  old price >= 1.15x market AND promo price <= 1.05x market:
                            the "discount" only brings the price down to the ordinary market level.
A supermarket being above a dehkan market is normal by itself — only the ratio pattern is a signal.
"""
from __future__ import annotations

import math

import pandas as pd

OLD_MIN = 1.15
PROMO_MAX = 1.05
PER_UNIT = {"pcs": 10.0}  # SIAT eggs are priced per 10 pieces


def unit_price(price: float, pack_qty: float | None, unit: str | None) -> float | None:
    """Price per SIAT unit: kg / l from grams / ml, 10 pcs for eggs; loose goods are per kg already."""
    if price is None or (isinstance(price, float) and math.isnan(price)):
        return None
    if pack_qty is None or (isinstance(pack_qty, float) and math.isnan(pack_qty)) or not unit or unit != unit:
        return float(price)  # sold by weight: the shelf price is per kg
    if unit in ("kg", "l"):
        return float(price) / (float(pack_qty) / 1000.0)
    if unit == "pcs":
        return float(price) / float(pack_qty) * PER_UNIT["pcs"]
    return None


def compare(stores: pd.DataFrame, market: dict[str, tuple[float, str]], names: dict[str, str]) -> list[dict]:
    """stores: rows of the prices contract with canonical_id and match_status; market: id -> (price, period)."""
    out = []
    for _, r in stores.iterrows():
        cid = r.get("canonical_id")
        if not isinstance(cid, str) or cid not in market:
            continue
        mp, period = market[cid]
        up = unit_price(r["price_uzs"], r.get("pack_qty"), r.get("unit"))
        reg = r.get("regular_price_uzs")
        old_up = unit_price(reg, r.get("pack_qty"), r.get("unit")) if reg == reg and reg else None
        promo_ratio = up / mp if up and mp else None
        old_ratio = old_up / mp if old_up and mp else None
        flag = None
        if r.get("price_type") == "sku_promo" and old_ratio and promo_ratio \
                and old_ratio >= OLD_MIN and promo_ratio <= PROMO_MAX:
            flag = "discount_to_market_level"
        out.append({
            "store": r.get("store"), "region": r.get("region"), "observed_at": r.get("observed_at"),
            "name_raw": r.get("name_raw"), "canonical_id": cid, "product": names.get(cid, cid),
            "match_status": r.get("match_status"), "price_type": r.get("price_type"),
            "price": float(r["price_uzs"]), "old_price": float(reg) if old_up else None,
            "discount_pct": round((1 - float(r["price_uzs"]) / float(reg)) * 100, 1) if old_up else None,
            "unit_price": round(up, 0) if up else None, "old_unit_price": round(old_up, 0) if old_up else None,
            "market_price": round(mp, 0), "market_period": period,
            "ratio_to_market": round(promo_ratio, 2) if promo_ratio else None,
            "old_ratio_to_market": round(old_ratio, 2) if old_ratio else None,
            "flag": flag, "source_url": r.get("source_url"),
        })
    return sorted(out, key=lambda x: (x["flag"] is None, -(x["old_ratio_to_market"] or 0)))
