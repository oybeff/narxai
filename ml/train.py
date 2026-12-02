"""Train + backtest forecast models, write forecasts to SQLite and metrics to data/processed.

Run:  python -m ml.train            (full: ~2-5 min on CPU)
      python -m ml.train --fast     (fewer iterations, for dev)
"""
from __future__ import annotations

import argparse
import json
import time

import pandas as pd

from backend.app.core import db
from backend.app.core.config import PROCESSED_DIR
from ml import factors as fx
from ml import forecast as fc
from ml.series import factors, monthly_panel, weekly_panel, wide

SCHEMA = """
CREATE TABLE IF NOT EXISTS forecasts (
  product_id TEXT, region TEXT, period TEXT, horizon INTEGER, kind TEXT, scenario TEXT, method TEXT,
  p50 REAL, p10 REAL, p90 REAL, PRIMARY KEY (product_id, region, period, scenario)
);
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", action="store_true")
    a = ap.parse_args()
    iters = 150 if a.fast else 400
    t0 = time.time()
    with db.session() as con:
        panel = monthly_panel(con)
        fac = factors(con)
        weekly = weekly_panel(con)
    T = panel["period"].max()
    print(f"panel rows={len(panel)} last={T:%Y-%m}")

    X = fc.make_features(panel, fac, weekly)
    origins = [T - pd.DateOffset(months=k) for k in (15, 12, 9, 6, 3, 1)]
    metrics, errors = fc.backtest(X, origins, iters)
    for h, m in metrics.items():
        print(f"h={h:>2}  naive WAPE={m['naive']['WAPE']:.4f}  snaive={m['snaive_drift']['WAPE']:.4f}  "
              f"catboost={m['catboost']['WAPE']:.4f}  -> {m['best']}")

    model_fc = fc.forecast_all(X, metrics, errors, iters)

    # elasticities from the factor model (latest refit) for scenarios
    el = {}
    for reg, g in panel.groupby("region"):
        for pid, fr in fx.fit_region(wide(g), fac).items():
            c = fr.coefs[max(fr.coefs)]
            el[(reg, pid)] = {"usd": float(c["usd0"] + c["usd1"]), "market": float(c["market"])}
    sc = fc.scenarios(model_fc, panel, el, until_months=36)
    allfc = pd.concat([model_fc, sc], ignore_index=True)

    with db.session() as con:
        con.executescript(SCHEMA)
        con.execute("DELETE FROM forecasts")
        allfc.to_sql("forecasts", con, if_exists="append", index=False)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    out = {"trained_at": pd.Timestamp.now().isoformat(), "last_observation": T.strftime("%Y-%m"),
           "iterations": iters, "weekly_horizons": sorted(fc.WEEKLY_HORIZONS), "horizons": {str(k): v for k, v in metrics.items()},
           "note": "WAPE on price level, rolling-origin backtest, all products x regions; "
                   "train rows only with target date <= origin (no leakage)."}
    (PROCESSED_DIR / "forecast_metrics.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"forecasts={len(allfc)} (model {len(model_fc)}, scenario {len(sc)})  {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
