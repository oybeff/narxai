"""SYNTHETIC store-level SKU prices (is_demo=1) for the fake-promo / unexplained-spike detectors.

Why synthetic: SIAT publishes only monthly aggregates — no SKU, no promo flags. Until the team
gets permitted store snapshots, this generator produces realistic daily SKU series anchored to
the REAL SIAT Tashkent price level, with labelled injected violations (ground truth in
data/processed/demo_truth.json) so detectors can be tested with precision/recall.

Store names are generic on purpose (no real brands).
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np

STORES = ["Магазин A", "Магазин B", "Магазин C", "Магазин D"]

# canonical SIAT code -> per-store raw names (deliberately messy RU/UZ/latin to exercise matching)
SKUS: dict[str, dict] = {
    "siat-0036": {"pack": 1.0, "unit": "l", "names": [
        "Масло подсолнечное рафинированное 1л", "Kungaboqar yog'i 1 l", "МАСЛО ПОДСОЛН. 1 Л", "Подсолнечное масло, 1 литр"]},
    "siat-073": {"pack": 1.0, "unit": "kg", "names": [
        "Сахар песок 1кг", "Shakar 1 kg", "САХАР-ПЕСОК 1 КГ", "Сахар белый кристаллический 1 кг"]},
    "siat-001": {"pack": 1.0, "unit": "kg", "names": [
        "Рис девзира 1 кг", "Guruch devzira 1kg", "РИС ДЕВЗИРА 1КГ", "Рис 1 кг"]},
    "siat-034": {"pack": 10.0, "unit": "pcs", "names": [
        "Яйца куриные С1 10 шт", "Tuxum 10 dona", "ЯЙЦО КУР. 10ШТ", "Яйца отборные десяток"]},
    "siat-011": {"pack": 1.0, "unit": "kg", "names": [
        "Мука пшеничная высший сорт 1 кг", "Oliy navli un 1 kg", "МУКА В/С 1КГ", "Мука высшего сорта 1кг"]},
    "siat-027": {"pack": 1.0, "unit": "l", "names": [
        "Молоко 3,2% 1 л", "Sut 1 litr", "МОЛОКО 3.2% 1Л", "Молоко пастеризованное 1 литр"]},
    "siat-069": {"pack": 1.0, "unit": "kg", "names": [
        "Картофель 1 кг", "Kartoshka 1 kg", "КАРТОФЕЛЬ МОЛОДОЙ КГ", "Картошка 1 кг"]},
    "siat-017": {"pack": 1.0, "unit": "kg", "names": [
        "Говядина мякоть 1 кг", "Mol go'shti 1 kg", "ГОВЯДИНА Б/К 1КГ", "Говядина 1 кг"]},
}

DAYS = 180


def generate(siat_last_price: dict[str, float], end: date, out_truth: Path, seed: int = 42) -> list[dict]:
    """siat_last_price: canonical_id -> latest REAL SIAT price per unit in Tashkent."""
    rng = np.random.default_rng(seed)
    start = end - timedelta(days=DAYS - 1)
    days = [start + timedelta(days=i) for i in range(DAYS)]
    rows: list[dict] = []
    truth: list[dict] = []

    for cid, sku in SKUS.items():
        base_unit = siat_last_price.get(cid)
        if not base_unit:
            continue
        # all demo packs equal the SIAT unit (1 kg / 1 l / 10 eggs), so price per pack == SIAT unit price
        base = base_unit
        for s_idx, store in enumerate(STORES):
            markup = 1.05 + 0.05 * s_idx + rng.normal(0, 0.01)
            # slow drift ~ +1%/month with weekly repricing steps
            regular = np.empty(DAYS)
            level = base * markup / 1.06  # start ~6 months ago ~6% cheaper
            for i in range(DAYS):
                if i % 7 == 0:
                    level *= 1 + rng.normal(0.0023, 0.004)
                regular[i] = round(level, -1)
            promo = np.full(DAYS, np.nan)
            crossed = np.full(DAYS, np.nan)

            scenario = None
            # --- injected scenarios (ground truth) ---
            if store == "Магазин B" and cid == "siat-0036":
                # FAKE PROMO: hike +28% 45 days before, then "-20%" promo that lands ABOVE the old price
                hike_start, promo_start, promo_end = DAYS - 45, DAYS - 21, DAYS - 7
                pre = regular[hike_start - 1]
                regular[hike_start:] = round(pre * 1.28, -1)
                promo[promo_start:promo_end] = round(pre * 1.28 * 0.80, -1)
                crossed[promo_start:promo_end] = regular[promo_start:promo_end]
                scenario = ("fake_promo_prehike", promo_start)
            elif store == "Магазин A" and cid == "siat-034":
                # FAKE PROMO: crossed-out price never actually charged (inflated reference)
                promo_start, promo_end = DAYS - 14, DAYS - 1
                promo[promo_start:promo_end] = regular[promo_start:promo_end] * 0.98
                crossed[promo_start:promo_end] = round(regular[promo_start] * 1.35, -1)
                scenario = ("fake_promo_inflated_reference", promo_start)
            elif store == "Магазин C" and cid == "siat-073":
                # HONEST PROMO: stable price, real -15%
                promo_start, promo_end = DAYS - 20, DAYS - 10
                promo[promo_start:promo_end] = round(regular[promo_start] * 0.85, -1)
                crossed[promo_start:promo_end] = regular[promo_start:promo_end]
                scenario = ("honest_promo", promo_start)
            elif store == "Магазин D" and cid == "siat-001":
                # UNEXPLAINED SPIKE: +35% overnight, other stores flat, no factor moved
                spike = DAYS - 30
                regular[spike:] = np.round(regular[spike:] * 1.35, -1)
                scenario = ("unexplained_spike", spike)

            if scenario:
                truth.append({"store": store, "canonical_id": cid, "type": scenario[0],
                              "start": days[scenario[1]].isoformat()})

            name = sku["names"][s_idx]
            for i, d in enumerate(days):
                is_promo = not np.isnan(promo[i])
                rows.append({
                    "source_id": "demo:stores",
                    "source_url": None,
                    "collected_at": end.isoformat(),
                    "product_id": f"demo-{s_idx}-{cid}",
                    "name_raw": name, "name_ru": None, "name_uz": None,
                    "brand": None, "variant": None,
                    "pack_qty": sku["pack"], "unit": sku["unit"], "unit_text": None,
                    "region": "г. Ташкент", "store": store,
                    "observed_at": d.isoformat(), "frequency": "daily",
                    "price_uzs": float(promo[i] if is_promo else regular[i]),
                    "regular_price_uzs": float(crossed[i]) if is_promo else None,
                    "price_type": "sku_promo" if is_promo else "sku_regular",
                    "in_stock": 1, "is_demo": 1,
                })

    out_truth.parent.mkdir(parents=True, exist_ok=True)
    out_truth.write_text(json.dumps(truth, ensure_ascii=False, indent=2), encoding="utf-8")
    return rows
