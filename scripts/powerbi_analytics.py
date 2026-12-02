"""Analytic tables for the Power BI report -> data/narxai/pbi/. Run after build_dataset.py.

Real data (weekly, monthly): basket index, a transparent anomaly score, cost pass-through.
Synthetic data (is_demo=1): fake-discount rule, synchronised-rise rule, a CatBoost model
with SHAP reasons, and their precision/recall against the injected labels.

Honesty notes that also belong on the slides:
- `risk_score` is a ranking score built from four visible parts, NOT a probability.
- Every feature uses only the current and earlier observations.
- Synthetic metrics describe the test bench, not the market. The fake-discount rule
  mirrors how the cases were injected, so its high score is expected by construction.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from catboost import CatBoostClassifier, Pool

SRC = Path(__file__).resolve().parents[1] / "data" / "narxai"
OUT = SRC / "pbi"
NATIONAL = "Республика Узбекистан"

# approximate regional centres, for the map only
COORDS = {
    "Андижанская область": (40.78, 72.34), "Бухарская область": (39.77, 64.42),
    "Джизакская область": (40.12, 67.84), "Кашкадарьинская область": (38.86, 65.80),
    "Навоийская область": (40.09, 65.38), "Наманганская область": (41.00, 71.67),
    "Самаркандская область": (39.65, 66.96), "Сурхандарьинская область": (37.22, 67.28),
    "Сырдарьинская область": (40.49, 68.78), "Ташкентская область": (41.00, 69.60),
    "Ферганская область": (40.39, 71.79), "Хорезмская область": (41.55, 60.63),
    "г. Ташкент": (41.31, 69.28), "Республика Каракалпакстан": (42.46, 59.60),
}
PARTS = {
    "c_local": "рост сильнее, чем в других регионах",
    "c_move": "необычно быстрый рост за 4 недели",
    "c_gap": "наценка к другим регионам выше обычной",
    "c_persist": "несколько повышений подряд",
}


def action(score: float) -> str:
    if score >= 60:
        return "Требует проверки: в первую очередь"
    if score >= 40:
        return "Наблюдать"
    return "Норма"


def top_reasons(row: pd.Series, names: dict) -> str:
    parts = sorted(((row[k], v) for k, v in names.items() if row[k] > 0.15), reverse=True)[:2]
    return "; ".join(v for _, v in parts) if parts else "заметных отклонений нет"


# ------------------------------------------------------------------ real weekly
def past_scale(s: pd.Series, window: int = 52, floor: float = 0.01) -> pd.Series:
    """Typical size of a move, from strictly earlier weeks."""
    return (s.abs().shift(1).rolling(window, min_periods=20).median() * 1.4826).clip(lower=floor)


def weekly_scores(w: pd.DataFrame) -> pd.DataFrame:
    w = w[w["region"] != NATIONAL].copy()
    w["date"] = pd.to_datetime(w["date"])
    w = w.sort_values(["region", "canonical_product_id", "date"])
    g = w.groupby(["region", "canonical_product_id"], sort=False)
    w["lp"] = np.log(w["current_price"])
    w["dln"] = g["lp"].diff().where(g["date"].diff().dt.days <= 10)
    w["dln4"] = (w["lp"] - g["lp"].shift(4)).where((w["date"] - g["date"].shift(4)).dt.days <= 35)
    by_week = w.groupby(["date", "canonical_product_id"])
    w["resid"] = w["dln"] - by_week["dln"].transform("median")
    w["gap"] = w["lp"] - by_week["lp"].transform("median")
    keys = [w["region"], w["canonical_product_id"]]
    z_local = w["resid"] / w.groupby(keys)["resid"].transform(past_scale)
    z_move = w["dln4"] / w.groupby(keys)["dln4"].transform(past_scale, floor=0.02)
    usual_gap = w.groupby(keys)["gap"].transform(lambda s: s.shift(1).rolling(52, min_periods=20).median())
    rose = (w["dln"] > 0.005).astype(float)
    w["c_local"] = (z_local / 4).clip(0, 1).fillna(0)
    w["c_move"] = (z_move / 4).clip(0, 1).fillna(0)
    w["c_gap"] = ((w["gap"] - usual_gap) / 0.15).clip(0, 1).fillna(0)
    w["c_persist"] = rose.groupby(keys).transform(lambda s: s.rolling(4, min_periods=4).sum() / 4).fillna(0)
    # a flat or falling price is never flagged
    rising = (w["dln4"] > 0.02) | (w["dln"] > 0.02)
    w["risk_score"] = (w[list(PARTS)].mean(axis=1) * 100).where(rising, 0).round(1)
    w["action"] = w["risk_score"].map(action)
    w["reasons"] = w.apply(top_reasons, axis=1, names=PARTS)
    w.loc[w["risk_score"] == 0, "reasons"] = ""
    w["change_week_pct"] = (np.expm1(w["dln"]) * 100).round(2)
    w["change_4w_pct"] = (np.expm1(w["dln4"]) * 100).round(2)
    w["gap_to_median_pct"] = (np.expm1(w["gap"]) * 100).round(2)
    w["is_latest"] = (w["date"] >= w["date"].max() - pd.Timedelta(days=27)).astype(int)
    cols = ["date", "region", "category", "canonical_product_id", "product_name", "unit", "current_price",
            "price_lag", "min_price_30d", "usd_uzs", "external_price_idx", "change_week_pct", "change_4w_pct",
            "gap_to_median_pct", "c_local", "c_move", "c_gap", "c_persist", "risk_score", "action", "reasons",
            "is_latest"]
    return w[cols].round({"c_local": 3, "c_move": 3, "c_gap": 3, "c_persist": 3})


def basket_index(weekly_raw: pd.DataFrame) -> pd.DataFrame:
    """Young index of the 8 products, official expenditure shares, first week = 100."""
    d = weekly_raw[weekly_raw["canonical_product_id"].notna()].copy()
    share = d.drop_duplicates("canonical_product_id").set_index("canonical_product_id")["basket_weight"].dropna()
    share = share / share.sum()
    rows = []
    for region, g in d.groupby("region"):
        p = g.pivot_table(index="date", columns="canonical_product_id", values="current_price")[share.index].dropna()
        idx = (p / p.iloc[0]).mul(share, axis=1).sum(axis=1) * 100
        year = idx.pct_change(52) * 100
        rows.append(pd.DataFrame({"date": idx.index, "region": region, "basket_index": idx.round(2),
                                  "change_year_pct": year.round(2)}))
    return pd.concat(rows, ignore_index=True)


# ------------------------------------------------------------------ pass-through
def passthrough(m: pd.DataFrame) -> pd.DataFrame:
    """Region fixed-effects regression of monthly log price changes on cost changes.

    Costs vary by month only, so standard errors are clustered by month, not by region.
    """
    m = m[m["region"] != NATIONAL].copy()
    m["date"] = pd.to_datetime(m["date"])
    m = m.sort_values(["region", "canonical_product_id", "date"])
    out = []
    for pid, g in m.groupby("canonical_product_id"):
        g = g.copy()
        gr = g.groupby("region")
        g["y"] = gr["current_price"].transform(lambda s: np.log(s).diff())
        has_ext = g["external_price_idx"].notna().mean() > 0.5
        costs = {"usd": "usd_uzs"} | ({"ext": "external_price_idx"} if has_ext else {})
        names = []
        for short, col in costs.items():
            g[f"d{short}"] = gr[col].transform(lambda s: np.log(s).diff())
            for lag in range(3):
                g[f"{short}_l{lag}"] = g.groupby("region")[f"d{short}"].shift(lag)
                names.append(f"{short}_l{lag}")
        dummies = pd.get_dummies(g["date"].dt.month, prefix="m", drop_first=True, dtype=float)
        d = pd.concat([g[["region", "date", "y"] + names], dummies], axis=1).dropna()
        x_cols = names + list(dummies.columns)
        z = d[["y"] + x_cols] - d.groupby("region")[["y"] + x_cols].transform("mean")
        X, y = z[x_cols].to_numpy(float), z["y"].to_numpy(float)
        inv = np.linalg.pinv(X.T @ X)
        beta = inv @ X.T @ y
        e = y - X @ beta
        meat = np.zeros((X.shape[1], X.shape[1]))
        months = d["date"].to_numpy()
        for t in np.unique(months):
            score = X[months == t].T @ e[months == t]
            meat += np.outer(score, score)
        n_t = len(np.unique(months))
        cov = inv @ meat @ inv * n_t / (n_t - 1)
        r2 = 1 - (e @ e) / (y @ y)
        for short, label in [("usd", "курс USD/UZS"), ("ext", "мировая цена")]:
            if short not in costs:
                continue
            c = np.array([1.0 if col.startswith(short + "_l") else 0.0 for col in x_cols])
            total, se = float(c @ beta), float(np.sqrt(c @ cov @ c))
            out.append({"canonical_product_id": pid, "product_name": g["product_name"].iloc[0], "driver": label,
                        "passthrough_3m": round(total, 3), "std_error": round(se, 3),
                        "t_stat": round(total / se, 2), "significant_5pct": int(abs(total / se) >= 1.96),
                        "r2_within": round(float(r2), 3), "n_obs": len(d), "n_months": n_t})
    return pd.DataFrame(out)


# ------------------------------------------------------------------ synthetic
SYN_PARTS = {"change_1d": "резкое изменение за день", "change_7d": "изменение за неделю",
             "others_rose": "другие магазины подняли цену одновременно", "old_gap": "старая цена выше минимума за 30 дней",
             "discount_pct": "размер заявленной скидки", "vs_min30": "цена относительно минимума за 30 дней",
             "peer_gap": "дороже или дешевле соседних магазинов"}
BAD = ["fake_discount", "never_charged_old_price", "sync_hike"]


def synthetic_detectors(s: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    s = s.copy()
    s["date"] = pd.to_datetime(s["date"])
    s = s.sort_values(["region", "canonical_product_id", "merchant_id", "date"]).reset_index(drop=True)
    series = ["region", "canonical_product_id", "merchant_id"]
    g = s.groupby(series, sort=False)
    s["change_1d"] = s["current_price"] / g["current_price"].shift(1) - 1
    s["change_2d"] = s["current_price"] / g["current_price"].shift(2) - 1
    s["change_7d"] = s["current_price"] / g["current_price"].shift(7) - 1
    market = ["date", "region", "canonical_product_id"]
    s["jumped"] = (s["change_2d"] > 0.07).astype(int)
    s["others_rose"] = s.groupby(market)["jumped"].transform("sum") - s["jumped"]
    s["peer_gap"] = s["current_price"] / s.groupby(market)["current_price"].transform("median") - 1
    s["promo_start"] = (s["old_price"].notna() & (s["promo_start_date"] == s["date"].dt.strftime("%Y-%m-%d"))).astype(int)
    s["old_gap"] = (s["old_price"] / s["min_price_30d"] - 1).fillna(0)
    s["discount_pct"] = (1 - s["current_price"] / s["old_price"]).fillna(0)
    s["vs_min30"] = (s["current_price"] / s["min_price_30d"] - 1).fillna(0)

    # candidates: the moments worth judging (a new promotion, or a clear one-day / two-day jump)
    new_jump = (s["jumped"] == 1) & (g["jumped"].shift(1).fillna(0) == 0)
    c = s[((s["promo_start"] == 1) | new_jump) & s["min_price_30d"].notna()].copy()
    c["label"] = c["label"].fillna("normal")
    c["truth"] = c["label"].isin(BAD).astype(int)
    c["rule_fake_discount"] = ((c["promo_start"] == 1) & (c["old_price"] > c["min_price_30d"] * 1.005)).astype(int)
    c["rule_sync"] = ((c["jumped"] == 1) & (c["others_rose"] >= 2)).astype(int)
    c["rule_any"] = (c[["rule_fake_discount", "rule_sync"]].max(axis=1))

    feats = list(SYN_PARTS)
    c[feats] = c[feats].fillna(0)
    cut = c["date"].quantile(0.6)
    train, test = c[c["date"] <= cut], c[c["date"] > cut]
    model = CatBoostClassifier(iterations=200, depth=4, learning_rate=0.05, random_seed=42,
                               verbose=False, allow_writing_files=False)
    model.fit(train[feats], train["truth"])
    c["model_score"] = (model.predict_proba(c[feats])[:, 1] * 100).round(1)
    shap = model.get_feature_importance(Pool(c[feats]), type="ShapValues")[:, :-1]
    order = np.argsort(-shap, axis=1)
    c["reasons"] = ["; ".join(SYN_PARTS[feats[j]] for j in order[i, :2] if shap[i, j] > 0) or "признаков риска нет"
                    for i in range(len(c))]
    c["period"] = np.where(c["date"] <= cut, "обучение", "проверка")

    def score(pred, truth, name, scope):
        tp = int(((pred == 1) & (truth == 1)).sum())
        fp = int(((pred == 1) & (truth == 0)).sum())
        fn = int(((pred == 0) & (truth == 1)).sum())
        p = tp / (tp + fp) if tp + fp else 0.0
        r = tp / (tp + fn) if tp + fn else 0.0
        return {"detector": name, "scope": scope, "precision": round(p, 3), "recall": round(r, 3),
                "f1": round(2 * p * r / (p + r), 3) if p + r else 0.0, "tp": tp, "fp": fp, "fn": fn,
                "is_demo": 1}

    t = c[c["period"] == "проверка"]
    metrics = [
        score(t["rule_any"], t["truth"], "Правила (скидка + синхронность)", "все случаи, отложенный период"),
        score((t["model_score"] >= 50).astype(int), t["truth"], "CatBoost", "все случаи, отложенный период"),
        score(t["rule_fake_discount"], t["label"].isin(BAD[:2]).astype(int), "Правило 30 дней",
              "только фиктивные скидки"),
        score(t["rule_sync"], (t["label"] == "sync_hike").astype(int), "Правило синхронности",
              "только синхронное повышение"),
    ]
    c["action"] = np.select(
        [(c["rule_fake_discount"] == 1), (c["rule_sync"] == 1), c["model_score"] >= 50],
        ["Требует проверки: скидка (AI-12)", "Требует проверки: одновременный рост", "Наблюдать"], "Норма")
    cols = ["date", "region", "canonical_product_id", "product_name", "merchant_id", "current_price", "old_price",
            "min_price_30d", "others_rose", "rule_fake_discount", "rule_sync", "model_score", "action", "reasons",
            "label", "period", "is_demo"]
    return c[cols], pd.DataFrame(metrics)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    w = pd.read_csv(SRC / "A_weekly_real.csv")
    m = pd.read_csv(SRC / "A_monthly_real.csv")
    s = pd.read_csv(SRC / "B_merchant_daily_synthetic.csv.gz", low_memory=False)

    weekly = weekly_scores(w)
    index = basket_index(w)
    pt = passthrough(m)
    alerts, metrics = synthetic_detectors(s)
    regions = pd.DataFrame([{"region": r, "lat": a, "lon": b} for r, (a, b) in COORDS.items()])
    regions = pd.concat([regions, pd.DataFrame([{"region": NATIONAL}])], ignore_index=True)
    products = weekly.drop_duplicates("canonical_product_id")[["canonical_product_id", "product_name", "category", "unit"]]
    dates = pd.DataFrame({"date": sorted(set(weekly["date"]))})

    tables = {"weekly": weekly, "index": index, "passthrough": pt, "demo_alerts": alerts,
              "demo_metrics": metrics, "dim_region": regions, "dim_product": products, "dim_date": dates}
    for name, df in tables.items():
        df.to_csv(OUT / f"{name}.csv", index=False, encoding="utf-8", date_format="%Y-%m-%d")
        print(f"{name:14s} {len(df):6d} rows")
    latest = weekly[weekly["is_latest"] == 1]
    print("latest 4 weeks:", latest["action"].value_counts().to_dict())
    print(metrics[["detector", "precision", "recall", "f1", "tp", "fp", "fn"]].to_string(index=False))
    print(pt[["product_name", "driver", "passthrough_3m", "t_stat", "r2_within"]].to_string(index=False))


if __name__ == "__main__":
    main()
