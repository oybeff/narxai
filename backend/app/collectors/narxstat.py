"""NarxStat (narx.stat.uz, National Statistics Committee): official basket + weekly prices.

Open API without registration (launched 13.11.2026):
  GET /api/basket                    official consumer basket: productCode + monthly qty
  GET /api/dataset?format=compact    weekly average prices since 2021-01, 37 goods, by region
                                     (SAOTO code) and national; 0 = not observed that week

Basket: fetched LIVE (the user's choice) and cached in memory for BASKET_TTL_S; if the API is down,
the copy in ml/index.py (DEFAULT_BASKET, read 2026-12-02) is used and the response says so.

Weekly prices go to the prices table as their own source: source_id 'narxstat', frequency
'weekly', price_type 'aggregate', canonical_id = the SIAT product. They are never mixed with the
monthly SIAT series (ТЗ: different frequency = different series).
"""
from __future__ import annotations

import ssl
import threading
import time
from datetime import datetime, timezone

import httpx

BASE = "https://narx.stat.uz/api"
UA = {"User-Agent": "NarxAI-hackathon/0.1 (open-data research)"}
SSL_CTX = ssl.create_default_context()
BASKET_TTL_S = 6 * 3600
SOURCE_URL = "https://narx.stat.uz/data"

# NarxStat productCode -> SIAT canonical product (1:1 by name, unit checked; fuel has no SIAT pair)
PRODUCT_MAP: dict[int, str] = {
    100: "siat-001",    # Guruch / рис
    4001: "siat-011",   # Oliy navli bug'doy uni / мука в/с
    4002: "siat-0012",  # Birinchi navli bug'doy uni / мука 1 сорта
    114: "siat-013",    # 1-navli bug'doy unidan non / хлеб
    1180: "siat-017",   # Mol go'shti / говядина
    120: "siat-0020",   # Qo'y go'shti / баранина
    1220: "siat-022",   # Tovuq go'shti / мясо птицы
    1250: "siat-026",   # Turli baliqlar / рыба
    127: "siat-027",    # Yangi sog'ilgan sut / молоко, л
    135: "siat-034",    # Tuxum, 10 donasi / яйца
    1301: "siat-035",   # Paxta yog'i / масло хлопковое, л
    1302: "siat-0036",  # Kungaboqar yog'i / масло подсолнечное, л
    138: "siat-037",    # Sariyog' / масло сливочное
    140: "siat-039",    # Limon
    141: "siat-0040",   # Olma / яблоки
    142: "siat-041",    # Nok / груши
    150: "siat-049",    # Uzum / виноград
    156: "siat-055",    # Karam / капуста
    158: "siat-057",    # Bodring / огурцы
    159: "siat-058",    # Pomidor / помидоры
    160: "siat-059",    # Baqlajon / баклажаны
    161: "siat-0060",   # Bulg'or qalampiri / перец
    164: "siat-063",    # Sabzi / морковь
    166: "siat-065",    # Sarimsoq / чеснок
    167: "siat-066",    # Piyoz / лук
    170: "siat-069",    # Kartoshka / картофель
    171: "siat-0070",   # Loviya / фасоль
    172: "siat-071",    # No'xat / горох
    173: "siat-0072",   # Mosh / маш
    174: "siat-073",    # Shakar / сахар
}
# Official basket items the index leaves out: their SIAT regional series have gaps and the ТЗ forbids
# imputing a missing month (docs/METHODOLOGY.md §6, Javokhir): fish, grapes, aubergine.
EXCLUDED_FROM_INDEX = {"siat-026", "siat-049", "siat-059"}

# SAOTO region code -> region name used by SIAT in our database
REGION_MAP: dict[str, str] = {
    "1703": "Андижанская область", "1706": "Бухарская область", "1708": "Джизакская область",
    "1710": "Кашкадарьинская область", "1712": "Навоийская область", "1714": "Наманганская область",
    "1718": "Самаркандская область", "1722": "Сурхандарьинская область", "1724": "Сырдарьинская область",
    "1726": "г. Ташкент", "1727": "Ташкентская область", "1730": "Ферганская область",
    "1733": "Хорезмская область", "1735": "Республика Каракалпакстан",
}
NATIONAL = "Республика Узбекистан"

_lock = threading.Lock()
_cache: dict = {}


def _get(path: str, timeout: float) -> dict:
    r = httpx.get(f"{BASE}/{path}", timeout=timeout, headers=UA, verify=SSL_CTX, follow_redirects=True)
    r.raise_for_status()
    return r.json()


def fetch_basket(timeout: float = 8.0) -> dict[str, float]:
    """Official basket as {siat_id: monthly qty}, index exclusions applied."""
    data = _get("basket", timeout)["data"]
    out = {PRODUCT_MAP[int(x["productCode"])]: float(x["qty"]) for x in data
           if int(x["productCode"]) in PRODUCT_MAP and x.get("qty")}
    out = {k: v for k, v in out.items() if k not in EXCLUDED_FROM_INDEX}
    if len(out) < 20:  # a broken or partial answer must not silently shrink the index
        raise ValueError(f"basket answer too small: {len(out)} items")
    return out


def current_basket() -> tuple[dict[str, float], dict]:
    """Live official basket (cached BASKET_TTL_S), or the built-in copy if NarxStat is unreachable."""
    from ml.index import DEFAULT_BASKET

    with _lock:
        c = _cache.get("basket")
        if c and time.time() - c[2] < BASKET_TTL_S:
            return c[0], c[1]
        try:
            b = fetch_basket()
            meta = {"source": "NarxStat GET /api/basket (живой запрос)", "url": SOURCE_URL, "live": True,
                    "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "n_items": len(b),
                    "excluded": sorted(EXCLUDED_FROM_INDEX)}
        except Exception as e:
            b = dict(DEFAULT_BASKET)
            meta = {"source": "встроенная копия корзины NarxStat (данные на 25.11.2026): API недоступен",
                    "url": SOURCE_URL, "live": False, "error": type(e).__name__, "n_items": len(b),
                    "excluded": sorted(EXCLUDED_FROM_INDEX)}
        _cache["basket"] = (b, meta, time.time())
        return b, meta


def fetch_dataset(timeout: float = 120.0) -> dict:
    return _get("dataset?format=compact", timeout)


def fetch_weekly(timeout: float = 120.0) -> list[dict]:
    return rows_from_dataset(fetch_dataset(timeout))


def rows_from_dataset(d: dict) -> list[dict]:
    """Weekly average prices -> rows of the data contract (regions + national)."""
    dates = d["allDates"]
    names = {int(p["productId"]): (p["productName"], p["unit"]) for p in d["products"]}
    collected = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows = []

    def add(code: int, region: str, series: list) -> None:
        name_uz, unit = names.get(code, (str(code), ""))
        cid = PRODUCT_MAP[code]
        # compact series: [offset, v0, v1, ...] -> v0 belongs to dates[offset]
        if not series:
            return
        for day, v in zip(dates[int(series[0] or 0):], series[1:]):
            if not v:  # 0 / null = not observed that week; never imputed
                continue
            rows.append({"source_id": "narxstat", "source_url": SOURCE_URL, "collected_at": collected,
                         "product_id": f"narxstat-{code}", "name_raw": name_uz, "name_ru": None, "name_uz": name_uz,
                         "brand": None, "variant": None, "pack_qty": None, "unit": unit, "unit_text": unit,
                         "region": region, "store": "", "canonical_id": cid, "match_score": 100.0,
                         "observed_at": day, "frequency": "weekly", "price_uzs": float(v),
                         "regular_price_uzs": None, "price_type": "aggregate", "in_stock": None, "is_demo": 0})

    for code_s, by_reg in d["weeklyHistory"].items():
        code = int(code_s)
        if code not in PRODUCT_MAP:
            continue
        for saoto, series in by_reg.items():
            if saoto in REGION_MAP:
                add(code, REGION_MAP[saoto], series)
    for code_s, series in d["nationalHistory"].items():
        if int(code_s) in PRODUCT_MAP:
            add(int(code_s), NATIONAL, series)
    return rows


if __name__ == "__main__":
    b, m = current_basket()
    print(m, len(b))
    rows = fetch_weekly()
    print(len(rows), rows[0])
