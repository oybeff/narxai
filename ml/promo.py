"""Fake-discount detector + store-level unexplained spikes on daily SKU prices.

Reference rule: EU Omnibus Directive 2019/2161, art. 6a (Price Indication Directive) — an announced
price reduction must be measured from the LOWEST price applied during the 30 days before the promo.
Uzbekistan has no identical norm, so we use it as a transparent, internationally accepted yardstick.

For every promo episode (consecutive days with price_type = sku_promo) we compute:
  claimed_discount  = 1 - promo / crossed_out_price            (what the shop advertises)
  ref30             = min price actually charged in [start-30, start-1]
  real_discount_30  = 1 - promo / ref30                          (Omnibus discount)
  baseline          = median regular price in [start-90, start-31]
  pre_hike          = max regular price in [start-45, start-1] / baseline - 1
  crossed_charged   = was the crossed-out price ever actually charged in the 30 days before?

Rules -> verdict
  R1 omnibus_gap        claimed >= 5% and real_discount_30 < claimed - 5 pp
  R2 pre_promo_hike     pre_hike >= 10% and (1 - promo/baseline) <= 3%   (raised, then "discounted" back)
  R3 inflated_reference crossed price > 102% of any price charged in the previous 30 days
  fake        : R2 or R3, or R1 with real_discount_30 <= 0
  suspicious  : R1 only
  ok          : none

Output is evidence for a specialist, never a legal conclusion.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def _episodes(promo_mask: pd.Series) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    eps, start, prev = [], None, None
    for t, v in promo_mask.items():
        if v and start is None:
            start = t
        if not v and start is not None:
            eps.append((start, prev))
            start = None
        prev = t
    if start is not None:
        eps.append((start, prev))
    return eps


def analyze_promos(df: pd.DataFrame) -> list[dict]:
    """df: daily rows of ONE store+product: observed_at, price_uzs, regular_price_uzs, price_type."""
    d = df.copy()
    d["t"] = pd.to_datetime(d["observed_at"])
    d = d.set_index("t").sort_index()
    is_promo = d["price_type"].eq("sku_promo")
    regular = d["price_uzs"].where(~is_promo)
    out = []
    for start, end in _episodes(is_promo):
        promo = float(d.loc[start:end, "price_uzs"].median())
        crossed = float(d.loc[start:end, "regular_price_uzs"].median())
        w30 = d.loc[start - pd.Timedelta(days=30): start - pd.Timedelta(days=1), "price_uzs"]
        base_w = regular.loc[start - pd.Timedelta(days=90): start - pd.Timedelta(days=31)].dropna()
        hike_w = regular.loc[start - pd.Timedelta(days=45): start - pd.Timedelta(days=1)].dropna()
        if w30.empty:
            continue
        ref30 = float(w30.min())
        baseline = float(base_w.median()) if len(base_w) >= 14 else None
        claimed = 1 - promo / crossed if crossed else 0.0
        real30 = 1 - promo / ref30
        pre_hike = (float(hike_w.max()) / baseline - 1) if baseline and not hike_w.empty else None
        real_vs_base = (1 - promo / baseline) if baseline else None
        crossed_max_charged = float(w30.max())

        rules = []
        if claimed >= 0.05 and real30 < claimed - 0.05:
            rules.append("omnibus_gap")
        if pre_hike is not None and pre_hike >= 0.10 and real_vs_base is not None and real_vs_base <= 0.03:
            rules.append("pre_promo_hike")
        if crossed > crossed_max_charged * 1.02:
            rules.append("inflated_reference")
        if "pre_promo_hike" in rules or "inflated_reference" in rules or ("omnibus_gap" in rules and real30 <= 0):
            verdict = "fake"
        elif rules:
            verdict = "suspicious"
        else:
            verdict = "ok"
        out.append({
            "type": "promo_check", "verdict": verdict, "rules": rules,
            "promo_start": start.date().isoformat(), "promo_end": end.date().isoformat(),
            "promo_price": round(promo, 0), "crossed_price": round(crossed, 0),
            "claimed_discount_pct": round(claimed * 100, 1),
            "ref30_min_price": round(ref30, 0), "real_discount_30_pct": round(real30 * 100, 1),
            "baseline_price": round(baseline, 0) if baseline else None,
            "real_discount_vs_baseline_pct": round(real_vs_base * 100, 1) if real_vs_base is not None else None,
            "pre_promo_hike_pct": round(pre_hike * 100, 1) if pre_hike is not None else None,
            "max_charged_30d": round(crossed_max_charged, 0),
        })
    return out


def store_spikes(daily: pd.DataFrame, min_jump: float = 0.15, peer_max: float = 0.03, window: int = 7) -> list[dict]:
    """Regular-price jumps in one store that peers (same canonical product, same region) did not make.

    daily: rows with store, canonical_id, observed_at, price_uzs, price_type (regular days only used).
    """
    d = daily[daily["price_type"] == "sku_regular"].copy()
    d["t"] = pd.to_datetime(d["observed_at"])
    out = []
    for cid, g in d.groupby("canonical_id"):
        w = g.pivot_table(index="t", columns="store", values="price_uzs").sort_index().asfreq("D").ffill()
        if w.shape[1] < 3:
            continue
        chg = w / w.shift(window) - 1
        for store in w.columns:
            peers = chg.drop(columns=store).median(axis=1)
            hit = chg[store].ge(min_jump) & peers.abs().le(peer_max)
            if not hit.any():
                continue
            t = hit[hit].index[0]  # first day of the episode
            out.append({
                "type": "store_spike", "store": store, "canonical_id": cid, "date": t.date().isoformat(),
                "change_pct": round(float(chg.loc[t, store]) * 100, 1),
                "peers_median_change_pct": round(float(peers.loc[t]) * 100, 1),
                "price_before": round(float(w[store].shift(window).loc[t]), 0),
                "price_after": round(float(w.loc[t, store]), 0),
                "peers_price_median": round(float(w.drop(columns=store).loc[t].median()), 0),
                "window_days": window,
            })
    return out
