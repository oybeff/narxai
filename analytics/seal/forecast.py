"""Weekly price forecast that is written down BEFORE the new NarxStat weeks are known.

    python analytics/seal/forecast.py                    # back-test, then write the forecast and its hash
    python analytics/seal/forecast.py --verify FILE      # compare with a newer NarxStat snapshot (compact JSON)

Back-test: fit on targets before 2025, intervals calibrated on 2025, everything reported on 2026.
The sealed file is never overwritten.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "analytics" / "eda")]
import eda  # noqa: E402

OUT = Path(__file__).resolve().parent / "output"
DW = ROOT / "analytics/warehouse/output/narxai_dw.sqlite"
HORIZONS = (1, 2, 3, 4)
COVER = 0.90
VERSION = "v2"
UNUSUAL_Q, MIN_HISTORY = 0.99, 104  # a series is "unusual" if |4-week change| exceeds its own earlier 99% quantile
FEATS = ["l1", "l4", "l13", "gap", "season", "target_week", "product"]


def load() -> pd.DataFrame:
    with sqlite3.connect(f"file:{DW.as_posix()}?mode=ro", uri=True) as con:
        d = pd.read_sql("select f.date, f.region, f.canonical_id, f.price from fact_price_weekly f "
                        "join dim_product p using(canonical_id) where p.model_ready = 1", con, parse_dates=["date"])
    return np.log(d.pivot_table(index="date", columns=["canonical_id", "region"], values="price"))


def panel(P: pd.DataFrame, h: int) -> pd.DataFrame:
    """One row per series and origin week; every feature is known at the origin."""
    regional = P.drop(columns=eda.NATIONAL, level=1)
    peer = regional.T.groupby(level=0).median().T
    codes = {c: i for i, c in enumerate(sorted(P.columns.get_level_values(0).unique()))}
    step = pd.Timedelta(weeks=h)
    parts = []
    for cid, region in P.columns:
        x = P[cid, region]
        parts.append(pd.DataFrame({
            "origin": x.index, "target": x.index + step, "canonical_id": cid, "region": region, "ln_now": x.values,
            "l1": x.diff().values, "l4": x.diff(4).values, "l13": x.diff(13).values, "gap": (x - peer[cid]).values,
            "unusual": (x.diff(4).abs() > x.diff(4).abs().shift(1).expanding(MIN_HISTORY).quantile(UNUSUAL_Q)).values,
            "season": (x.shift(52 - h) - x.shift(52)).values, "product": codes[cid],
            "target_week": (x.index + step).isocalendar().week.astype(int).values,
            "y": (x.shift(-h) - x).values}))
    return pd.concat(parts, ignore_index=True)


def fit(d: pd.DataFrame) -> HistGradientBoostingRegressor:
    d = d.dropna(subset=["y", "l13", "ln_now"])
    return HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, loss="absolute_error",
                                         random_state=0).fit(d[FEATS], d["y"])


def interval(e: pd.DataFrame) -> tuple[pd.Series, float]:
    """Half-width per product from usual cases, and one multiplier for unusual cases of all products."""
    width = e[~e["unusual"]].groupby("canonical_id")["err"].quantile(COVER)
    odd = e[e["unusual"]]
    mult = float((odd["err"] / odd["canonical_id"].map(width)).quantile(COVER)) if len(odd) else 1.0
    return width, max(mult, 1.0)


def backtest(d: pd.DataFrame) -> tuple[dict, tuple[pd.Series, float]]:
    """Metrics on 2026 and the interval half-width per product (log scale), calibrated on 2025."""
    ok = d.dropna(subset=["y", "l13", "season"]).copy()
    model = fit(ok[ok["target"] < "2025-01-01"])
    ok["pred"] = model.predict(ok[FEATS])
    ok["err"] = (ok["y"] - ok["pred"]).abs()
    cal = ok[(ok["origin"] >= "2025-01-01") & (ok["target"] < "2026-01-01")]
    test = ok[ok["origin"] >= "2026-01-01"]
    width, mult = interval(cal)
    act = np.exp(test["ln_now"] + test["y"])

    def wape(p) -> float:
        return round(float((np.exp(test["ln_now"] + p) - act).abs().sum() / act.sum() * 100), 2)

    inside = test["err"] <= test["canonical_id"].map(width) * np.where(test["unusual"], mult, 1.0)
    before = test["err"] <= test["canonical_id"].map(width)  # same width without the multiplier
    odd = test["unusual"]
    metrics = {"wape_naive": wape(0), "wape_seasonal_naive": wape(test["season"]), "wape_model": wape(test["pred"]),
               "interval_target": COVER, "interval_coverage_2026": round(float(inside.mean()), 3),
               "coverage_usual": round(float(inside[~odd].mean()), 3), "coverage_unusual": round(float(inside[odd].mean()), 3),
               "coverage_unusual_without_rule": round(float(before[odd].mean()), 3), "n_unusual_test": int(odd.sum()),
               "n_unusual_calibration": int(cal["unusual"].sum()), "unusual_multiplier_calibration": round(mult, 2),
               "n_test": len(test)}
    # the sealed interval uses all out-of-sample errors (2025-2026)
    final = interval(ok[ok["origin"] >= "2025-01-01"])
    metrics["unusual_multiplier_sealed"] = round(final[1], 2)
    return metrics, final


def seal() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    P = load()
    last = P.index.max()
    path = OUT / f"sealed_{last.date()}_{VERSION}.csv"
    if path.exists():
        raise SystemExit(f"{path.name} already exists: a sealed forecast is never overwritten")
    rows, metrics = [], {}
    for h in HORIZONS:
        d = panel(P, h)
        metrics[f"{h}w"], (width, mult) = backtest(d)
        now = d[d["origin"] == last].dropna(subset=["ln_now", "l13"]).copy()
        now["pred"] = fit(d).predict(now[FEATS])
        half = now["canonical_id"].map(width) * np.where(now["unusual"], mult, 1.0)
        rows.append(pd.DataFrame({
            "origin_week": last.date(), "target_week": now["target"].dt.date, "horizon_weeks": h,
            "canonical_id": now["canonical_id"], "region": now["region"],
            "unusual": now["unusual"].astype(int), "price_now": np.exp(now["ln_now"]).round(0), "forecast": np.exp(now["ln_now"] + now["pred"]).round(0),
            "low_90": np.exp(now["ln_now"] + now["pred"] - half).round(0),
            "high_90": np.exp(now["ln_now"] + now["pred"] + half).round(0)}))
    out = pd.concat(rows, ignore_index=True)
    raw_hash = hashlib.sha256((ROOT / "data/raw/narxstat_dataset.json").read_bytes()).hexdigest()
    with sqlite3.connect(f"file:{DW.as_posix()}?mode=ro", uri=True) as con:
        dw_hash = con.execute("select sha256 from raw_file where source = 'narxstat'").fetchone()[0]
    if raw_hash != dw_hash:
        raise SystemExit("the warehouse was not built from the current NarxStat snapshot: rebuild it before sealing")
    path.write_bytes(out.to_csv(index=False, lineterminator="\n").encode("utf-8"))
    meta = {"file": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "sealed_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "last_observed_week": str(last.date()),
            "narxstat_snapshot_sha256": dw_hash,
            "rows": len(out), "unusual_series": int(out[out["horizon_weeks"] == 1]["unusual"].sum()),
            "backtest_2026": metrics,
            "note": "Pre-registered before the next NarxStat week was loaded. A miss is reported as a miss."}
    if (OUT / f"sealed_{last.date()}.csv").exists():
        meta["replaces"] = f"sealed_{last.date()}.csv (v1): calm-week intervals were too narrow for extreme moves; v1 is kept"
    (OUT / f"sealed_{last.date()}_{VERSION}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False, indent=2))
    print(out[(out["canonical_id"] == "siat-066") & (out["region"] == eda.NATIONAL)].to_string(index=False))


def verify(snapshot: Path) -> None:
    w, _ = eda.load_weekly(snapshot)
    for meta_path in sorted(OUT.glob("sealed_*.json")):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        csv = OUT / meta["file"]
        if hashlib.sha256(csv.read_bytes()).hexdigest() != meta["sha256"]:
            raise SystemExit(f"{csv.name}: hash does not match, the file was changed after sealing")
        f = pd.read_csv(csv, parse_dates=["target_week"])
        # NarxStat steps are not always 7 days: a target is the h-th observed week, at most 3 days from the planned date
        weeks = sorted(d for d in w["date"].unique() if d > pd.Timestamp(meta["last_observed_week"]))
        f["observed_week"] = f["horizon_weeks"].map(dict(enumerate(weeks, start=1)))
        f["observed_week"] = pd.to_datetime(f["observed_week"])
        close = (f["observed_week"] - f["target_week"]).abs() <= pd.Timedelta(days=3)
        j = f[close].merge(w.rename(columns={"date": "observed_week", "price": "actual"})[["observed_week", "canonical_id", "region", "actual"]],
                           on=["observed_week", "canonical_id", "region"])
        print(csv.name, "hash OK, matched rows:", len(j), "of", len(f), "| new weeks in snapshot:", len(weeks),
              "| rows whose week is more than 3 days off:", int((f["observed_week"].notna() & ~close).sum()))
        if j.empty:
            print("no new week in this snapshot yet")
            continue
        j["inside"] = j["actual"].between(j["low_90"], j["high_90"])
        for h, g in j.groupby("horizon_weeks"):
            print(f"{h}w: n={len(g)} WAPE model={(g['forecast'] - g['actual']).abs().sum() / g['actual'].sum():.2%} "
                  f"naive={(g['price_now'] - g['actual']).abs().sum() / g['actual'].sum():.2%} "
                  f"inside 90% interval={g['inside'].mean():.1%}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", type=Path)
    args = ap.parse_args()
    verify(args.verify) if args.verify else seal()
