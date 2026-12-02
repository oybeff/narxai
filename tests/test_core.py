"""Unit tests that need no database (pure functions on small synthetic inputs)."""
import numpy as np
import pandas as pd
import pytest

from ml import factors as fx
from ml import matching, promo
from ml.index import basket_index


# ---------------- index
def test_laspeyres_index_and_coverage():
    idx = pd.date_range("2024-01-01", periods=3, freq="MS")
    w = pd.DataFrame({"a": [100, 110, 120], "b": [50, 50, np.nan]}, index=idx)
    out = basket_index(w, {"a": 1.0, "b": 2.0})
    assert out["index"].tolist()[0] == 100.0
    # t1: (110 + 100) / (100 + 100) = 105
    assert out["index"].tolist()[1] == 105.0
    # t2: b missing -> computed on observed subset, coverage = 100/200
    assert out["coverage"].tolist()[2] == 0.5
    assert out.attrs["base_period"] == "2024-01"


# ---------------- matching
CANON = matching.build_canon([
    {"canonical_id": "oil", "name_ru": "Масло подсолнечное (1 литр)", "name_uz": "Kungaboqar yog'i (1 litr)", "unit": "l"},
    {"canonical_id": "butter", "name_ru": "Масло сливочное", "name_uz": "Sariyog'", "unit": "kg"},
    {"canonical_id": "flour_hi", "name_ru": "Мука пшеничная высшего сорта", "name_uz": "Oliy navli bug'doy uni", "unit": "kg"},
    {"canonical_id": "flour_1", "name_ru": "Мука пшеничная первого сорта", "name_uz": "1-navli bug'doy uni", "unit": "kg"},
])


@pytest.mark.parametrize("raw,expected", [
    ("Kungaboqar yog'i 1 l", "oil"),
    ("МАСЛО ПОДСОЛН. 1 Л", "oil"),
    ("Мука в/с 1 кг", "flour_hi"),
    ("Мука первого сорта 2 кг", "flour_1"),
])
def test_match_positive(raw, expected):
    r = matching.match(raw, CANON)
    assert r.status == "match" and r.canonical_id == expected, r


def test_unit_guard_blocks_incompatible():
    r = matching.match("Масло подсолнечное 1 кг", CANON)  # oil is sold by litre
    assert r.status == "none" and "unit" in r.reason


def test_grade_guard_blocks_incompatible():
    r = matching.match("Мука высшего сорта 1 л", CANON)
    assert r.status == "none"


def test_extract_unit():
    assert matching.extract_unit("Сахар 900 г") == ("mass", 900.0)
    assert matching.extract_unit("Tuxum 10 dona") == ("count", 10.0)
    assert matching.extract_unit("Яйца десяток") == ("count", 10.0)


# ---------------- promo
def _daily(regular, promo_days=None, promo_price=None, crossed=None):
    days = pd.date_range("2026-01-01", periods=len(regular), freq="D")
    rows = []
    for i, d in enumerate(days):
        is_p = promo_days and i in promo_days
        rows.append({"observed_at": d.date().isoformat(),
                     "price_uzs": promo_price if is_p else regular[i],
                     "regular_price_uzs": crossed if is_p else None,
                     "price_type": "sku_promo" if is_p else "sku_regular"})
    return pd.DataFrame(rows)


def test_honest_promo_is_ok():
    reg = [10000] * 120
    df = _daily(reg, promo_days=set(range(100, 110)), promo_price=8500, crossed=10000)
    (c,) = promo.analyze_promos(df)
    assert c["verdict"] == "ok" and c["real_discount_30_pct"] == 15.0


def test_prehike_promo_is_fake():
    reg = [10000] * 60 + [13000] * 60   # +30% hike on day 60
    df = _daily(reg, promo_days=set(range(100, 110)), promo_price=10400, crossed=13000)
    (c,) = promo.analyze_promos(df)
    assert c["verdict"] == "fake" and "pre_promo_hike" in c["rules"]


def test_inflated_reference_is_fake():
    reg = [10000] * 120
    df = _daily(reg, promo_days=set(range(100, 110)), promo_price=9800, crossed=14000)
    (c,) = promo.analyze_promos(df)
    assert c["verdict"] == "fake" and "inflated_reference" in c["rules"]


# ---------------- factors: no future leakage
def test_factor_model_is_out_of_sample():
    rng = np.random.default_rng(0)
    idx = pd.date_range("2016-01-01", periods=96, freq="MS")
    d = pd.DataFrame({"r": rng.normal(0.01, 0.02, 96), "usd0": rng.normal(0, 0.01, 96),
                      "usd1": rng.normal(0, 0.01, 96), "market": rng.normal(0.01, 0.01, 96),
                      "season": np.zeros(96)}, index=idx)
    fr = fx.fit_series(d)
    # every scored year uses a model trained only on earlier years
    for y, c in fr.coefs.items():
        assert c["n_train"] == int((d.index.year < y).sum())
    # a huge shock in the last month must be flagged and must not change that year's coefficients
    d2 = d.copy()
    d2.iloc[-1, 0] = 0.5
    fr2 = fx.fit_series(d2)
    assert fr2.coefs[2023]["trend"] == pytest.approx(fr.coefs[2023]["trend"])
    assert fr2.frame["z"].iloc[-1] > 10


# ---------------- LLM answer guard
from ml.explain import validate  # noqa: E402

FACTS = {"claimed_discount_pct": 20.0, "real_discount_30_pct": -2.7, "promo_price": 27330, "promo_start": "2026-11-12"}


def test_validate_accepts_numbers_from_facts():
    t = "Заявлена скидка 20%, но от минимальной цены за 30 дней реальная скидка −2,7%. Цена по акции 27 330 сум с 12.11.2026."
    assert validate(t, FACTS) == []


def test_validate_rejects_invented_numbers_currency_and_legal_claims():
    assert any("числа" in i for i in validate("Реальная скидка 15,5%, что заметно меньше заявленной скидки в акции магазина.", FACTS))
    assert any("валюта" in i for i in validate("Цена по акции 27 330 рублей, это заметно выше обычной цены в магазине.", FACTS))
    assert any("наруш" in i for i in validate("Магазин нарушил закон о рекламе, заявив скидку 20% при реальной −2,7%.", FACTS))
    assert validate("Это не является нарушением само по себе, но скидка 20% при реальной −2,7% требует проверки.", FACTS) == []


def test_validator_accepts_share_as_percent_and_rounding():
    from ml.explain import validate
    facts = {"explained_share": 0.961, "contributions": [{"pp": 23.81}], "total_change_pct": 6.19}
    text = "Факторы объясняют 96,1% движения цены. Необъяснённая часть около 24 п.п., общий рост 6.19% за год."
    assert validate(text, facts) == []
    assert validate(text.replace("24 п.п.", "38 п.п."), facts)  # invented number is still caught


def test_validator_reads_thousands_with_any_space():
    from ml.explain import validate
    facts = {"min_30d_price": 14130.0, "price": 28850.0, "change_pct": 34.7}
    for sp in (" ", " ", " "):
        text = f"Минимальная цена за 30 дней 14{sp}130 сум, сейчас 28{sp}850 сум: рост на 34.7% требует проверки."
        assert validate(text, facts) == [], sp
