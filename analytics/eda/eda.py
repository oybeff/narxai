"""Data audit (EDA) of the four official sources: NarxStat, SIAT, CBU, World Bank.

Reads only; writes to analytics/eda/output/. Run from the repository root:
    python analytics/eda/eda.py

NarxStat compact format: each series is [offset, v0, v1, ...], and v_i belongs to allDates[offset + i].
It is decoded here from data/raw because backend/app/collectors/narxstat.py reads the offset as a price.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.app.collectors.narxstat import NATIONAL, PRODUCT_MAP, REGION_MAP  # noqa: E402

OUT = Path(__file__).resolve().parent / "output"
KEY = ["canonical_id", "region"]
MAX_STEP_DAYS = 10     # longer steps are not weekly changes
JUMP = 0.5            # weekly change flagged for review, never deleted
MAX_GAP_DAYS = 21     # longest hole allowed for a modelling series
MIN_COVERAGE = 0.98   # share of weeks observed
VOLATILE_STD = 0.05   # seasonal vegetables and fruit
MAX_DEV = 0.05        # 95th percentile of the gap to the SIAT monthly price


def load_weekly(path: Path | None = None) -> tuple[pd.DataFrame, int]:
    raw = json.loads((path or ROOT / "data/raw/narxstat_dataset.json").read_text(encoding="utf-8"))
    dates = raw["allDates"]
    names = {int(p["productId"]): (p["productName"], p["unit"]) for p in raw["products"]}
    series = [(int(c), REGION_MAP[r], s) for c, by in raw["weeklyHistory"].items()
              for r, s in by.items() if r in REGION_MAP]
    series += [(int(c), NATIONAL, s) for c, s in raw["nationalHistory"].items()]
    rows = []
    for code, region, s in series:
        if code not in PRODUCT_MAP:
            continue
        if s[0] + len(s) - 1 != len(dates):
            raise ValueError(f"unexpected series length: {code} {region}")
        for i, v in enumerate(s[1:]):
            if v:  # 0 / null = not observed, never imputed
                rows.append((PRODUCT_MAP[code], *names.get(code, (str(code), "")), region, dates[s[0] + i], float(v)))
    w = pd.DataFrame(rows, columns=["canonical_id", "name_uz", "unit", "region", "date", "price"])
    w["date"] = pd.to_datetime(w["date"])
    return w.sort_values(KEY + ["date"]).reset_index(drop=True), len(dates)


def load_monthly() -> pd.DataFrame:
    with sqlite3.connect(f"file:{(ROOT / 'data/narxai.db').as_posix()}?mode=ro", uri=True) as con:
        m = pd.read_sql("select canonical_id, region, observed_at as date, price_uzs as price from prices "
                        "where source_id like 'siat:%' and is_demo = 0", con, parse_dates=["date"])
    return m.sort_values(KEY + ["date"]).reset_index(drop=True)


def write_report(s: dict, p: pd.DataFrame) -> None:
    w, m, fx, wb, a = s["weekly"], s["monthly"], s["fx"], s["world_bank"], s["agreement_weekly_vs_siat"]
    ready = p[p["model_ready"]]
    lines = [
        "# Ma'lumotlar auditi (EDA)", "", "Avtomatik yozilgan: `python analytics/eda/eda.py`.", "",
        "| Manba | Qatorlar | Davr | Izoh |", "|---|---|---|---|",
        f"| NarxStat, haftalik | {w['rows']} | {w['from']} .. {w['to']} | {w['products']} mahsulot, {w['regions']} hudud + respublika, {w['weeks']} hafta |",
        f"| SIAT, oylik | {m['rows']} | {m['from']} .. {m['to']} | {m['products']} mahsulot, {m['regions']} hudud (respublika bilan) |",
        f"| CBU, USD kursi | {fx['rows']} | {fx['from']} .. {fx['to']} | eng katta bo'shliq {fx['max_gap_days']} kun |",
        f"| World Bank, oylik | {wb['series']} qator | {wb['from']} .. {wb['to']} | 2026 gacha tugagan: {', '.join(wb['ended_before_2026'])} |", "",
        "## Sifat", "",
        f"- Dublikat: haftalik {w['duplicates']}, oylik {m['duplicates']}.",
        f"- Haftalik qatorda eng katta bo'shliq: {w['max_gap_days']} kun.",
        f"- 50% dan katta haftalik o'zgarish: {w['changes_over_50pct']} ta (`suspicious_changes.csv`). O'chirilmagan, belgilangan.",
        f"- Haftalik o'rtacha va SIAT oylik narxi: {a['pairs']} juftlik, farq medianasi {a['median']:.2%}, o'rtachasi {a['mean']:.2%}, 95-protsentil {a['p95']:.2%}.",
        "- Ikki manba mustaqil emas bo'lishi mumkin: ikkalasi ham Statistika agentligiga tegishli.", "",
        "## Model uchun mahsulotlar", "",
        f"Mezon: qamrov >= {MIN_COVERAGE:.0%}, bo'shliq <= {MAX_GAP_DAYS} kun, SIAT bilan farq (95-protsentil) <= {MAX_DEV:.0%}.",
        f"Mezondan o'tgan: {len(ready)} / {len(p)}. Tashqi narxi bor: {int(ready['fx_model_with_external'].sum())}.", "",
        "| Mahsulot | Qamrov | Haftalik std | O'zgarmagan haftalar | Tashqi narx | Keskin o'zgaruvchan |", "|---|---|---|---|---|---|"]
    lines += [f"| {r.name} | {r.coverage:.1%} | {r.weekly_std:.3f} | {r.unchanged_share:.0%} | "
              f"{r.external_series if isinstance(r.external_series, str) else '-'} | {'ha' if r.volatile else '-'} |"
              for r in ready[["name", "coverage", "weekly_std", "unchanged_share", "external_series", "volatile"]].itertuples(index=False)]
    lines += ["", "## Cheklovlar", "",
              "- Narxlar hududiy o'rtacha: do'kon darajasidagi xatti-harakat (kelishuv, soxta chegirma) bu ma'lumotda ko'rinmaydi.",
              "- Narxlar haftalik va oylik: kunlik yoki real vaqt ma'lumoti emas.",
              "- Kurs hamma hududda bir xil: kurs ta'siri haqidagi axborot haftalar soni bilan cheklangan.",
              "- World Bank narxlari oylik, jahon birjasi narxi; mahalliy importning haqiqiy narxi emas."]
    (OUT / "EDA.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    w, n_weeks = load_weekly()
    m = load_monthly()
    fx = pd.read_csv(ROOT / "data/analytics/fx_daily.csv", parse_dates=["date"])
    wb = pd.read_csv(ROOT / "data/raw/wb_pink_monthly.csv")

    g = w.groupby(KEY)
    w["gap_days"] = g["date"].diff().dt.days
    w["change"] = g["price"].pct_change().where(w["gap_days"] <= MAX_STEP_DAYS)  # a change over a hole is not weekly
    w["suspicious"] = w["change"].abs() > JUMP

    # agreement with the independent monthly source
    a = w.assign(month=w["date"].dt.to_period("M")).groupby(KEY + ["month"])["price"].mean().rename("weekly").reset_index()
    a = a.merge(m.assign(month=m["date"].dt.to_period("M")).rename(columns={"price": "siat"})[KEY + ["month", "siat"]],
                on=KEY + ["month"])
    a["dev"] = (a["weekly"] / a["siat"] - 1).abs()

    p = w.groupby("canonical_id").agg(
        name=("name_uz", "first"), unit=("unit", "first"), regions=("region", "nunique"), rows=("price", "size"),
        first=("date", "min"), last=("date", "max"), max_gap_days=("gap_days", "max"),
        median_price=("price", "median"), weekly_std=("change", "std"),
        unchanged_share=("change", lambda s: (s == 0).mean()), jumps_over_50pct=("suspicious", "sum"))
    p["coverage"] = p["rows"] / (p["regions"] * n_weeks)
    p["dev_from_siat_median"] = a.groupby("canonical_id")["dev"].median()
    p["dev_from_siat_p95"] = a.groupby("canonical_id")["dev"].quantile(0.95)

    ext = {}
    for series, products, period in wb.groupby(["series", "products"])["period"].max().reset_index().itertuples(index=False):
        for cid in products.split(","):
            if period >= "2026-01" and cid != "siat-035":  # cotton lint is a weak proxy for cottonseed oil
                ext[cid] = series
    p["external_series"] = pd.Series(ext)
    p["model_ready"] = ((p["coverage"] >= MIN_COVERAGE) & (p["max_gap_days"] <= MAX_GAP_DAYS)
                        & (p["dev_from_siat_p95"] <= MAX_DEV))
    # jumps never exclude a product (that would remove what we look for); volatile ones are only labelled
    p["volatile"] = p["weekly_std"] > VOLATILE_STD
    p["fx_model_with_external"] = p["model_ready"] & p["external_series"].notna()
    p = p.sort_values(["model_ready", "canonical_id"], ascending=[False, True])

    p.to_csv(OUT / "product_audit.csv", encoding="utf-8-sig")
    w[w["suspicious"]].to_csv(OUT / "suspicious_changes.csv", index=False, encoding="utf-8-sig")

    fxg = fx["date"].diff().dt.days
    regional = w[w["region"] != NATIONAL]
    ready = p[p["model_ready"]]
    summary = {
        "weekly": {"rows": len(w), "products": int(w["canonical_id"].nunique()), "regions": int(regional["region"].nunique()),
                   "weeks": n_weeks, "from": str(w["date"].min().date()), "to": str(w["date"].max().date()),
                   "duplicates": int(w.duplicated(KEY + ["date"]).sum()), "max_gap_days": int(w["gap_days"].max()),
                   "changes_over_50pct": int(w["suspicious"].sum())},
        "monthly": {"rows": len(m), "products": int(m["canonical_id"].nunique()), "regions": int(m["region"].nunique()),
                    "from": str(m["date"].min().date()), "to": str(m["date"].max().date()),
                    "duplicates": int(m.duplicated(KEY + ["date"]).sum())},
        "fx": {"rows": len(fx), "from": str(fx["date"].min().date()), "to": str(fx["date"].max().date()),
               "max_gap_days": int(fxg.max()), "currency": sorted(fx["ccy"].unique())},
        "world_bank": {"series": int(wb["series"].nunique()), "from": wb["period"].min(), "to": wb["period"].max(),
                       "ended_before_2026": sorted(s for s, e in wb.groupby("series")["period"].max().items() if e < "2026-01")},
        "agreement_weekly_vs_siat": {"pairs": len(a), "mean": round(a["dev"].mean(), 4),
                                     "median": round(a["dev"].median(), 4), "p95": round(a["dev"].quantile(0.95), 4)},
        "model_ready_products": ready["name"].to_dict(),
        "with_external_price": ready.loc[ready["fx_model_with_external"], "external_series"].to_dict(),
        "volatile": ready.loc[ready["volatile"], "name"].to_dict(),
        "rules": {"min_coverage": MIN_COVERAGE, "max_gap_days": MAX_GAP_DAYS, "max_dev_p95": MAX_DEV, "jump": JUMP},
    }
    (OUT / "eda_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    write_report(summary, p)
    cols = ["name", "coverage", "max_gap_days", "weekly_std", "unchanged_share", "jumps_over_50pct",
            "dev_from_siat_p95", "external_series", "model_ready"]
    print(p[cols].round(3).to_string())


if __name__ == "__main__":
    main()
