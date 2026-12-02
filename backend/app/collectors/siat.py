"""SIAT (stat.uz) collector: monthly average prices on dehkan markets by region.

Source: https://siat.stat.uz — official open data of the Statistics Agency of Uzbekistan.
Each dataset is SDMX-like JSON: metadata[] + data[] where each row = one product,
columns "2013-M01".."2026-M10" = price in UZS per unit (mostly per kg).
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import ssl

import httpx

# System trust store (Windows/macOS) — SIAT serves an incomplete chain that certifi rejects.
SSL_CTX = ssl.create_default_context()

BASE = "https://api.siat.stat.uz/media/uploads/sdmx/sdmx_data_{id}.json"

# dataset id -> region (RU name). 1327 = republic aggregate.
REGION_DATASETS: dict[int, str] = {
    1327: "Республика Узбекистан",
    3771: "Андижанская область",
    3772: "Бухарская область",
    3773: "Джизакская область",
    3774: "Кашкадарьинская область",
    3775: "Навоийская область",
    3776: "Наманганская область",
    3777: "Самаркандская область",
    3778: "Сурхандарьинская область",
    3779: "Сырдарьинская область",
    3780: "г. Ташкент",
    3781: "Ташкентская область",
    3782: "Ферганская область",
    3783: "Хорезмская область",
    3784: "Республика Каракалпакстан",
}
CPI_MONTHLY_DATASET = 1286  # CPI vs previous month, %, by COICOP-2018 groups

PERIOD_RE = re.compile(r"^(\d{4})-[MМ](\d{2})$")  # SIAT mixes Latin M and Cyrillic М


def fetch_dataset(ds_id: int, raw_dir: Path, retries: int = 4) -> dict:
    """Download one dataset (cached to data/raw). Returns parsed JSON object."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    cache = raw_dir / f"siat_{ds_id}.json"
    url = BASE.format(id=ds_id)
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            r = httpx.get(url, timeout=30, verify=SSL_CTX, headers={"User-Agent": "NarxAI-hackathon/0.1"})
            r.raise_for_status()
            cache.write_bytes(r.content)
            return json.loads(r.content)[0]
        except Exception as e:  # network / rate limit
            last_err = e
            time.sleep(2 * (attempt + 1))
    if cache.exists():  # offline fallback: last saved copy
        return json.loads(cache.read_bytes())[0]
    raise RuntimeError(f"SIAT dataset {ds_id} unavailable: {last_err}")


def parse_period(col: str) -> str | None:
    m = PERIOD_RE.match(col.strip())
    return f"{m.group(1)}-{m.group(2)}-01" if m else None


def meta_value(ds: dict, key_ru_part: str) -> str | None:
    for m in ds.get("metadata", []):
        if key_ru_part.lower() in (m.get("name_ru") or "").lower():
            return m.get("value_ru")
    return None


def dataset_to_records(ds_id: int, ds: dict, region: str) -> list[dict]:
    """Convert a SIAT price dataset into rows of the NarxAI data contract."""
    collected_at = datetime.now(timezone.utc).isoformat()
    unit_text = meta_value(ds, "единица измерения") or "сум за кг"
    out: list[dict] = []
    for row in ds.get("data", []):
        name_ru = (row.get("Klassifikator_ru") or "").strip()
        name_uz = (row.get("Klassifikator") or "").strip()
        code = str(row.get("Code") or name_ru)
        if not name_ru:
            continue
        unit = "kg"
        low = name_ru.lower()
        if "литр" in low or " л)" in low or "(л" in low:
            unit = "l"
        elif "десят" in low or "штук" in low or "(шт" in low:
            unit = "pcs"
        for col, val in row.items():
            period = parse_period(col)
            if period is None or val in (None, "", "-", "…"):
                continue
            try:
                price = float(str(val).replace(",", ".").replace(" ", ""))
            except ValueError:
                continue
            if price <= 0:
                continue
            out.append(
                {
                    "source_id": f"siat:{ds_id}",
                    "source_url": BASE.format(id=ds_id),
                    "collected_at": collected_at,
                    "product_id": f"siat-{code}",
                    "name_raw": name_ru,
                    "name_ru": name_ru,
                    "name_uz": name_uz,
                    "brand": None,
                    "variant": None,
                    "pack_qty": 1.0,
                    "unit": unit,
                    "unit_text": unit_text,
                    "region": region,
                    "observed_at": period,
                    "frequency": "monthly",
                    "price_uzs": price,
                    "price_type": "aggregate",
                    "in_stock": None,
                    "is_demo": False,
                }
            )
    return out


def fetch_cpi(raw_dir: Path) -> list[dict]:
    """Monthly CPI (% to previous month) — the all-items row only."""
    ds = fetch_dataset(CPI_MONTHLY_DATASET, raw_dir)
    rows = ds.get("data", [])
    if not rows:
        return []
    total = rows[0]  # first row = all goods and services
    out = []
    for col, val in total.items():
        p = parse_period(col)
        if p and val not in (None, ""):
            out.append({"period": p, "cpi_mom": float(val)})
    return out
