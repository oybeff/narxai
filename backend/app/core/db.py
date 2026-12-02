"""SQLite storage. One table per contract entity; no ORM to keep it hackathon-simple."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from typing import Iterable, Iterator

import pandas as pd

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS prices (
    source_id   TEXT NOT NULL,
    source_url  TEXT,
    collected_at TEXT,
    product_id  TEXT NOT NULL,
    name_raw    TEXT,
    name_ru     TEXT,
    name_uz     TEXT,
    brand       TEXT,
    variant     TEXT,
    pack_qty    REAL,
    unit        TEXT,
    unit_text   TEXT,
    region      TEXT NOT NULL,
    store       TEXT,
    canonical_id TEXT,              -- matched SIAT product (set by ml.matching)
    match_score REAL,
    observed_at TEXT NOT NULL,      -- YYYY-MM-DD
    frequency   TEXT NOT NULL,      -- daily | weekly | monthly | snapshot
    price_uzs   REAL NOT NULL,
    regular_price_uzs REAL,         -- crossed-out "old" price shown during a promo
    price_type  TEXT NOT NULL,      -- aggregate | sku_regular | sku_promo
    in_stock    INTEGER,
    is_demo     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (source_id, product_id, region, store, observed_at, price_type)
);
CREATE INDEX IF NOT EXISTS ix_prices_series ON prices(product_id, region, observed_at);

CREATE TABLE IF NOT EXISTS factors (
    period   TEXT PRIMARY KEY,      -- YYYY-MM-01
    usd_uzs  REAL,
    cpi_mom  REAL                   -- CPI, % to previous month (100 = no change)
);

CREATE TABLE IF NOT EXISTS import_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id   TEXT,
    started_at  TEXT,
    finished_at TEXT,
    status      TEXT,               -- ok | error | cached
    rows        INTEGER,
    message     TEXT
);

CREATE TABLE IF NOT EXISTS llm_cache (
    key        TEXT PRIMARY KEY,
    model      TEXT,
    created_at TEXT,
    text       TEXT
);
"""


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


@contextmanager
def session() -> Iterator[sqlite3.Connection]:
    con = connect()
    try:
        yield con
        con.commit()
    finally:
        con.close()


PRICE_COLS = [
    "source_id", "source_url", "collected_at", "product_id", "name_raw", "name_ru", "name_uz",
    "brand", "variant", "pack_qty", "unit", "unit_text", "region", "store", "canonical_id",
    "match_score", "observed_at", "frequency", "price_uzs", "regular_price_uzs", "price_type",
    "in_stock", "is_demo",
]


def upsert_prices(con: sqlite3.Connection, rows: Iterable[dict]) -> int:
    """Insert or replace (dedup by primary key). Missing contract fields become NULL."""
    data = [tuple(r.get(c) if c != "store" else (r.get("store") or "") for c in PRICE_COLS) for r in rows]
    placeholders = ",".join("?" * len(PRICE_COLS))
    con.executemany(
        f"INSERT OR REPLACE INTO prices ({','.join(PRICE_COLS)}) VALUES ({placeholders})", data
    )
    return len(data)


def read_df(con: sqlite3.Connection, sql: str, params: tuple | dict = ()) -> pd.DataFrame:
    return pd.read_sql_query(sql, con, params=params)
