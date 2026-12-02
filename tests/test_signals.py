"""H1 signal cards: id stability (pure) + API smoke tests on the real local database."""
import time

import pytest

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
