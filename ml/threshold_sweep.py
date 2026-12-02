"""H5: how many signals each robust-z threshold produces — input for the economist's decision.

The threshold is a policy choice, not a modelling one: too low floods the specialist with cards,
too high hides real cases. This script runs the UNCHANGED detectors over the last 12 months at
z in {2.0, 2.5, 3.0, 3.5, 4.0} and counts the cards a specialist would see, for the republic and
for Tashkent, so Жавохир can pick the thresholds for `.env` (MAD_Z_THRESHOLD, UNEXPLAINED_Z_THRESHOLD).

Run:  python -m ml.threshold_sweep            # table + data/processed/threshold_sweep.json
      python -m ml.threshold_sweep --months 24
"""
from __future__ import annotations

import argparse
import json

import pandas as pd

from backend.app.core import db
from backend.app.core.config import NATIONAL_REGION, PROCESSED_DIR
from backend.app.signals_store import collapse_episodes
from ml import anomalies as an
from ml import factors as fx
from ml.series import factors as load_factors
from ml.series import monthly_panel, wide

THRESHOLDS = [2.0, 2.5, 3.0, 3.5, 4.0]
TASHKENT = "г. Ташкент"
TYPES = ["unexplained", "price_jump", "regional_outlier"]


def sweep(con, months: int = 12) -> dict:
    """{scope: {z: {type: n_cards}}} — cards, i.e. episodes, as shown in the UI."""
    panel = monthly_panel(con)
    fac = load_factors(con)
    since = panel["period"].max() - pd.DateOffset(months=months - 1)
    # fit once per region: the threshold only filters the result, it never changes the model
    fits, wides = {}, {}
    for region in (NATIONAL_REGION, TASHKENT):
        wides[region] = wide(panel[panel["region"] == region])
        fits[region] = fx.fit_region(wides[region], fac)

    out: dict[str, dict] = {NATIONAL_REGION: {}, TASHKENT: {}}
    for z in THRESHOLDS:
        # regional_outlier is computed once for the whole country (it compares regions with
        # each other); the Tashkent column counts the cards whose region is Tashkent.
        outliers = an.regional_outliers(panel, z, since, NATIONAL_REGION)
        for region in (NATIONAL_REGION, TASHKENT):
            rows = []
            for pid, fr in fits[region].items():
                for s in fx.unexplained_signals(fr, z, since):
                    rows.append({"type": "unexplained", "product_id": pid, "region": region, **s})
            for s in an.price_jumps(wides[region], z, since):
                rows.append({**s, "region": region})
            rows += outliers if region == NATIONAL_REGION else [o for o in outliers if o["region"] == region]
            cards = collapse_episodes(rows)
            counts = {t: sum(1 for c in cards if c["type"] == t) for t in TYPES}
            counts["total"] = len(cards)
            out[region][f"{z:.1f}"] = counts
    return {"months": months, "last_observation": panel["period"].max().strftime("%Y-%m"),
            "note": "Карточки (эпизоды), как их видит специалист. regional_outlier считается по стране; "
                    "в колонке Ташкента — только карточки этого региона.",
            "scopes": out}


def _table(scope: str, rows: dict) -> str:
    head = f"\n{scope}\n  z     " + "".join(f"{t:>20}" for t in TYPES) + f"{'ВСЕГО':>10}"
    lines = [head, "  " + "-" * (len(head.splitlines()[-1]) - 2)]
    for z, c in rows.items():
        lines.append(f"  {z:<6}" + "".join(f"{c[t]:>20}" for t in TYPES) + f"{c['total']:>10}")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--months", type=int, default=12)
    a = ap.parse_args()
    with db.session() as con:
        res = sweep(con, a.months)
    print(f"Сигналы за {res['months']} мес. по {res['last_observation']} включительно")
    for scope, rows in res["scopes"].items():
        print(_table(scope, rows))
    print("\nПорог утверждает экономист (Жавохир): MAD_Z_THRESHOLD — price_jump и regional_outlier, "
          "UNEXPLAINED_Z_THRESHOLD — unexplained. Прописать в .env.")
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    path = PROCESSED_DIR / "threshold_sweep.json"
    path.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"JSON: {path}")


if __name__ == "__main__":
    main()
