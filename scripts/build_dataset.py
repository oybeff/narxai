"""Build the PriceGuard dataset -> data/narxai/. Run: python scripts/build_dataset.py

Two layers that are never mixed:
  A. real        A_weekly_real.csv (NarxStat), A_monthly_real.csv (SIAT), A_stores_real.csv (korzinka)
  B. synthetic   B_merchant_daily_synthetic.csv.gz + B_events_synthetic.csv   (is_demo = 1)

Layer B exists because no real multi-merchant price history is available. Its price LEVEL
follows the real regional weekly average; everything about merchants, promotions and
injected events is simulated, with a fixed seed. Its labels are ground truth for testing a
detector, never evidence about any real seller.

No future leakage: min_price_30d and price_lag use strictly earlier observations; the
external price index uses the previous calendar month.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.core import db  # noqa: E402
from ml.index import DEFAULT_BASKET  # noqa: E402
from ml.series import factors  # noqa: E402

OUT = ROOT / "data" / "narxai"
NATIONAL = "Республика Узбекистан"
SEED = 20261202
EXT_BASE = "2022-01"  # external index = 100 in this month
# a deliberately small set: enough to demonstrate every model, nothing more
PRODUCTS = ["siat-0036", "siat-011", "siat-073", "siat-001", "siat-017", "siat-022", "siat-034", "siat-069"]
WEEKLY_FROM, MONTHLY_FROM = "2023-01-01", "2019-01-01"
N_MERCHANTS, N_DAYS = 5, 120

CATEGORY = {
    "Зерно": ["siat-001", "siat-003", "siat-0004", "siat-005"],
    "Мука и хлеб": ["siat-011", "siat-0012", "siat-013"],
    "Корма": ["siat-006", "siat-0008", "siat-009", "siat-010"],
    "Мясо и рыба": ["siat-017", "siat-0020", "siat-022", "siat-026"],
    "Молоко и яйца": ["siat-027", "siat-034", "siat-037"],
    "Масла": ["siat-035", "siat-0036"],
    "Фрукты": ["siat-039", "siat-0040", "siat-041", "siat-049", "siat-0050", "siat-0051", "siat-053"],
    "Овощи": ["siat-055", "siat-057", "siat-058", "siat-059", "siat-0060", "siat-061", "siat-063",
              "siat-065", "siat-066", "siat-069"],
    "Бобовые": ["siat-0070", "siat-071", "siat-0072"],
    "Сахар": ["siat-073"],
}
CATEGORY_OF = {pid: cat for cat, ids in CATEGORY.items() for pid in ids}

COLUMNS = ["date", "region", "category", "canonical_product_id", "product_name", "merchant_id",
           "current_price", "old_price", "min_price_30d", "price_lag", "price_type", "frequency",
           "unit", "pack_qty", "usd_uzs", "usd_source", "external_price_idx", "basket_qty",
           "basket_weight", "source_id", "source_url", "is_demo"]


# ------------------------------------------------------------------ factors
def usd_lookup() -> tuple[dict, dict]:
    daily = {}
    p = ROOT / "data" / "analytics" / "fx_daily.csv"
    if p.exists():
        d = pd.read_csv(p)
        d = d[d["ccy"] == "USD"]
        daily = dict(zip(d["date"], d["uzs_per_unit"]))
    with db.session() as con:
        f = factors(con)
    monthly = {i.strftime("%Y-%m"): v for i, v in f["usd_uzs"].dropna().items()}
    return daily, monthly


def external_index() -> pd.DataFrame:
    """World Bank prices as an index per product and month, shifted one month (no leakage)."""
    w = pd.read_csv(ROOT / "data" / "raw" / "wb_pink_monthly.csv")
    base = w[w["period"] == EXT_BASE].set_index("series")["usd"]
    w = w[w["series"].isin(base.index)].copy()
    w["idx"] = w["usd"] / w["series"].map(base) * 100
    w["canonical_product_id"] = w["products"].str.split(",")
    w = w.explode("canonical_product_id")
    w["canonical_product_id"] = w["canonical_product_id"].str.strip()
    g = w.groupby(["canonical_product_id", "period"], as_index=False)["idx"].mean()
    g["month"] = (pd.PeriodIndex(g["period"], freq="M") + 1).astype(str)
    return g.rename(columns={"idx": "external_price_idx"})[["canonical_product_id", "month", "external_price_idx"]]


def basket_weights(monthly: pd.DataFrame) -> dict:
    """Expenditure share of each official basket item at 2022-01 national prices."""
    m = monthly[(monthly["region"] == NATIONAL) & (monthly["date"] == "2022-01-01")]
    p0 = dict(zip(m["canonical_product_id"], m["current_price"]))
    spend = {k: q * p0[k] for k, q in DEFAULT_BASKET.items() if k in p0}
    total = sum(spend.values())
    return {k: v / total for k, v in spend.items()}


def enrich(df: pd.DataFrame, daily: dict, monthly: dict, ext: pd.DataFrame, weights: dict) -> pd.DataFrame:
    day = df["date"]
    month = day.str.slice(0, 7)
    exact = day.map(daily) if df["frequency"].iloc[0] != "monthly" else pd.Series(np.nan, index=df.index)
    df["usd_uzs"] = exact.fillna(month.map(monthly))
    df["usd_source"] = np.where(exact.notna(), "cbu_daily", "cbu_monthly")
    df["month"] = month
    df = df.merge(ext, on=["canonical_product_id", "month"], how="left").drop(columns="month")
    df["category"] = df["canonical_product_id"].map(CATEGORY_OF).fillna("")
    df["basket_qty"] = df["canonical_product_id"].map(DEFAULT_BASKET)
    df["basket_weight"] = df["canonical_product_id"].map(weights)
    return df


def add_history(df: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    """price_lag = previous observation; min_price_30d = lowest price in the 30 days BEFORE the date.

    Left empty until the series has 30 days of history, so a short window is never passed off
    as a 30-day minimum.
    """
    df = df.sort_values(keys + ["date"]).reset_index(drop=True)
    df["price_lag"] = df.groupby(keys, sort=False)["current_price"].shift(1)
    out = np.full(len(df), np.nan)
    when = pd.to_datetime(df["date"])
    for _, idx in df.groupby(keys, sort=False).indices.items():
        s = pd.Series(df["current_price"].to_numpy()[idx], index=pd.DatetimeIndex(when.iloc[idx]))
        low = s.rolling("30D", closed="left").min().to_numpy(copy=True)
        low[(s.index - s.index[0]).days < 30] = np.nan
        out[idx] = low
    df["min_price_30d"] = out
    return df


# ------------------------------------------------------------------ layer A
def real_rows(con, where: str, frequency: str) -> pd.DataFrame:
    q = f"""select substr(observed_at,1,10) date, region, canonical_id canonical_product_id,
                   coalesce(name_ru, name_raw) product_name, coalesce(store,'') merchant_id,
                   price_uzs current_price, regular_price_uzs old_price, price_type,
                   coalesce(unit,'') unit, pack_qty, source_id, source_url, is_demo
            from prices where {where}"""
    df = pd.read_sql(q, con)
    df["frequency"] = frequency
    df["canonical_product_id"] = df["canonical_product_id"].fillna("")
    return df


def aggregate_units(df: pd.DataFrame) -> pd.DataFrame:
    eggs = df["canonical_product_id"] == "siat-034"
    df["pack_qty"] = np.where(eggs, 10, 1)
    df.loc[eggs, "unit"] = "pcs"
    return df


# ------------------------------------------------------------------ layer B
def synthetic(weekly: pd.DataFrame, n_merchants: int = N_MERCHANTS,
              n_days: int = N_DAYS) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(SEED)
    w = weekly[weekly["region"] != NATIONAL]
    end = pd.Timestamp(w["date"].max())
    days = pd.date_range(end=end, periods=n_days, freq="D")
    products = sorted(PRODUCTS)
    regions = sorted(w["region"].unique())

    base = {}
    for (region, pid), g in w[w["canonical_product_id"].isin(products)].groupby(["region", "canonical_product_id"]):
        s = g.set_index(pd.to_datetime(g["date"]))["current_price"].sort_index()
        s = s.reindex(s.index.union(days)).ffill().bfill().reindex(days)  # last published value
        base[(region, pid)] = s.to_numpy(dtype=float)
    keys = sorted(base)

    prices, old, labels, events, starts, ids = {}, {}, {}, {}, {}, []
    for region, pid in keys:
        r = regions.index(region) + 1
        for m in range(1, n_merchants + 1):
            k = (region, pid, f"DEMO-{r:02d}-{m:02d}")
            ids.append(k)
            level = base[(region, pid)] * np.exp(rng.normal(0, 0.04))
            path = np.empty(n_days)
            current = level[0]
            for t in range(n_days):  # sticky prices: a shop re-prices only now and then
                if rng.random() < 0.12:
                    current = level[t] * np.exp(rng.normal(0, 0.012))
                path[t] = current
            prices[k] = path
            old[k] = np.full(n_days, np.nan)
            labels[k] = np.array(["normal"] * n_days, dtype=object)
            events[k] = np.array([""] * n_days, dtype=object)
            starts[k] = np.array([""] * n_days, dtype=object)

    log: list[dict] = []
    used: set = set()

    def free(k):
        return k not in used

    def record(kind, region, pid, merchants, start, length, size):
        eid = f"E{len(log) + 1:04d}"
        log.append({"event_id": eid, "label": kind, "region": region, "canonical_product_id": pid,
                    "merchants": ";".join(merchants), "start_date": days[start].date().isoformat(),
                    "end_date": days[start + length - 1].date().isoformat(), "size_pct": round(size * 100, 1),
                    "n_merchants": len(merchants), "is_demo": 1})
        return eid

    def mark(k, a, b, kind, eid):
        labels[k][a:b] = kind
        events[k][a:b] = eid

    def pick_series(n):
        out = []
        for i in rng.permutation(len(ids)):
            k = ids[i]
            if free(k):
                used.add(k)
                out.append(k)
                if len(out) == n:
                    break
        return out

    # group events are placed first: they need several free shops in the same market
    def group_event(kind, count, lo, hi, share_lo, share_hi, spread_days, length):
        made = 0
        for i in rng.permutation(len(keys)):
            if made == count:
                break
            region, pid = keys[i]
            pool = [(region, pid, f"DEMO-{regions.index(region) + 1:02d}-{m:02d}") for m in range(1, n_merchants + 1)]
            pool = [k for k in pool if free(k)]
            n = int(rng.integers(share_lo, share_hi + 1))
            if len(pool) < n:
                continue
            chosen = [pool[j] for j in rng.choice(len(pool), n, replace=False)]
            a = int(rng.integers(45, n_days - length - spread_days))
            size = rng.uniform(lo, hi)
            eid = record(kind, region, pid, [c[2] for c in chosen], a, length + spread_days, size)
            for k in chosen:
                used.add(k)
                s = a + int(rng.integers(0, spread_days + 1))
                prices[k][s:] = prices[k][s:] * (1 + size * rng.uniform(0.9, 1.1))
                mark(k, s, min(s + length, n_days), kind, eid)
            made += 1

    # 1. synchronised rise: several shops move within two days with no cost change
    group_event("sync_hike", 25, 0.10, 0.16, 3, 4, 1, 14)
    # 2. hard negative: a rise shared by all shops but spread over weeks, as a cost shock would be
    group_event("common_cost_rise", 12, 0.08, 0.14, 5, 5, 14, 14)
    # 3. honest promotion: the struck price is the lowest price of the previous 30 days
    for k in pick_series(120):
        a = int(rng.integers(45, n_days - 12))
        length = int(rng.integers(5, 11))
        low = prices[k][a - 30:a].min()
        depth = rng.uniform(0.08, 0.25)
        prices[k][a:a + length] = low * (1 - depth)
        old[k][a:a + length] = low
        starts[k][a:a + length] = days[a].date().isoformat()
        mark(k, a, a + length, "honest_promo", record("honest_promo", k[0], k[1], [k[2]], a, length, depth))

    # 4. fake discount: price raised shortly before, then 'discounted' to no lower than the old low
    for k in pick_series(70):
        a = int(rng.integers(50, n_days - 12))
        pre, length = int(rng.integers(5, 11)), int(rng.integers(5, 11))
        low = prices[k][a - 30 - pre:a - pre].min()
        raised = low * (1 + rng.uniform(0.15, 0.30))
        prices[k][a - pre:a] = raised
        sale = low * (1 + rng.uniform(0.01, 0.08))
        prices[k][a:a + length] = sale
        old[k][a:a + length] = raised
        starts[k][a:a + length] = days[a].date().isoformat()
        eid = record("fake_discount", k[0], k[1], [k[2]], a, length, raised / sale - 1)
        mark(k, a, a + length, "fake_discount", eid)

    # 5. struck price that was never charged
    for k in pick_series(40):
        a = int(rng.integers(45, n_days - 12))
        length = int(rng.integers(5, 11))
        top = prices[k][:a].max()
        invented = top * (1 + rng.uniform(0.12, 0.30))
        prices[k][a:a + length] = prices[k][a - 1]
        old[k][a:a + length] = invented
        starts[k][a:a + length] = days[a].date().isoformat()
        eid = record("never_charged_old_price", k[0], k[1], [k[2]], a, length, invented / prices[k][a] - 1)
        mark(k, a, a + length, "never_charged_old_price", eid)

    # 6. hard negative: one shop jumps alone
    group_event("single_jump", 40, 0.12, 0.25, 1, 1, 0, 10)

    frames = []
    for k in ids:
        region, pid, merchant = k
        frames.append(pd.DataFrame({
            "date": days.strftime("%Y-%m-%d"), "region": region, "canonical_product_id": pid,
            "merchant_id": merchant, "current_price": np.round(prices[k] / 10) * 10,
            "old_price": np.round(old[k] / 10) * 10, "label": labels[k], "event_id": events[k],
            "promo_start_date": starts[k],
        }))
    df = pd.concat(frames, ignore_index=True)
    names = dict(zip(weekly["canonical_product_id"], weekly["product_name"]))
    units = dict(zip(weekly["canonical_product_id"], weekly["unit"]))
    df["product_name"] = df["canonical_product_id"].map(names)
    df["unit"] = df["canonical_product_id"].map(units)
    df["price_type"] = np.where(df["old_price"].notna(), "sku_promo", "sku_regular")
    df["frequency"] = "daily"
    df["source_id"] = "synthetic:priceguard"
    df["source_url"] = ""
    df["is_demo"] = 1
    return aggregate_units(df), pd.DataFrame(log)


# ------------------------------------------------------------------ build
def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    daily, monthly_usd = usd_lookup()
    ext = external_index()
    with db.session() as con:
        weekly = aggregate_units(real_rows(con, "source_id='narxstat'", "weekly"))
        monthly = aggregate_units(real_rows(con, "source_id like 'siat:%'", "monthly"))
        stores = real_rows(con, "source_id like 'korzinka%'", "snapshot")
    weights = basket_weights(monthly)  # shares over the full official basket
    weekly = weekly[weekly["canonical_product_id"].isin(PRODUCTS) & (weekly["date"] >= WEEKLY_FROM)].copy()
    monthly = monthly[monthly["canonical_product_id"].isin(PRODUCTS) & (monthly["date"] >= MONTHLY_FROM)].copy()

    weekly = add_history(weekly, ["region", "canonical_product_id"])
    monthly["price_lag"] = (monthly.sort_values("date")
                            .groupby(["region", "canonical_product_id"])["current_price"].shift(1))
    monthly["min_price_30d"] = np.nan  # one observation a month: a 30-day minimum is undefined
    stores["price_lag"] = np.nan
    stores["min_price_30d"] = np.nan   # one observation date: no history

    for name, df in [("A_weekly_real.csv", weekly), ("A_monthly_real.csv", monthly), ("A_stores_real.csv", stores)]:
        full = enrich(df.copy(), daily, monthly_usd, ext, weights)
        full = full.sort_values(["canonical_product_id", "region", "date"])[COLUMNS]
        full.to_csv(OUT / name, index=False, encoding="utf-8", float_format="%.6g")
        print(f"{name:28s} rows={len(full):7d}  {full['date'].min()} .. {full['date'].max()}")

    syn, events = synthetic(weekly)
    syn = add_history(syn, ["region", "canonical_product_id", "merchant_id"])
    syn = enrich(syn, daily, monthly_usd, ext, weights)
    syn = syn.sort_values(["canonical_product_id", "region", "merchant_id", "date"])
    syn = syn[COLUMNS + ["label", "event_id", "promo_start_date"]]
    syn.to_csv(OUT / "B_merchant_daily_synthetic.csv.gz", index=False, encoding="utf-8", float_format="%.8g",
               compression={"method": "gzip", "mtime": 0})
    events.to_csv(OUT / "B_events_synthetic.csv", index=False, encoding="utf-8")
    print(f"{'B_merchant_daily_synthetic':28s} rows={len(syn):7d}  {syn['date'].min()} .. {syn['date'].max()}")
    print(events["label"].value_counts().to_string())
    print(f"daily FX days available: {len(daily)}")


if __name__ == "__main__":
    main()
