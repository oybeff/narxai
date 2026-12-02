"""Import pipeline: SIAT (real) + CBU factors (real) + demo stores (synthetic, flagged) -> SQLite.

Run:  python -m backend.app.ingest            # full import
      python -m backend.app.ingest --offline  # only from cached data/raw
"""
from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone

from backend.app.collectors import cbu, demo_stores, narxstat, siat
from backend.app.core import db
from backend.app.core.config import NATIONAL_REGION, PROCESSED_DIR, RAW_DIR
from backend.app.signals_store import rebuild_signals
from ml import matching


def _log(con, source_id: str, started: str, status: str, rows: int, msg: str = "") -> None:
    con.execute(
        "INSERT INTO import_log(source_id, started_at, finished_at, status, rows, message) VALUES (?,?,?,?,?,?)",
        (source_id, started, datetime.now(timezone.utc).isoformat(), status, rows, msg[:500]),
    )


def import_siat(con) -> None:
    for ds_id, region in siat.REGION_DATASETS.items():
        started = datetime.now(timezone.utc).isoformat()
        try:
            ds = siat.fetch_dataset(ds_id, RAW_DIR)
            recs = siat.dataset_to_records(ds_id, ds, region)
            for r in recs:
                r["canonical_id"] = r["product_id"]
                r["match_score"] = 100.0
            n = db.upsert_prices(con, recs)
            _log(con, f"siat:{ds_id}", started, "ok", n, region)
            print(f"  siat:{ds_id:<5} {region:<28} rows={n}")
        except Exception as e:
            _log(con, f"siat:{ds_id}", started, "error", 0, str(e))
            print(f"  siat:{ds_id} ERROR {e}")


def import_factors(con, offline: bool) -> None:
    started = datetime.now(timezone.utc).isoformat()
    cache = RAW_DIR / "cbu_usd_monthly.json"
    try:
        if offline and cache.exists():
            usd = json.loads(cache.read_text(encoding="utf-8"))
        else:
            usd = cbu.fetch_month_rates(2013)
            cache.write_text(json.dumps(usd), encoding="utf-8")
        for r in usd:
            con.execute("INSERT INTO factors(period, usd_uzs) VALUES(?,?) "
                        "ON CONFLICT(period) DO UPDATE SET usd_uzs=excluded.usd_uzs", (r["period"], r["usd_uzs"]))
        _log(con, "cbu:usd", started, "ok", len(usd))
        print(f"  cbu:usd rows={len(usd)}")
    except Exception as e:
        _log(con, "cbu:usd", started, "error", 0, str(e))
        print(f"  cbu:usd ERROR {e}")
    started = datetime.now(timezone.utc).isoformat()
    try:
        cpi = siat.fetch_cpi(RAW_DIR)
        for r in cpi:
            con.execute("INSERT INTO factors(period, cpi_mom) VALUES(?,?) "
                        "ON CONFLICT(period) DO UPDATE SET cpi_mom=excluded.cpi_mom", (r["period"], r["cpi_mom"]))
        _log(con, f"siat:{siat.CPI_MONTHLY_DATASET}", started, "ok", len(cpi), "CPI m/m")
        print(f"  siat:cpi rows={len(cpi)}")
    except Exception as e:
        _log(con, f"siat:{siat.CPI_MONTHLY_DATASET}", started, "error", 0, str(e))


def import_narxstat(con, offline: bool) -> None:
    """Weekly official prices (narx.stat.uz), own source + frequency; raw answer cached for --offline."""
    started = datetime.now(timezone.utc).isoformat()
    cache = RAW_DIR / "narxstat_dataset.json"
    try:
        if offline and cache.exists():
            rows = narxstat.rows_from_dataset(json.loads(cache.read_text(encoding="utf-8")))
        else:
            d = narxstat.fetch_dataset()
            cache.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            rows = narxstat.rows_from_dataset(d)
        con.execute("DELETE FROM prices WHERE source_id='narxstat'")
        n = db.upsert_prices(con, rows)
        _log(con, "narxstat", started, "ok", n, "weekly prices, narx.stat.uz")
        print(f"  narxstat rows={n} (weekly)")
    except Exception as e:
        _log(con, "narxstat", started, "error", 0, str(e))
        print(f"  narxstat ERROR {e}")


def import_stores(con) -> None:
    """Real store snapshots collected by hand (data/stores/*.csv, J3). The canonical product is set by
    OUR matcher (match -> canonical_id, review -> kept for a human), not taken from the file."""
    import pandas as pd
    files = sorted((RAW_DIR.parent / "stores").glob("*.csv"))
    if not files:
        return
    started = datetime.now(timezone.utc).isoformat()
    canon = matching.build_canon(canonical_products(con))
    rows = []
    for f in files:
        df = pd.read_csv(f)
        for r in df.to_dict("records"):
            r = {k: (None if isinstance(v, float) and v != v else v) for k, v in r.items()}
            m = matching.match(r["name_ru"] or r["name_raw"], canon)
            r["canonical_id"] = m.canonical_id if m.status in ("match", "review") else None
            r["match_score"] = m.score
            r["is_demo"] = 0
            rows.append(r)
    con.execute("DELETE FROM prices WHERE frequency='snapshot' AND is_demo=0 AND source_id NOT LIKE 'siat:%'")
    n = db.upsert_prices(con, rows)
    _log(con, "stores:snapshot", started, "ok", n, f"{len(files)} file(s), real store snapshots")
    print(f"  stores rows={n} from {len(files)} file(s) (real, one date each)")


def canonical_products(con) -> list[dict]:
    df = db.read_df(con, "SELECT DISTINCT canonical_id, name_ru, name_uz, unit FROM prices "
                         "WHERE source_id LIKE 'siat:%' AND region=?", (NATIONAL_REGION,))
    return df.to_dict("records")


def import_demo(con) -> None:
    started = datetime.now(timezone.utc).isoformat()
    last = db.read_df(con, """
        SELECT canonical_id, price_uzs FROM prices p
        WHERE region='г. Ташкент' AND source_id LIKE 'siat:%'
          AND observed_at = (SELECT MAX(observed_at) FROM prices q
                             WHERE q.canonical_id=p.canonical_id AND q.region=p.region AND q.source_id=p.source_id)
    """)
    rows = demo_stores.generate(dict(zip(last.canonical_id, last.price_uzs)), date.today(),
                                PROCESSED_DIR / "demo_truth.json")
    canon = matching.build_canon(canonical_products(con))
    cache: dict[str, matching.MatchResult] = {}
    for r in rows:
        m = cache.setdefault(r["name_raw"], matching.match(r["name_raw"], canon))
        r["canonical_id"] = m.canonical_id if m.status == "match" else None
        r["match_score"] = m.score
    con.execute("DELETE FROM prices WHERE source_id='demo:stores'")
    n = db.upsert_prices(con, rows)
    matched = sum(1 for m in cache.values() if m.status == "match")
    _log(con, "demo:stores", started, "ok", n, f"SYNTHETIC; matched {matched}/{len(cache)} names")
    print(f"  demo:stores rows={n} (SYNTHETIC) matched names {matched}/{len(cache)}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="use cached raw files only")
    ap.add_argument("--no-demo", action="store_true", help="skip synthetic store data")
    a = ap.parse_args()
    with db.session() as con:
        print("SIAT prices:")
        import_siat(con)
        print("Factors:")
        import_factors(con, a.offline)
        print("NarxStat weekly:")
        import_narxstat(con, a.offline)
        print("Real store snapshots:")
        import_stores(con)
        if not a.no_demo:
            print("Demo stores:")
            import_demo(con)
        print("Signals:")
        print(f"  rebuilt {rebuild_signals(con)} rows")
    print("done")


if __name__ == "__main__":
    main()
