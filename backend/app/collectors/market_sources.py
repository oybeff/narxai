"""External market data for the mentor features (all official / international open data).

1. SIAT production (stat.uz): annual output of a product by region, thousand tons (eggs: million
   pieces). Domestic SUPPLY proxy. SIAT does not publish tonnage actually SOLD per product; we say so
   in the UI instead of inventing it.
2. World Bank Commodity Price Data ("Pink Sheet"), monthly, nominal USD. World price of the raw
   material behind a basket item (wheat, rice, sugar, sunflower oil, beef, chicken...).
3. FAO GIEWS FPMA tool: retail prices in Uzbekistan and its neighbours (Kazakhstan, Kyrgyzstan,
   Tajikistan, Russia), monthly, local currency + USD. One source and one method for all countries.

Each fetcher writes a small tidy CSV to data/raw/ (committed), so the API never needs the network.
Run: python -m backend.app.collectors.market_sources
"""
from __future__ import annotations

import io
import json
import ssl
import time
from pathlib import Path

import httpx
import pandas as pd

from backend.app.core.config import RAW_DIR

UA = {"User-Agent": "NarxAI-hackathon/0.1 (open-data research)"}
SSL_CTX = ssl.create_default_context()

# ------------------------------------------------------------------ 1. SIAT production
SIAT_BASE = "https://api.siat.stat.uz/media/uploads/sdmx/sdmx_data_{id}.json"
# SIAT dataset id -> (our product ids it supplies, unit). Primary-product output: processing
# (flour, bread) is supplied by wheat, oils by sunflower seeds / cotton, so the link is labelled.
PRODUCTION_DATASETS: dict[int, tuple[list[str], str, str]] = {
    1458: (["siat-0004", "siat-011", "siat-0012", "siat-013"], "тыс. т", "Пшеница (производство)"),
    294: (["siat-001"], "тыс. т", "Рис (производство)"),
    323: (["siat-069"], "тыс. т", "Картофель (производство)"),
    326: (["siat-058"], "тыс. т", "Помидоры (производство)"),
    328: (["siat-057"], "тыс. т", "Огурцы (производство)"),
    330: (["siat-063"], "тыс. т", "Морковь (производство)"),
    332: (["siat-066"], "тыс. т", "Лук (производство)"),
    335: (["siat-065"], "тыс. т", "Чеснок (производство)"),
    337: (["siat-055"], "тыс. т", "Капуста (производство)"),
    518: (["siat-059"], "тыс. т", "Баклажаны (производство)"),
    312: (["siat-0070"], "тыс. т", "Фасоль (производство)"),
    311: (["siat-071"], "тыс. т", "Горох (производство)"),
    344: (["siat-0040"], "тыс. т", "Яблоки (производство)"),
    346: (["siat-041"], "тыс. т", "Груши (производство)"),
    412: (["siat-049", "siat-053"], "тыс. т", "Виноград (производство)"),
    339: (["siat-0050", "siat-0051"], "тыс. т", "Бахчевые (производство)"),
    343: (["siat-0036"], "тыс. т", "Семена подсолнечника (производство)"),
    320: (["siat-073"], "тыс. т", "Сахарная свёкла (производство)"),
    415: (["siat-017"], "тыс. т", "КРС на убой, живой вес"),
    470: (["siat-0020"], "тыс. т", "Овцы и козы на убой, живой вес"),
    482: (["siat-022"], "тыс. т", "Птица на убой, живой вес"),
    490: (["siat-027", "siat-037"], "тыс. т", "Молоко (производство)"),
    494: (["siat-034"], "млн шт", "Яйца (производство)"),
    275: (["siat-003", "siat-005"], "тыс. т", "Зерновые всего (производство)"),
}


def fetch_production() -> pd.DataFrame:
    rows = []
    for ds, (pids, unit, label) in PRODUCTION_DATASETS.items():
        r = httpx.get(SIAT_BASE.format(id=ds), timeout=60, verify=SSL_CTX, headers=UA)
        r.raise_for_status()
        d = json.loads(r.content)[0]
        for rec in d["data"]:
            region = rec.get("Klassifikator_ru")
            for k, v in rec.items():
                if not (isinstance(k, str) and k.isdigit() and len(k) == 4):
                    continue
                try:
                    val = float(str(v).replace(",", ".").replace(" ", ""))
                except ValueError:
                    continue
                for pid in pids:
                    rows.append({"dataset": ds, "product_id": pid, "label": label, "region": region,
                                 "year": int(k), "value": val, "unit": unit})
        time.sleep(0.3)
    df = pd.DataFrame(rows)
    df["region"] = df["region"].replace({"Республика Узбекистан": "Республика Узбекистан"})
    return df


# ------------------------------------------------------------------ 2. World Bank Pink Sheet
PINK_URL = ("https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/"
            "related/CMO-Historical-Data-Monthly.xlsx")
# Pink Sheet column -> (our products, unit of the world price)
WORLD_SERIES: dict[str, tuple[list[str], str]] = {
    "Wheat, US HRW": (["siat-0004", "siat-011", "siat-0012", "siat-013"], "$/т"),
    "Rice, Thai 5%": (["siat-001"], "$/т"),
    "Sugar, world": (["siat-073"], "$/кг"),
    "Sunflower oil": (["siat-0036"], "$/т"),
    "Beef": (["siat-017"], "$/кг"),
    "Chicken": (["siat-022"], "$/кг"),
    "Lamb": (["siat-0020"], "$/кг"),
    "Maize": (["siat-005"], "$/т"),
    "Barley": (["siat-003"], "$/т"),
    "Cotton, A Index": (["siat-035"], "$/кг"),
    "Palm oil": ([], "$/т"),
    "Crude oil, Brent": ([], "$/барр."),
    "Urea": ([], "$/т"),
}


def fetch_world() -> pd.DataFrame:
    r = httpx.get(PINK_URL, timeout=120, headers=UA, follow_redirects=True, verify=SSL_CTX)
    r.raise_for_status()
    raw = pd.read_excel(io.BytesIO(r.content), sheet_name="Monthly Prices", header=None)
    hdr = [str(h).strip().rstrip("*").strip() for h in raw.iloc[4]]
    body = raw.iloc[6:]
    rows = []
    for name, (pids, unit) in WORLD_SERIES.items():
        if name not in hdr:
            continue
        col = hdr.index(name)
        for per, v in zip(body[0], body[col]):
            try:
                val = float(v)
            except (TypeError, ValueError):
                continue
            per = str(per)
            if "M" not in per:
                continue
            rows.append({"series": name, "period": f"{per[:4]}-{per[5:7]}", "usd": val, "unit": unit,
                         "products": ",".join(pids)})
    df = pd.DataFrame(rows)
    return df[df["period"] >= "2013-01"]


# ------------------------------------------------------------------ 3. FAO FPMA neighbours
FPMA = "https://fpma.fao.org/giews/v4/global/price_module/api/v1"
COUNTRIES = {"UZB": "Узбекистан", "KAZ": "Казахстан", "KGZ": "Кыргызстан", "TJK": "Таджикистан", "RUS": "Россия"}
# FPMA commodity name -> our product. Only like-for-like goods (same product, retail, per kg/l).
FPMA_GOODS: dict[str, str] = {
    "Potatoes": "siat-069",
    "Wheat (flour, first grade)": "siat-0012", "Wheat (flour)": "siat-0012",
    "Bread (first grade flour)": "siat-013", "Bread": "siat-013",
    "Beef meat": "siat-017",
    "Mutton meat": "siat-0020",
    "Rice": "siat-001", "Rice (polished)": "siat-001", "Rice (medium grain)": "siat-001",
    "Sunflower oil": "siat-0036",
    "Milk (fresh)": "siat-027", "Milk (pasteurised)": "siat-027", "Milk": "siat-027",
    "Sugar": "siat-073",
    "Chicken (meat)": "siat-022",
    "Carrot": "siat-063", "Tomatoes": "siat-058", "Cabbage": "siat-055",
}


def fetch_neighbours() -> pd.DataFrame:
    r = httpx.get(f"{FPMA}/FpmaSerieDomestic/", timeout=120, headers=UA, follow_redirects=True, verify=SSL_CTX)
    r.raise_for_status()
    series = [s for s in r.json()["results"]
              if s["iso3_country_code"] in COUNTRIES and s["price_type"] == "RETAIL"
              and s["commodity_name"] in FPMA_GOODS
              and s["measure_unit_label"] in ("Kg", "Liter")
              and any(p["period"] == "monthly" for p in s["periodicity"])]
    rows = []
    for s in series:
        rr = httpx.get(f"{FPMA}/FpmaSeriePrice/{s['uuid']}/", timeout=60, headers=UA, follow_redirects=True, verify=SSL_CTX)
        if rr.status_code != 200:
            continue
        for p in rr.json().get("datapoints", []):
            if p.get("periodicity") != "monthly" or p.get("price_value_dollar") is None:
                continue
            rows.append({"country": s["iso3_country_code"], "country_ru": COUNTRIES[s["iso3_country_code"]],
                         "market": s["market_name"], "commodity": s["commodity_name"],
                         "product_id": FPMA_GOODS[s["commodity_name"]], "period": p["date"][:7],
                         "local": p["price_value"], "currency": s["currency"], "usd": p["price_value_dollar"],
                         "unit": s["measure_unit_label"], "source": s.get("source_name", "")})
        time.sleep(0.2)
    df = pd.DataFrame(rows)
    # one number per country-product-month: the national average when published, else the mean of markets
    nat = df[df["market"].str.contains("National", case=False)]
    rest = df[~df.set_index(["country", "product_id"]).index.isin(nat.set_index(["country", "product_id"]).index)]
    agg = (rest.groupby(["country", "country_ru", "product_id", "period", "currency", "unit"], as_index=False)
           .agg(local=("local", "mean"), usd=("usd", "mean"), n_markets=("market", "nunique"),
                commodity=("commodity", "first"), source=("source", "first")))
    nat = (nat.groupby(["country", "country_ru", "product_id", "period", "currency", "unit"], as_index=False)
           .agg(local=("local", "mean"), usd=("usd", "mean"), commodity=("commodity", "first"),
                source=("source", "first")))
    nat["n_markets"] = 0  # 0 = national average published by the statistics office
    return pd.concat([nat, agg], ignore_index=True).sort_values(["product_id", "country", "period"])


FILES = {"production": "siat_production.csv", "world": "wb_pink_monthly.csv", "neighbours": "fpma_neighbours.csv"}


def load(kind: str, raw_dir: Path = RAW_DIR) -> pd.DataFrame:
    p = raw_dir / FILES[kind]
    return pd.read_csv(p) if p.exists() else pd.DataFrame()


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for kind, fn in (("production", fetch_production), ("world", fetch_world), ("neighbours", fetch_neighbours)):
        try:
            df = fn()
            df.to_csv(RAW_DIR / FILES[kind], index=False)
            print(f"{kind}: {len(df)} rows -> data/raw/{FILES[kind]}")
        except Exception as e:  # keep the previous CSV
            print(f"{kind}: FAILED ({type(e).__name__}: {e}), previous file kept")


if __name__ == "__main__":
    main()
