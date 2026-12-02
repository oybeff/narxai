"""Does NarxStat weekly data improve the monthly forecast? Same rolling backtest, with and without
the weekly features (ml.forecast.WEEKLY_COLS) -> data/processed/weekly_forecast_compare.json.

Run: python -m ml.eval_weekly [--fast]
"""
from __future__ import annotations

import argparse
import json
import time

import pandas as pd

from backend.app.core import db
from backend.app.core.config import PROCESSED_DIR
from ml import forecast as fc
from ml.series import factors, monthly_panel, weekly_panel


def main(fast: bool = False) -> dict:
    iters = 150 if fast else 400
    with db.session() as con:
        panel, fac, wk = monthly_panel(con), factors(con), weekly_panel(con)
    T = panel["period"].max()
    origins = [T - pd.DateOffset(months=k) for k in (15, 12, 9, 6, 3, 1)]
    X = fc.make_features(panel, fac, wk)
    has_wk = X["wk_ret_4w"].notna()
    out = {"iterations": iters, "origins": [o.strftime("%Y-%m") for o in origins],
           "weekly_rows": int(len(wk)), "feature_rows_with_weekly": int(has_wk.sum()), "runs": {}}
    for label, use in (("without_weekly", False), ("with_weekly", True)):
        fc.WEEKLY_HORIZONS = set(fc.HORIZONS) if use else set()
        t0 = time.time()
        m, _ = fc.backtest(X, origins, iters)
        out["runs"][label] = {str(h): {"catboost_WAPE": v["catboost"]["WAPE"], "naive_WAPE": v["naive"]["WAPE"],
                                       "best": v["best"], "n": v["catboost"]["n"]} for h, v in m.items()}
        print(label, {h: v["catboost"]["WAPE"] for h, v in m.items()}, f"{time.time() - t0:.0f}s")
    # the same comparison only on series that HAVE weekly data (30 of 41 products)
    Xw = X[X.groupby(["product_id", "region"])["wk_ret_4w"].transform(lambda s: s.notna().any())]
    for label, use in (("without_weekly_covered", False), ("with_weekly_covered", True)):
        fc.WEEKLY_HORIZONS = set(fc.HORIZONS) if use else set()
        m, _ = fc.backtest(Xw, origins, iters)
        out["runs"][label] = {str(h): {"catboost_WAPE": v["catboost"]["WAPE"], "naive_WAPE": v["naive"]["WAPE"],
                                       "best": v["best"], "n": v["catboost"]["n"]} for h, v in m.items()}
        print(label, {h: v["catboost"]["WAPE"] for h, v in m.items()})
    fc.WEEKLY_HORIZONS = {1, 12}
    out["note"] = ("Weekly features use only weeks dated inside month t for an origin at month t (no look-ahead). "
                   "WAPE on price level, rolling origins, train rows with target date <= origin.")
    (PROCESSED_DIR / "weekly_forecast_compare.json").write_text(json.dumps(out, ensure_ascii=False, indent=2),
                                                                encoding="utf-8")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", action="store_true")
    main(ap.parse_args().fast)
