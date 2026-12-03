"""The animated maps end on exactly what the static maps show today."""
from fastapi.testclient import TestClient

from backend.app.main import app

client = TestClient(app)


def test_index_frames_end_on_the_static_map():
    frames = client.get("/api/maps/index").json()
    static = {r["region"]: r["change_pct"] for r in client.get("/api/index/regions").json()}
    assert frames["frames"] == sorted(frames["frames"])
    for r in frames["regions"]:
        assert len(r["values"]) == len(frames["frames"])
        if r["region"] in static:
            assert r["values"][-1] == static[r["region"]]


def test_risk_frames_end_on_the_latest_four_weeks():
    frames = client.get("/api/maps/risk").json()
    product = client.get("/api/priceguard/meta").json()["products"][0]["canonical_product_id"]
    latest = {p["region"]: p["risk_score"] for p in
              client.get("/api/priceguard/overview", params={"product_id": product}).json()["map"]}
    assert frames["frames"] == sorted(frames["frames"])
    for r in frames["regions"]:
        if r["region"] in latest:
            assert r["values"][-1] == latest[r["region"]]
