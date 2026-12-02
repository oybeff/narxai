"""API smoke tests on the real local database (skipped if `python -m backend.app.ingest` was not run)."""
import pytest

from backend.app.core.config import DB_PATH

pytestmark = pytest.mark.skipif(not DB_PATH.exists(), reason="run: python -m backend.app.ingest")


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from backend.app.main import app

    return TestClient(app)


def test_health(client):
    r = client.get("/api/health").json()
    assert r["status"] == "ok" and r["rows_monthly"] > 10000


@pytest.mark.parametrize("url", [
    "/api/products", "/api/regions", "/api/sources", "/api/index", "/api/index/regions",
    "/api/prices?product_id=siat-017", "/api/regions/compare?product_id=siat-017",
    "/api/factors?product_id=siat-017", "/api/factors/info", "/api/anomalies", "/api/promo", "/api/metrics",
])
def test_endpoints_ok(client, url):
    assert client.get(url).status_code == 200


def test_unknown_product_404(client):
    assert client.get("/api/prices?product_id=nope").status_code == 404


def test_anomalies_never_claim_violation(client):
    r = client.get("/api/anomalies").json()
    assert "не является выводом о нарушении" in r["disclaimer"]


def test_promo_detects_demo_fakes(client):
    r = client.get("/api/promo").json()
    verdicts = {(c["store"], c["canonical_id"]): c["verdict"] for c in r["promo_checks"]}
    assert verdicts[("Магазин B", "siat-0036")] == "fake"
    assert verdicts[("Магазин C", "siat-073")] == "ok"


def test_match_endpoint(client):
    r = client.post("/api/match", json={"name": "Kungaboqar yog'i 1 l"}).json()
    assert r["canonical_id"] == "siat-0036"


def test_import_status(client):
    r = client.get("/api/import/status").json()
    assert "interval_hours" in r and isinstance(r["recent_log"], list)
