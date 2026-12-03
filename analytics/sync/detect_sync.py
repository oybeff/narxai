"""Synchronised price rises on the SYNTHETIC merchant panel (is_demo=1).

An alert is a reason to check, never proof of an agreement or a violation.
Thresholds are picked on the first half of the period and scored on the second half.
Run from the repository root: python analytics/sync/detect_sync.py
"""
from __future__ import annotations

import itertools
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "data" / "narxai"
OUT = Path(__file__).resolve().parent / "output"
KEY = ["region", "canonical_product_id"]


def load() -> tuple[pd.DataFrame, pd.DataFrame]:
    d = pd.read_csv(SRC / "B_merchant_daily_synthetic.csv.gz", parse_dates=["date"])
    e = pd.read_csv(SRC / "B_events_synthetic.csv", parse_dates=["start_date", "end_date"])
    d = d.sort_values(KEY + ["merchant_id", "date"]).reset_index(drop=True)
    # promo prices are dropped and the last regular price carried over, so a promo ending is not a "rise"
    d["regular"] = d["current_price"].where(d["price_type"] == "sku_regular")
    d["regular"] = d.groupby(KEY + ["merchant_id"])["regular"].ffill()
    # baseline: median of the 7 PREVIOUS days, no future values
    d["base"] = d.groupby(KEY + ["merchant_id"])["regular"].transform(
        lambda s: s.shift(1).rolling(7, min_periods=5).median())
    d["rise"] = d["regular"] / d["base"] - 1
    return d, e


def detect(d: pd.DataFrame, min_rise: float, window: int, min_shops: int) -> pd.DataFrame:
    up = d["rise"] >= min_rise
    onset = up & ~up.groupby([d[c] for c in KEY + ["merchant_id"]]).shift(1, fill_value=False)
    alerts = []
    for (region, product), g in d[onset].groupby(KEY):
        g = g.sort_values("date")
        blocked_until = pd.Timestamp.min
        for day in g["date"].unique():
            if day <= blocked_until:
                continue
            w = g[(g["date"] >= day) & (g["date"] < day + pd.Timedelta(days=window))]
            if w["merchant_id"].nunique() < min_shops:
                continue
            last = w["date"].max()
            alerts.append({
                "region": region, "canonical_product_id": product, "product_name": w["product_name"].iloc[0],
                "first_rise": day, "alert_date": last,
                "n_merchants": w["merchant_id"].nunique(),
                "merchants": ";".join(sorted(w["merchant_id"].unique())),
                "mean_rise_pct": round(w["rise"].mean() * 100, 1),
                "usd_change_7d_pct": round(usd_change(d, last) * 100, 2),
            })
            blocked_until = day + pd.Timedelta(days=14)
    return pd.DataFrame(alerts)


def usd_change(d: pd.DataFrame, day: pd.Timestamp) -> float:
    usd = d.drop_duplicates("date").set_index("date")["usd_uzs"].sort_index()
    return usd.asof(day) / usd.asof(day - pd.Timedelta(days=7)) - 1


def score(alerts: pd.DataFrame, events: pd.DataFrame) -> dict:
    truth = events[events["label"] == "sync_hike"]
    found, matched, on_cost_rise = set(), 0, 0
    for a in alerts.itertuples():
        same = events[(events["region"] == a.region) & (events["canonical_product_id"] == a.canonical_product_id)]
        near = same[(a.first_rise >= same["start_date"] - pd.Timedelta(days=2))
                    & (a.first_rise <= same["start_date"] + pd.Timedelta(days=4))]
        hit = near[near["label"] == "sync_hike"]
        if len(hit):
            matched += 1
            found.update(hit["event_id"])
        elif (near["label"] == "common_cost_rise").any():
            on_cost_rise += 1
    precision = matched / len(alerts) if len(alerts) else 0.0
    recall = len(found) / len(truth) if len(truth) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"alerts": len(alerts), "true_events": len(truth), "found": len(found),
            "precision": round(precision, 3), "recall": round(recall, 3), "f1": round(f1, 3),
            "alerts_on_common_cost_rise": on_cost_rise,
            "other_false_alerts": len(alerts) - matched - on_cost_rise}


def main() -> None:
    d, e = load()
    split = d["date"].min() + (d["date"].max() - d["date"].min()) / 2

    def part(alerts: pd.DataFrame, test: bool) -> dict:
        a = alerts[(alerts["first_rise"] > split) == test] if len(alerts) else alerts
        return score(a, e[(e["start_date"] > split) == test])

    grid = []
    for min_rise, window, shops in itertools.product([0.05, 0.06, 0.07, 0.08, 0.09], [1, 2, 3, 4], [3, 4]):
        alerts = detect(d, min_rise, window, shops)
        grid.append(({"min_rise": min_rise, "window_days": window, "min_shops": shops}, alerts))
    params, alerts = max(grid, key=lambda x: part(x[1], False)["f1"])

    metrics = {"is_demo": 1, "split_date": str(split.date()), "params": params,
               "tune": part(alerts, False), "test": part(alerts, True),
               "note": "Synthetic test bench only; says nothing about real sellers."}
    alerts = alerts.assign(period=(alerts["first_rise"] > split).map({True: "test", False: "tune"}),
                           action="Требует проверки: одновременный рост", source="synthetic:priceguard", is_demo=1)
    OUT.mkdir(exist_ok=True)
    alerts.to_csv(OUT / "sync_alerts.csv", index=False, encoding="utf-8-sig")
    (OUT / "sync_metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(metrics, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
