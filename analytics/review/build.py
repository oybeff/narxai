"""J4: check of five regional signals against every explanation our sources can test.

    python analytics/review/build.py

The five are chosen by rule: the strongest regional signals of the last 26 weeks, one per product.
Checks use official series and the list of verified price events (data/news/events_manual.csv).
"Not explained" means not explained by these checks; it is not a finding against anyone.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DW = ROOT / "analytics/warehouse/output/narxai_dw.sqlite"
OUT = Path(__file__).resolve().parent / "output"
NATIONAL = "Республика Узбекистан"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(f"file:{DW.as_posix()}?mode=ro", uri=True) as con:
        w = pd.read_sql("select date, region, canonical_id, price from fact_price_weekly", con, parse_dates=["date"])
        m = pd.read_sql("select date, region, canonical_id, price from fact_price_monthly", con, parse_dates=["date"])
    s = pd.read_csv(ROOT / "analytics/anomaly/output/signals.csv", parse_dates=["date", "first_week", "last_week"])
    s = s[(s["scope"] == "region") & (s["last_week"] > w["date"].max() - pd.Timedelta(weeks=26))]
    s = s.sort_values("strength", ascending=False).drop_duplicates("canonical_id").head(5)
    ev = pd.read_csv(ROOT / "data/news/events_manual.csv", parse_dates=["date"])
    out = []
    for r in s.itertuples():
        P = w[w["canonical_id"] == r.canonical_id].pivot_table(index="date", columns="region", values="price")
        own, others = P[r.region], P.drop(columns=[r.region, NATIONAL]).median(axis=1)
        i = P.index.get_loc(r.date)
        j = max(0, i - 4)
        up, up_others = (own.iloc[i] / own.iloc[j] - 1) * 100, (others.iloc[i] / others.iloc[j] - 1) * 100
        # same four calendar weeks of earlier years in the same region
        past = []
        for y in range(2021, r.date.year):
            t = r.date.replace(year=y)
            k = int(np.abs(P.index - t).argmin())
            if abs(P.index[k] - t) <= pd.Timedelta(days=4) and k >= 4:
                v = (own.iloc[k] / own.iloc[k - 4] - 1) * 100
                if pd.notna(v):
                    past.append(v)
        full = i + 4 < len(own)  # four later weeks are needed to say anything about "after"
        after = own.iloc[i + 4] / own.iloc[i] - 1 if full else np.nan
        back = bool(own.iloc[i + 1:i + 5].min() <= own.iloc[j] * 1.02) if full else None
        month = m[(m["canonical_id"] == r.canonical_id) & (m["region"] == r.region) & (m["date"] == r.date.to_period("M").to_timestamp())]["price"]
        week_avg = own[(own.index.to_period("M") == r.date.to_period("M"))].mean()
        near = ev[(ev["products"].fillna("").str.split(";").map(lambda x: r.canonical_id in [v.strip() for v in x]))
                  & (ev["date"].between(r.date - pd.Timedelta(days=90), r.date + pd.Timedelta(days=14)))]
        seasonal = pd.notna(up) and len(past) >= 3 and up <= max(past)
        market = pd.notna(up) and up > 0 and pd.notna(up_others) and up_others >= 0.6 * up
        data_ok = None if month.empty else bool(abs(week_avg / month.iloc[0] - 1) < 0.05)
        verdict = ("возможная ошибка данных" if data_ok is False else "сезон" if seasonal else "общий рост рынка" if market
                   else "есть событие-гипотеза" if len(near) else "не объяснён этими проверками")
        out.append({"product": r.product_name, "region": r.region, "week": r.date.date(), "price": r.price, "expected": round(r.expected),
                    "excess_pct": round(r.excess_pct, 1), "rise_4w_pct": None if pd.isna(up) else round(up, 1), "others_rise_4w_pct": None if pd.isna(up_others) else round(up_others, 1),
                    "same_weeks_before_max_pct": round(max(past), 1) if past else None, "years_compared": len(past),
                    "month_matches_siat": {True: "да", False: "нет", None: "месяц ещё не опубликован"}[data_ok],
                    "change_next_4w_pct": None if pd.isna(after) else round(after * 100, 1), "went_back": {True: "да", False: "нет", None: "ещё нет 4 недель"}[back],
                    "events_90d": "; ".join(near["title"].str.slice(0, 80)) or "нет в нашем списке", "verdict": verdict})
    t = pd.DataFrame(out)
    t.to_csv(OUT / "signal_review.csv", index=False, encoding="utf-8")
    lines = ["# Проверка пяти сигналов (J4)", "", "Выбор по правилу: самые сильные региональные сигналы за 26 недель, по одному на товар.",
             "Проверки: сезон прошлых лет, рост в других регионах, совпадение с SIAT, список событий. Вывод не означает нарушения.", ""]
    for r in t.itertuples():
        lines += [f"## {r.product}, {r.region}, {r.week}: {r.verdict}", "",
                  f"- Цена {r.price:.0f} сум, ожидаемая {r.expected} сум (+{r.excess_pct}%).",
                  f"- За 4 недели: регион {r.rise_4w_pct:+}%, другие регионы (медиана) {r.others_rise_4w_pct:+}%.",
                  f"- Те же недели прошлых лет в этом регионе ({r.years_compared}): максимум {r.same_weeks_before_max_pct}%.",
                  f"- Совпадает с месячной ценой SIAT: {r.month_matches_siat}. Через 4 недели: {"ещё нет 4 недель" if pd.isna(r.change_next_4w_pct) else f"{r.change_next_4w_pct}%"}, вернулась к прежней: {r.went_back}.",
                  f"- События за 90 дней: {r.events_90d}.", ""]
    (OUT / "SIGNAL_REVIEW.md").write_text("\n".join(lines), encoding="utf-8")
    print(t.drop(columns=["events_90d"]).to_string(index=False))
    print(t["events_90d"].tolist())


if __name__ == "__main__":
    main()
