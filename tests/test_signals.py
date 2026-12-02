"""H1 signal cards + H2 export: id stability (pure) + API tests on the real local database."""
import csv
import io
import time
from html import escape

import pytest

from backend.app.api.signals import DISCLAIMER, REGIONS_UZ, STRINGS, TYPE_LABELS
from backend.app.core.config import DB_PATH
from backend.app.signals_store import signal_id

# ---------------- pure: no database needed


def test_signal_id_is_deterministic():
    a = signal_id("unexplained", "siat-017", "г. Ташкент", "2026-06")
    b = signal_id("unexplained", "siat-017", "г. Ташкент", "2026-06")
    assert a == b and len(a) == 40  # sha1 hex


def test_signal_id_changes_with_any_field():
    base = signal_id("unexplained", "siat-017", "г. Ташкент", "2026-06")
    assert signal_id("price_jump", "siat-017", "г. Ташкент", "2026-06") != base
    assert signal_id("unexplained", "siat-073", "г. Ташкент", "2026-06") != base
    assert signal_id("unexplained", "siat-017", "г. Самарканд", "2026-06") != base
    assert signal_id("unexplained", "siat-017", "г. Ташкент", "2026-07") != base


def test_signal_id_handles_missing_region():
    assert signal_id("promo_check", "siat-0036", None, "2026-06") == \
        signal_id("promo_check", "siat-0036", None, "2026-06")


# ---------------- API: needs the real database (python -m backend.app.ingest)

pytestmark = pytest.mark.skipif(not DB_PATH.exists(), reason="run: python -m backend.app.ingest")


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from backend.app.main import app

    return TestClient(app)


@pytest.fixture(scope="module")
def rebuilt(client):
    r = client.post("/api/signals/rebuild")
    assert r.status_code == 200
    return r.json()


def test_rebuild_ok(rebuilt):
    assert rebuilt["status"] == "ok" and rebuilt["count"] >= 0


def test_list_signals_fast_and_shaped(client, rebuilt):
    t0 = time.perf_counter()
    r = client.get("/api/signals")
    elapsed = time.perf_counter() - t0
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and "не является выводом о нарушении" in body["disclaimer"]
    assert elapsed < 1.0  # generous bound for CI; table read should be well under 100 ms locally
    if body["count"]:
        s = body["signals"][0]
        for k in ("id", "type", "product_id", "region", "period", "severity", "months_flagged", "first_flagged"):
            assert k in s


def test_list_signals_filters_by_type(client, rebuilt):
    r = client.get("/api/signals?type=unexplained,price_jump").json()
    assert all(s["type"] in ("unexplained", "price_jump") for s in r["signals"])


def test_rebuild_is_idempotent_on_ids(client, rebuilt):
    ids_1 = {s["id"] for s in client.get("/api/signals?months=60").json()["signals"]}
    client.post("/api/signals/rebuild")
    ids_2 = {s["id"] for s in client.get("/api/signals?months=60").json()["signals"]}
    assert ids_1 == ids_2 and len(ids_1) > 0


def test_anomalies_empty_region_no_500(client):
    """H4: region_outlier is only computed for the national region, so a region-scoped request
    for it is structurally empty — must stay a 200 with count 0, never a 500."""
    r = client.get("/api/anomalies?region=Самаркандская область&months=1&types=regional_outlier")
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 0 and body["signals"] == []


def test_get_signal_detail_or_404(client, rebuilt):
    assert client.get("/api/signals/does-not-exist").status_code == 404
    signals = client.get("/api/signals?months=60").json()["signals"]
    if not signals:
        pytest.skip("no signals detected on this snapshot of the data")
    sid = signals[0]["id"]
    r = client.get(f"/api/signals/{sid}")
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == sid
    assert "price_history" in body and "factor_decomposition" in body
    assert "не является выводом о нарушении" in body["disclaimer"]


def _first(client, type_: str) -> dict | None:
    s = client.get(f"/api/signals?months=60&type={type_}").json()["signals"]
    return s[0] if s else None


def test_export_html_is_a_printable_card(client, rebuilt):
    """H2: self-contained page with evidence, source, unit, explanation and the disclaimer."""
    s = _first(client, "unexplained,price_jump,regional_outlier")
    if s is None:
        pytest.skip("no monthly signals on this snapshot")
    r = client.get(f"/api/signals/{s['id']}/export?format=html")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    html = r.text
    assert html.startswith("<!DOCTYPE html>") and "</html>" in html
    assert "не является выводом о нарушении" in html
    assert s["name"] in html and "SIAT" in html          # товар и источник
    assert "История цены" in html and "сум" in html      # история и валюта с единицей
    assert s["type"] not in html                          # тип по-русски, не техническим именем
    assert TYPE_LABELS[s["type"]] in html


def test_export_csv_opens_in_excel(client, rebuilt):
    s = _first(client, "unexplained,price_jump,regional_outlier")
    if s is None:
        pytest.skip("no monthly signals on this snapshot")
    r = client.get(f"/api/signals/{s['id']}/export?format=csv")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert r.content.startswith(b"\xef\xbb\xbf")  # UTF-8 BOM, else Excel mangles Cyrillic
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    flat = {r[0]: r[1] for r in rows if len(r) > 1}
    assert flat["id"] == s["id"] and flat["тип сигнала"] == TYPE_LABELS[s["type"]]
    assert flat["disclaimer"] == DISCLAIMER


def test_export_card_in_uzbek(client, rebuilt):
    """?lang=uz: everything the card writes itself is Uzbek — headings, labels, units, region,
    disclaimer. Same switch as the dashboard."""
    s = _first(client, "unexplained,price_jump,regional_outlier")
    if s is None:
        pytest.skip("no monthly signals on this snapshot")
    html = client.get(f"/api/signals/{s['id']}/export?format=html&lang=uz").text
    esc = escape  # the card escapes its text, so o' becomes o&#x27;
    assert '<html lang="uz"' in html
    assert "Signal kartasi" in html and "Dalillar" in html and "Narx tarixi" in html
    assert "Oddiy tilda tushuntirish" in html
    assert esc(STRINGS["uz"]["disclaimer"]) in html
    assert esc(STRINGS["uz"]["types"][s["type"]]) in html
    assert esc("so'm") in html and "сум/" not in html
    if s["region"] in REGIONS_UZ:
        assert esc(REGIONS_UZ[s["region"]]) in html

    card = client.get(f"/api/signals/{s['id']}?lang=uz").json()
    assert card["lang"] == "uz" and card["type_label"] == STRINGS["uz"]["types"][s["type"]]
    assert card["disclaimer"] == STRINGS["uz"]["disclaimer"]


def test_export_defaults_to_russian_and_rejects_other_langs(client, rebuilt):
    s = _first(client, "unexplained,price_jump,regional_outlier")
    if s is None:
        pytest.skip("no monthly signals on this snapshot")
    html = client.get(f"/api/signals/{s['id']}/export?format=html").text
    assert '<html lang="ru"' in html and "Карточка сигнала" in html
    assert client.get(f"/api/signals/{s['id']}/export?format=html&lang=en").status_code == 422
    assert client.get(f"/api/signals/{s['id']}?lang=en").status_code == 422


def test_store_export_never_mixes_daily_with_monthly(client, rebuilt):
    """ТЗ: daily store prices and the monthly SIAT series are different frequencies and must not
    stand in one card; synthetic data must be labelled in Russian."""
    s = _first(client, "promo_check,store_spike")
    if s is None:
        pytest.skip("no store signals on this snapshot")
    card = client.get(f"/api/signals/{s['id']}").json()
    assert card["price_history"] == [] and card["factor_decomposition"] is None
    assert card["history_region"] is None and card["frequency_note"]

    html = client.get(f"/api/signals/{s['id']}/export?format=html").text
    assert "СИНТЕТИЧЕСКИЕ ДАННЫЕ" in html
    assert "Разложение по факторам" not in html
    assert "месячные" not in html.split("<h2>История цены</h2>")[0]
    assert "Ряды разной частоты" in html
    assert "СИНТЕТИЧЕСКИЕ ДАННЫЕ" in client.get(f"/api/signals/{s['id']}/export?format=csv").content.decode("utf-8-sig")


def test_anomaly_cards_carry_export_id():
    """Cards on the Signals page get the same id as /api/signals, so export links work."""
    from fastapi.testclient import TestClient

    from backend.app.main import app
    from backend.app.signals_store import signal_id

    c = TestClient(app)
    s = c.get("/api/anomalies").json()["signals"][0]
    assert s["id"] == signal_id(s["type"], s["product_id"], s.get("region"), s["period"])
    assert c.get(f"/api/signals/{s['id']}").status_code == 200


def test_threshold_sweep_counts_fall_as_z_rises():
    """H5: a higher threshold can only keep or drop signals, never add them — the table
    Жавохир picks the threshold from has to be monotone to be readable."""
    from backend.app.core import db
    from ml.threshold_sweep import THRESHOLDS, TYPES, sweep

    with db.session() as con:
        res = sweep(con, months=12)
    for scope, rows in res["scopes"].items():
        assert list(rows) == [f"{z:.1f}" for z in THRESHOLDS], scope
        for t in TYPES + ["total"]:
            counts = [rows[f"{z:.1f}"][t] for z in THRESHOLDS]
            assert counts == sorted(counts, reverse=True), (scope, t, counts)
