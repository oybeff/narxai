import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from ml import market as mk
from ml import marketplace as mp

client = TestClient(app)


def test_contributions_add_up_to_index_change():
    idx = pd.date_range("2025-01-01", periods=3, freq="MS")
    w = pd.DataFrame({"a": [100, 110, 121], "b": [50, 50, 45], "c": [10, np.nan, 12]}, index=idx)
    basket = {"a": 1.0, "b": 2.0, "c": 3.0}
    total, items = mk.contributions(w, basket, idx[1])
    assert total == pytest.approx(5.0, abs=1e-3)  # (110+100)/(100+100) - 1; c is missing -> excluded
    assert sum(i["contribution_pp"] for i in items) == pytest.approx(total, abs=1e-2)
    assert {i["product_id"] for i in items} == {"a", "b"}


def test_market_state_quadrants():
    assert mk.market_state(15, -10)["state"] == "supply_shock"
    assert mk.market_state(15, 10)["state"] == "demand_growth"
    assert mk.market_state(-15, 10)["state"] == "oversupply"
    assert mk.market_state(-15, -10)["state"] == "demand_drop"
    assert mk.market_state(1, 1)["state"] == "stable"
    assert mk.market_state(10, 0.5)["state"] == "price_only"


def test_supply_uses_full_years_only_and_never_mixes_frequencies():
    prod = pd.DataFrame({"dataset": 1, "product_id": "x", "label": "X", "region": mk.NATIONAL,
                         "year": [2024, 2025], "value": [100.0, 90.0], "unit": "тыс. т"})
    months = pd.date_range("2024-01-01", "2025-06-01", freq="MS")  # 2025 is incomplete
    panel = pd.DataFrame({"product_id": "x", "region": mk.NATIONAL, "period": months, "price": 10.0})
    out = mk.supply_demand(prod, panel, "x")
    y25 = out["years"][-1]
    assert y25["price_avg"] is None and "state" not in y25  # no annual price from 6 months


def test_regional_corridor_min_max_regions():
    t = pd.Timestamp("2026-01-01")
    panel = pd.DataFrame({"product_id": "x", "period": t, "region": [mk.NATIONAL, "A", "B", "C"],
                          "price": [10.0, 8.0, 12.0, 9.0]})
    s = mk.regional_corridor(panel, "x")["series"][0]
    assert (s["min"], s["min_region"], s["max"], s["max_region"], s["avg"]) == (8.0, "A", 12.0, "B", 10.0)


def test_mentor_example_always_400k_shown_as_minus_60_is_fake():
    o = next(x for x in mp.DEMO_OFFERS if x[0] == "mp-01")
    r = mp.analyze_offer(o, mp.demo_offer_history(o))
    assert r["verdict"] == "fake"
    assert {"inflated_reference", "never_charged_90d"} <= set(r["rules"])
    assert r["claimed_discount_pct"] == pytest.approx(60, abs=1) and r["real_discount_30_pct"] <= 1


def test_honest_offer_passes():
    o = next(x for x in mp.DEMO_OFFERS if x[0] == "mp-02")
    assert mp.analyze_offer(o, mp.demo_offer_history(o))["verdict"] == "ok"


def test_credit_ad_rules():
    assert mp.check_ad("Скидки 50% на всё")["verdict"] == "not_applicable"
    assert mp.check_ad("Рассрочка на 12 месяцев, платёж от 299 000 сум")["verdict"] == "violation_risk"
    full = ("Кредит 10 000 000 сум. Переплата 2 400 000 сум, полная стоимость 12 400 000 сум. "
            "Невыполнение обязательств по кредиту может привести к негативным финансовым последствиям.")
    assert mp.check_ad(full)["verdict"] == "ok"
    uz = "Nasiya 6 oy. Majburiyatlarni bajarmaslik salbiy moliyaviy oqibatlarga olib kelishi mumkin."
    r = mp.check_ad(uz)
    assert r["verdict"] == "incomplete" and any(f["rule"] == "cost_disclosure" and not f["ok"] for f in r["findings"])
    assert mp.check_ad(full, warning_area_pct=4)["verdict"] == "incomplete"  # banner area below 10 %


@pytest.mark.parametrize("url", [
    "/api/market/corridor?product_id=siat-069",
    "/api/market/supply?product_id=siat-069",
    "/api/market/supply/overview",
    "/api/market/inflation",
    "/api/market/inflation/product?product_id=siat-017",
    "/api/market/world?product_id=siat-0004",
    "/api/market/world/overview",
    "/api/market/neighbours?product_id=siat-017",
    "/api/market/neighbours/overview",
    "/api/market/rise-flags",
    "/api/marketplaces/offers",
    "/api/marketplaces/offers/mp-01",
    "/api/marketplaces/ads",
])
def test_market_endpoints(url):
    assert client.get(url).status_code == 200


def test_unknown_product_404():
    assert client.get("/api/market/supply?product_id=nope").status_code == 404


def test_regional_supply_reconciles_and_flags():
    import pandas as pd
    from ml import market as mk
    regs = ["A", "B", "C", "D", "г. Ташкент"]
    out = [500, 300, 150, 50, 0]
    prod = pd.DataFrame({"product_id": "x", "label": "X (производство)", "unit": "тыс. т", "year": 2025,
                         "region": regs + [mk.NATIONAL], "value": out + [sum(out)]})
    per = pd.date_range("2025-01-01", periods=12, freq="MS")
    price = {"A": 100, "B": 100, "C": 100, "D": 120, "г. Ташкент": 130, mk.NATIONAL: 100}
    panel = pd.DataFrame([{"product_id": "x", "region": r, "period": t, "price": v} for r, v in price.items() for t in per])
    d = mk.regional_supply(prod, panel, "x")
    assert d["reconciliation_gap_pct"] == 0 and d["top"] == "A"
    flags = {r["region"]: r["flag"] for r in d["regions"]}
    assert flags["D"] == "deficit_high_price" and flags["г. Ташкент"] == "city" and flags["A"] is None


def test_store_snapshot_unit_prices_and_flag():
    import pandas as pd
    from ml import store_check as sc
    assert sc.unit_price(23990, 1000, "l") == 23990
    assert sc.unit_price(18890, 2000, "kg") == 9445
    assert sc.unit_price(49800, 30, "pcs") == 16600  # SIAT eggs are per 10
    assert sc.unit_price(23490, None, None) == 23490  # loose goods: per kg
    st = pd.DataFrame([{"canonical_id": "oil", "price_uzs": 23990, "regular_price_uzs": 29990, "pack_qty": 1000,
                        "unit": "l", "price_type": "sku_promo", "match_status": "match"}])
    out = sc.compare(st, {"oil": (24080.0, "2026-10")}, {})
    assert out[0]["flag"] == "discount_to_market_level" and out[0]["old_ratio_to_market"] == 1.25


def test_store_snapshot_endpoint():
    from fastapi.testclient import TestClient
    from backend.app.main import app
    r = TestClient(app).get("/api/stores/snapshot")
    assert r.status_code == 200
