"""H4 edge cases: short series never get a model forecast, and --offline survives no network."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from ml import forecast as fc


def _panel(months: dict[tuple[str, str], int]) -> pd.DataFrame:
    rows = []
    for (pid, reg), n in months.items():
        idx = pd.date_range("2024-01-01", periods=n, freq="MS")
        for i, t in enumerate(idx):
            rows.append({"product_id": pid, "region": reg, "period": t, "price": 1000.0 * (1.01 ** i)})
    return pd.DataFrame(rows)


def _fac(n: int = 200) -> pd.DataFrame:
    """Same columns as ml.series.factors: usd_dlog and cpi_mom (% to previous month, 100 = flat)."""
    idx = pd.date_range("2018-01-01", periods=n, freq="MS")
    return pd.DataFrame({"usd_dlog": 0.001, "cpi_mom": 100.4}, index=idx)


def test_short_series_produces_no_forecast_row():
    """< MIN_HISTORY (24) months -> no row in forecast_all -> GET /api/forecast reports
    status=unavailable instead of a prediction built on too little history."""
    panel = _panel({("short", "r"): 10, ("long", "r"): 30})
    X = fc.make_features(panel, _fac())
    metrics = {h: {"best": "naive"} for h in fc.HORIZONS}
    errors = {h: {"naive": np.array([0.01, -0.01, 0.02, -0.02])} for h in fc.HORIZONS}
    out = fc.forecast_all(X, metrics, errors)
    assert "short" not in set(out["product_id"])
    assert "long" in set(out["product_id"])
    assert len(out[out["product_id"] == "long"]) == 12  # horizons 1..12


def test_exactly_min_history_is_included():
    panel = _panel({("edge", "r"): fc.MIN_HISTORY})
    X = fc.make_features(panel, _fac())
    metrics = {h: {"best": "naive"} for h in fc.HORIZONS}
    errors = {h: {"naive": np.array([0.01, -0.01])} for h in fc.HORIZONS}
    out = fc.forecast_all(X, metrics, errors)
    assert "edge" in set(out["product_id"])


# ---------------- ingest --offline: no network, reads cached data/raw


def test_siat_offline_fallback_reads_cached_raw(tmp_path, monkeypatch):
    from backend.app.collectors import siat

    raw_dir = tmp_path
    cache = raw_dir / "siat_1327.json"
    cache.write_text(json.dumps([{"metadata": [], "data": [{"Code": "1", "Klassifikator_ru": "Тест",
                                                            "2024-M01": "1000"}]}]), encoding="utf-8")

    def _no_network(*a, **k):
        raise RuntimeError("no network in test")

    monkeypatch.setattr(siat.httpx, "get", _no_network)
    monkeypatch.setattr(siat.time, "sleep", lambda *_: None)  # skip the real retry backoff

    ds = siat.fetch_dataset(1327, raw_dir)
    assert ds["data"][0]["Klassifikator_ru"] == "Тест"


def test_siat_offline_raises_clearly_without_cache(tmp_path, monkeypatch):
    from backend.app.collectors import siat

    monkeypatch.setattr(siat.httpx, "get", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no network")))
    monkeypatch.setattr(siat.time, "sleep", lambda *_: None)

    with pytest.raises(RuntimeError, match="unavailable"):
        siat.fetch_dataset(9999, tmp_path)
