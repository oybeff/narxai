"""Mentor features: price corridor, supply vs demand, product inflation vs CPI, world prices,
neighbouring countries, >20% rise flags, marketplace fake discounts and credit-ad compliance.

Contract for the dashboard: docs/DATA.md §"Market API". All prices in UZS unless the field says usd.
"""
from __future__ import annotations

from functools import lru_cache

import pandas as pd
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from backend.app.collectors import market_sources as ms
from backend.app.core.config import RAW_DIR
from backend.app.core.respcache import cached
from ml import market as mk
from ml import marketplace as mp
from backend.app.collectors.narxstat import current_basket

router = APIRouter(prefix="/api", tags=["market"])
DISCLAIMER = "Сигнал требует проверки специалистом и не является выводом о нарушении закона."


def _main():
    from backend.app import main  # lazy: main imports this router
    return main


@lru_cache(maxsize=1)
def _production() -> pd.DataFrame:
    return ms.load("production")


@lru_cache(maxsize=1)
def _world() -> pd.DataFrame:
    return ms.load("world")


@lru_cache(maxsize=1)
def _neighbours() -> pd.DataFrame:
    return ms.load("neighbours")


@lru_cache(maxsize=1)
def _usd() -> pd.Series:
    return _main().fac()["usd_uzs"].dropna()


@lru_cache(maxsize=1)
def _cpi() -> pd.DataFrame:
    p = RAW_DIR / "siat_1286.json"
    return mk.official_cpi(p) if p.exists() else pd.DataFrame()


def _names() -> dict[str, str]:
    pr = _main().products()
    return dict(zip(pr["product_id"], pr["name_ru"]))


def _product(pid: str) -> str:
    _main()._check_product(pid)
    return _names().get(pid, pid)


# ---------------------------------------------------------------- highest / lowest
@router.get("/market/corridor")
@cached
def corridor(product_id: str, date_from: str | None = None, store_date_from: str | None = None):
    """Monthly SIAT corridor across regions + (separately) daily store corridor if stores carry the item."""
    name = _product(product_id)
    m = _main()
    return m._clean({"product_id": product_id, "name": name,
                     "unit_label": m._unit_label(m.products().set_index("product_id").loc[product_id, "unit"]),
                     "regions": mk.regional_corridor(m.panel(), product_id, date_from),
                     "stores": mk.store_corridor(m.sku_daily(), product_id, store_date_from)})


# ---------------------------------------------------------------- supply vs demand
@router.get("/market/supply")
@cached
def supply(product_id: str, region: str = mk.NATIONAL):
    name = _product(product_id)
    out = mk.supply_demand(_production(), _main().panel(), product_id, region)
    return _main()._clean({"name": name, **out, "disclaimer": DISCLAIMER})


@router.get("/market/supply/regions")
@cached
def supply_regions(product_id: str, year: int | None = None):
    """Where more / less is produced (output by region, share, y/y) next to the regional price."""
    name = _product(product_id)
    out = mk.regional_supply(_production(), _main().panel(), product_id, year)
    return _main()._clean({"name": name, "source": "SIAT: производство по регионам (год) и цены (месяц → средняя за год)",
                           "frequency": "annual", **out, "disclaimer": DISCLAIMER})


@router.get("/market/supply/overview")
@cached
def supply_overview():
    """Latest year per product: market state; persistent shortage on top (where investment is needed)."""
    rows = mk.supply_overview(_production(), _main().panel(), _names())
    return _main()._clean({"source": "SIAT: производство (год) и цены", "frequency": "annual",
                           "invest_rule": "2+ года подряд рост цены при нехватке предложения или опережающем спросе",
                           "products": rows, "disclaimer": DISCLAIMER})


# ---------------------------------------------------------------- inflation
@router.get("/market/inflation")
@cached
def inflation(period: str | None = None, months: int = Query(1, ge=1, le=12), region: str = mk.NATIONAL):
    """Basket change over `months` to `period` and each product's contribution (p.p.); CPI reconciliation."""
    m = _main()
    m._check_region(region)
    w = m.region_wide(region)
    t = pd.Timestamp(period) if period else w.dropna(how="all").index.max()
    total, items = mk.contributions(w, current_basket()[0], t, months)
    names = _names()
    for it in items:
        it["name"] = names.get(it["product_id"], it["product_id"])
    cpi = _cpi()
    return m._clean({"region": region, "period": t.strftime("%Y-%m"), "months": months,
                     "basket_change_pct": total, "items": items,
                     "formula": "C_i = q_i·(p_i,t − p_i,t−k) / Σ q_j·p_j,t−k × 100; сумма C_i = изменение индекса корзины",
                     "weights": current_basket()[1],
                     "cpi_check": mk.basket_vs_cpi(m.region_wide(mk.NATIONAL), current_basket()[0], cpi) if len(cpi) else None})


@router.get("/market/inflation/product")
@cached
def inflation_product(product_id: str, region: str = mk.NATIONAL, last_n: int = Query(36, ge=12, le=160)):
    name = _product(product_id)
    m = _main()
    m._check_region(region)
    return m._clean({"product_id": product_id, "name": name, "region": region, "source": "SIAT", "frequency": "monthly",
                     "series": mk.product_inflation(m.region_wide(region), product_id, last_n)})


# ---------------------------------------------------------------- world
@router.get("/market/world")
@cached
def world(product_id: str):
    name = _product(product_id)
    out = mk.world_compare(_world(), _main().region_wide(mk.NATIONAL), _usd(), product_id)
    return _main()._clean({"name": name, **out})


@router.get("/market/world/overview")
@cached
def world_overview():
    w = _world()
    pids = sorted({p for ps in w["products"].dropna() for p in str(ps).split(",") if p})
    rows = []
    names = _names()
    for pid in pids:
        r = mk.world_compare(w, _main().region_wide(mk.NATIONAL), _usd(), pid)
        if r.get("latest"):
            rows.append({"product_id": pid, "name": names.get(pid, pid), "world_series": r["world_series"],
                         **r["latest"], "pass_through": r["pass_through"]})
    return _main()._clean({"source": "World Bank Pink Sheet + курс ЦБ РУз; SIAT", "frequency": "monthly",
                           "products": sorted(rows, key=lambda x: -(x["gap_pp"] or 0))})


# ---------------------------------------------------------------- neighbours
@router.get("/market/neighbours")
@cached
def neighbours(product_id: str):
    name = _product(product_id)
    return _main()._clean({"name": name, **mk.neighbours_compare(_neighbours(), _usd(), product_id),
                           "disclaimer": DISCLAIMER})


@router.get("/market/neighbours/overview")
@cached
def neighbours_overview():
    rows = []
    for pid in sorted(_neighbours()["product_id"].unique()):
        r = mk.neighbours_compare(_neighbours(), _usd(), pid)
        if r.get("verdict"):
            rows.append({"product_id": pid, "name": _names().get(pid, pid), **r["verdict"],
                         "countries": [{k: x[k] for k in ("country", "country_ru", "price_usd", "price_uzs", "yoy_usd_pct", "period")}
                                       for x in r["latest"]]})
    return _main()._clean({"source": "FAO GIEWS FPMA", "products": sorted(rows, key=lambda x: -(x["gap_pp"] or 0))})


# ---------------------------------------------------------------- >20 % rises
@router.get("/market/rise-flags")
@cached
def rise_flags(threshold: float = Query(mk.RISE_FLAG_PCT, ge=5, le=200), region: str = mk.NATIONAL):
    m = _main()
    m._check_region(region)
    return m._clean({"threshold_pct": threshold, "region": region, "source": "SIAT", "frequency": "monthly",
                     "flags": mk.rise_flags(m.panel(), _names(), threshold, region), "disclaimer": DISCLAIMER})


# ---------------------------------------------------------------- marketplaces
@router.get("/marketplaces/offers")
def offers():
    return {"is_demo": True, "note": "Демо-данные: история цен карточек маркетплейсов (до коллектора и расширения браузера).",
            "rules": {"omnibus_gap": "скидка не от минимальной цены за 30 дней",
                      "pre_promo_hike": "цену подняли перед акцией",
                      "inflated_reference": "зачёркнутая цена не применялась 30 дней",
                      "never_charged_90d": "зачёркнутая цена не применялась 90 дней"},
            "offers": _main()._clean(mp.demo_offers()), "disclaimer": DISCLAIMER}


@router.get("/marketplaces/offers/{offer_id}")
def offer(offer_id: str):
    d = mp.offer_detail(offer_id)
    if not d:
        raise HTTPException(404, f"offer not found: {offer_id}")
    return _main()._clean({**d, "disclaimer": DISCLAIMER})


class AdIn(BaseModel):
    text: str
    warning_area_pct: float | None = None  # share of banner area / airtime, if measured


@router.get("/marketplaces/ads")
def ads():
    return {"is_demo": True, "law": "ЗРУ-1187 от 10.11.2026 (ст. 43 Закона «О рекламе»)",
            "min_warning_share_pct": mp.WARNING_MIN_SHARE, "ads": mp.demo_ads(), "disclaimer": DISCLAIMER}


@router.post("/marketplaces/ads/check")
def check_ad(body: AdIn):
    return mp.check_ad(body.text, body.warning_area_pct)
