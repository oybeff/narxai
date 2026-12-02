"""Inspector dashboard API over the committed analytic tables."""
from fastapi.testclient import TestClient

from backend.app.main import app

client = TestClient(app)


def test_overview_band_is_ordered_and_names_regions():
    meta = client.get("/api/priceguard/meta").json()
    pid = meta["products"][0]["canonical_product_id"]
    d = client.get(f"/api/priceguard/overview?product_id={pid}").json()
    assert d["index"] and d["map"]
    for row in d["band"]:
        assert row["min"] <= row["median"] <= row["max"]
        assert row["min_region"] and row["max_region"]


def test_queue_is_ranked_and_has_one_row_per_series():
    d = client.get("/api/priceguard/queue?threshold=60&limit=100").json()
    scores = [r["risk_score"] for r in d["rows"]]
    assert scores == sorted(scores, reverse=True)
    assert all(s >= 40 for s in scores)
    keys = [(r["region"], r["canonical_product_id"]) for r in d["rows"]]
    assert len(keys) == len(set(keys))


def test_synthetic_results_are_always_flagged_demo():
    d = client.get("/api/priceguard/demo").json()
    assert d["is_demo"] is True
    assert all(r["merchant_id"].startswith("DEMO-") for r in d["rows"])
    assert all(m["is_demo"] == 1 for m in d["metrics"])


def test_unknown_product_is_404():
    assert client.get("/api/priceguard/overview?product_id=nope").status_code == 404
