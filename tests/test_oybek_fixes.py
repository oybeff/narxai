"""Javokhir's four requests: live basket, NarxStat weekly, index docstring, anomaly + matching defects."""
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from backend.app.collectors import narxstat
from backend.app.core import db
from backend.app.ingest import canonical_products
from backend.app.main import app
from ml import anomalies as an
from ml import index, matching
from ml import weekly as wk

client = TestClient(app)


# ---------------------------------------------------------------- 1. basket via API
def test_basket_falls_back_to_builtin_copy(monkeypatch):
    narxstat._cache.clear()
    monkeypatch.setattr(narxstat, "fetch_basket", lambda timeout=8.0: (_ for _ in ()).throw(OSError("down")))
    b, meta = narxstat.current_basket()
    assert b == index.DEFAULT_BASKET and meta["live"] is False
    narxstat._cache.clear()


def test_basket_mapping_is_one_to_one_and_excludes_gapped_items():
    assert len(set(narxstat.PRODUCT_MAP.values())) == len(narxstat.PRODUCT_MAP)
    assert set(index.DEFAULT_BASKET) == set(narxstat.PRODUCT_MAP.values()) - narxstat.EXCLUDED_FROM_INDEX - {"siat-065"}


def test_index_reports_basket_source():
    r = client.get("/api/index").json()
    assert "basket_source" in r and r["basket_source"]["n_items"] >= 20


# ---------------------------------------------------------------- 2. weekly NarxStat
def test_weekly_rows_contract_and_no_imputation():
    d = {"allDates": ["2026-01-07", "2026-01-14", "2026-01-21"],
         "products": [{"productId": 170, "productName": "Kartoshka", "unit": "kg"}],
         "weeklyHistory": {"170": {"1726": [0, 5000, 0, 5200]}}, "nationalHistory": {"170": [1, 4810, 0]}}
    rows = narxstat.rows_from_dataset(d)
    assert len(rows) == 3  # zeros = not observed, never filled; series[0] is the date offset
    nat = [r for r in rows if r["region"] == narxstat.NATIONAL]
    assert [(r["observed_at"], r["price_uzs"]) for r in nat] == [("2026-01-14", 4810.0)]
    assert {r["frequency"] for r in rows} == {"weekly"} and {r["source_id"] for r in rows} == {"narxstat"}
    assert {r["region"] for r in rows} == {"г. Ташкент", narxstat.NATIONAL}
    assert {r["canonical_id"] for r in rows} == {"siat-069"}


def test_weekly_jump_needs_a_real_move_and_reports_scope():
    t = pd.date_range("2022-01-05", periods=200, freq="7D")
    rng = np.random.default_rng(1)
    rows = []
    for reg in ["A", "B", "C", "D"]:
        p = 1000 * np.exp(np.cumsum(rng.normal(0, 0.005, len(t))))
        if reg == "A":
            p[-1] = p[-2] * 1.25  # one region jumps, the others do not
        rows += [{"product_id": "x", "region": reg, "observed_at": d.date().isoformat(), "price": v} for d, v in zip(t, p)]
    s = wk.weekly_jumps(pd.DataFrame(rows), {}, 3.5, 2)
    assert len(s) == 1 and s[0]["region"] == "A" and s[0]["scope"] == "local"


@pytest.mark.parametrize("url", ["/api/basket", "/api/weekly/latest", "/api/weekly/prices?product_id=siat-069",
                                 "/api/weekly/anomalies?weeks=2"])
def test_weekly_endpoints(url):
    assert client.get(url).status_code == 200


# ---------------------------------------------------------------- 3. docstring
def test_index_docstring_names_the_lowe_index():
    assert index.__doc__.startswith("Fixed-basket price index (Lowe)")


# ---------------------------------------------------------------- 4a. anomalies (J4)
def test_frozen_price_is_not_a_jump():
    idx = pd.date_range("2020-01-01", periods=48, freq="MS")
    season = np.tile([0, 0.02, 0.04, 0.1, 0.12, 0.10, 0.08, 0.04, 0.0, -0.02, -0.05, 0.0], 4)
    p = 4000 * np.exp(season)
    p[-18:] = 5000.0  # frozen at 5 000 for 18 months while the season "expects" a move
    out = an.price_jumps(pd.DataFrame({"bread": p}, index=idx), 3.5, idx[-12])
    assert out == []


def test_spike_and_correction_is_one_episode():
    idx = pd.date_range("2020-01-01", periods=40, freq="MS")
    p = np.full(40, 3000.0) * np.exp(np.random.default_rng(3).normal(0, 0.01, 40))
    p[-2] = p[-3] * 1.7   # June spike
    p[-1] = p[-3] * 0.7   # July: back and a bit below
    out = an.price_jumps(pd.DataFrame({"pumpkin": p}, index=idx), 3.5, idx[-2])
    july = [s for s in out if s["period"] == idx[-1].strftime("%Y-%m")]
    assert july and july[0]["peak_period"] == idx[-2].strftime("%Y-%m")


# ---------------------------------------------------------------- 4b. matching (J1)
@pytest.fixture(scope="module")
def canon():
    with db.session() as con:
        return matching.build_canon(canonical_products(con))


@pytest.mark.parametrize("raw", ["Кокосовое молоко ALPRO с рисом 0,9% 1л", "КОНФЕТЫ ПТИЧЬЕ МОЛОКО ШОКОЛАД ВЕС",
                                 "Чипсы карт. Lay's Сметана и Лук 70г", "Печенье сахарное 300г"])
def test_modifier_makes_a_different_product(raw, canon):
    assert matching.match(raw, canon).status != "match"


def test_flour_is_not_wheat(canon):
    r = matching.match("Bugʻdoy uni oliy navli Arzon, 2kg", canon)
    assert r.canonical_id != "siat-0004"


def test_milk_in_grams_and_uzbek_eggs(canon):
    assert matching.match("Молоко KALLEH 3% 1000гр", canon).canonical_id == "siat-027"
    assert matching.match("Tovuq tuxumi 365 kun 10 dona", canon).canonical_id == "siat-034"
    assert matching.match("Молоко 1 кг", canon).status != "match"  # no fat % -> could be powder -> review


def test_sugar_is_not_blocked_by_juice_marker(canon):
    assert matching.match("Сахар песок 1кг", canon).canonical_id == "siat-073"
