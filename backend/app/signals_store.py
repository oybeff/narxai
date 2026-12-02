"""Pre-computed signal cards (H1): stable `id`, fast `GET /api/signals`.

`/api/anomalies` recomputes anomalies on the fly (~1 s per region). This module reruns the
SAME detector logic (ml.anomalies, ml.factors, ml.promo — unchanged) across all regions and
24 months, plus the promo checks, and stores one row per signal episode in the `signals`
table, so cards, export and the news module can look up a signal by a stable id.

Call `rebuild_signals(con)` at the end of ingest, or via `POST /api/signals/rebuild`.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone

import pandas as pd

from backend.app.core import db
from backend.app.core.config import MAD_Z_THRESHOLD, NATIONAL_REGION, UNEXPLAINED_Z_THRESHOLD
from ml import anomalies as an
from ml import factors as fx
from ml import promo as pr
from ml.series import factors as load_factors
from ml.series import monthly_panel, wide

SCHEMA = """
CREATE TABLE IF NOT EXISTS signals (
    id             TEXT PRIMARY KEY,
    type           TEXT NOT NULL,
    product_id     TEXT NOT NULL,
    region         TEXT,
    period         TEXT NOT NULL,
    z              REAL,
    severity       TEXT NOT NULL,
    months_flagged INTEGER NOT NULL,
    first_flagged  TEXT NOT NULL,
    facts_json     TEXT NOT NULL,
    created_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_signals_region_type ON signals(region, type);
CREATE INDEX IF NOT EXISTS ix_signals_product ON signals(product_id);
"""

MONTHS_BACK = 24


def signal_id(type_: str, product_id: str, region: str | None, period: str) -> str:
    """Stable id: same (type, product_id, region, period) -> same id across rebuilds."""
    return hashlib.sha1(f"{type_}|{product_id}|{region or ''}|{period}".encode("utf-8")).hexdigest()


def _severity_from_z(z: float | None) -> str:
    return "high" if z is not None and abs(z) >= 6 else "medium"


def _collapse_episodes(rows: list[dict]) -> list[dict]:
    """One card per (type, product_id, region): keep the latest month, count flagged months.

    Mirrors the episode logic in backend.app.main.get_anomalies exactly (not duplicated there).
    """
    episodes: dict[tuple, dict] = {}
    for s in sorted(rows, key=lambda x: x["period"]):
        k = (s["type"], s["product_id"], s.get("region"))
        prev = episodes.get(k)
        s = dict(s)
        s["months_flagged"] = (prev["months_flagged"] + 1) if prev else 1
        s["first_flagged"] = prev["first_flagged"] if prev else s["period"]
        episodes[k] = s
    return list(episodes.values())


def _product_names(panel: pd.DataFrame) -> dict[str, str]:
    nat = panel[panel["region"] == NATIONAL_REGION]
    src = nat if not nat.empty else panel
    return src.drop_duplicates("product_id").set_index("product_id")["name_ru"].to_dict()


def _price_signals(panel: pd.DataFrame, fac: pd.DataFrame, names: dict[str, str]) -> list[dict]:
    """unexplained + price_jump + regional_outlier, all SIAT regions, last MONTHS_BACK months."""
    since = panel["period"].max() - pd.DateOffset(months=MONTHS_BACK - 1)
    out: list[dict] = []
    for region in sorted(set(panel["region"])):
        pw = wide(panel[panel["region"] == region])
        rows: list[dict] = []
        for pid, fr in fx.fit_region(pw, fac).items():
            for s in fx.unexplained_signals(fr, UNEXPLAINED_Z_THRESHOLD, since):
                rows.append({"type": "unexplained", "product_id": pid, "region": region, **s})
        for s in an.price_jumps(pw, MAD_Z_THRESHOLD, since):
            rows.append({**s, "region": region})
        if region == NATIONAL_REGION:
            rows += an.regional_outliers(panel, MAD_Z_THRESHOLD, since, NATIONAL_REGION)
        out += _collapse_episodes(rows)
    for s in out:
        s["name"] = names.get(s["product_id"], s["product_id"])
        s["source"] = "SIAT monthly"
    return out


def _promo_signals(con: sqlite3.Connection, names: dict[str, str]) -> list[dict]:
    """promo_check + store_spike, from daily SKU data (synthetic demo stores)."""
    daily = db.read_df(con, "SELECT * FROM prices WHERE frequency='daily'")
    if daily.empty:
        return []
    out: list[dict] = []
    for (store, cid), g in daily.groupby(["store", "canonical_id"]):
        if cid is None:
            continue
        for c in pr.analyze_promos(g):
            sev = {"fake": "high", "suspicious": "medium", "ok": "low"}[c["verdict"]]
            out.append({"type": "promo_check", "product_id": cid, "region": store,
                        "period": c["promo_start"][:7], "severity": sev, **c})
    for s in pr.store_spikes(daily):
        out.append({"type": "store_spike", "product_id": s["canonical_id"], "region": s["store"],
                    "period": s["date"][:7], "severity": "medium", **s})
    for s in out:
        s["name"] = names.get(s["product_id"], s["product_id"])
        s["source"] = "demo:stores (synthetic)"
        s["is_demo"] = True
    return out


def rebuild_signals(con: sqlite3.Connection) -> int:
    """Recompute every signal card and replace the table contents. Returns the row count."""
    con.executescript(SCHEMA)
    panel = monthly_panel(con)
    rows: list[dict] = []
    if not panel.empty:
        names = _product_names(panel)
        rows += _price_signals(panel, load_factors(con), names)
        rows += _promo_signals(con, names)
    now = datetime.now(timezone.utc).isoformat()
    data = []
    for s in rows:
        z = s.get("z")
        sid = signal_id(s["type"], s["product_id"], s.get("region"), s["period"])
        data.append((
            sid, s["type"], s["product_id"], s.get("region"), s["period"], z,
            s.get("severity") or _severity_from_z(z), int(s.get("months_flagged", 1)),
            s.get("first_flagged", s["period"]), json.dumps(s, ensure_ascii=False), now,
        ))
    con.execute("DELETE FROM signals")
    con.executemany(
        "INSERT INTO signals(id, type, product_id, region, period, z, severity, months_flagged, "
        "first_flagged, facts_json, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)", data,
    )
    con.commit()
    return len(data)


if __name__ == "__main__":
    with db.session() as _con:
        n = rebuild_signals(_con)
    print(f"signals rebuilt: {n}")
