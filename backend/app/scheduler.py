"""Automatic import (ТЗ P0: "1 работающий автоматический импорт").

A background thread inside the API:
  * on start, and then every AUTO_IMPORT_HOURS (default 24 h), re-downloads SIAT prices
    (14 regions + republic), CPI and the latest CBU USD rates;
  * every run is written to `import_log` (status, rows, errors) — visible in /api/sources;
  * if SIAT published a NEW month, the forecast models are retrained and the API caches reset,
    so the dashboard shows the new data without a manual restart;
  * if a source is down, the last saved copy in data/raw keeps the service working (offline mode).

Manual trigger: POST /api/import/run   Status: GET /api/import/status
"""
from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timezone

from backend.app.core import db

INTERVAL_H = float(os.getenv("AUTO_IMPORT_HOURS", "24"))
ENABLED = os.getenv("AUTO_IMPORT", "1") == "1"

_lock = threading.Lock()
STATUS: dict = {"enabled": ENABLED, "interval_hours": INTERVAL_H, "running": False, "last_run": None,
                "last_result": None, "next_run": None}


def _last_observation(con) -> str | None:
    r = con.execute("SELECT MAX(observed_at) FROM prices WHERE source_id LIKE 'siat:%'").fetchone()
    return r[0] if r else None


def _hours_since_last_ok(con) -> float | None:
    r = con.execute("SELECT MAX(finished_at) FROM import_log WHERE source_id LIKE 'siat:%' AND status='ok'").fetchone()
    if not r or not r[0]:
        return None
    return (datetime.now(timezone.utc) - datetime.fromisoformat(r[0])).total_seconds() / 3600


def run_import(reason: str = "manual") -> dict:
    """One full refresh. Safe to call from a thread; concurrent calls are skipped."""
    if not _lock.acquire(blocking=False):
        return {"status": "already_running"}
    STATUS["running"] = True
    t0 = time.time()
    try:
        from backend.app import ingest
        from backend.app.collectors import cbu

        with db.session() as con:
            before = _last_observation(con)
            ingest.import_siat(con)
            ingest.import_narxstat(con, offline=False)  # weekly official prices (own source/frequency)
            ingest.import_stores(con)
            # factors: CPI from SIAT, USD incrementally (last 13 months) from CBU
            started = datetime.now(timezone.utc).isoformat()
            try:
                usd = cbu.fetch_month_rates(datetime.now().year - 1)
                for r in usd:
                    con.execute("INSERT INTO factors(period, usd_uzs) VALUES(?,?) "
                                "ON CONFLICT(period) DO UPDATE SET usd_uzs=excluded.usd_uzs", (r["period"], r["usd_uzs"]))
                ingest._log(con, "cbu:usd", started, "ok", len(usd), "auto incremental")
            except Exception as e:
                ingest._log(con, "cbu:usd", started, "error", 0, str(e))
            try:
                from backend.app.collectors import siat
                from backend.app.core.config import RAW_DIR

                for r in siat.fetch_cpi(RAW_DIR):
                    con.execute("INSERT INTO factors(period, cpi_mom) VALUES(?,?) "
                                "ON CONFLICT(period) DO UPDATE SET cpi_mom=excluded.cpi_mom", (r["period"], r["cpi_mom"]))
            except Exception:
                pass
            after = _last_observation(con)
            errors = con.execute("SELECT COUNT(*) FROM import_log WHERE status='error' AND started_at >= ?",
                                 (datetime.fromtimestamp(t0, timezone.utc).isoformat(),)).fetchone()[0]
        new_month = bool(after and after != before)
        retrained = False
        if new_month:
            from ml import train

            import sys
            argv, sys.argv = sys.argv, ["train", "--fast"]
            try:
                train.main()
                retrained = True
            finally:
                sys.argv = argv
        _reset_api_caches()
        from backend.app.signals_store import rebuild_signals

        with db.session() as con:  # signal cards (/api/signals, export) follow the new data
            rebuilt = rebuild_signals(con)
        res = {"status": "ok" if not errors else "partial", "reason": reason, "errors": errors,
               "last_observation_before": before, "last_observation_after": after,
               "new_month": new_month, "retrained": retrained, "signals": rebuilt, "seconds": round(time.time() - t0, 1)}
    except Exception as e:
        res = {"status": "error", "reason": reason, "error": f"{type(e).__name__}: {e}"}
    finally:
        STATUS["running"] = False
        _lock.release()
    STATUS["last_run"] = datetime.now(timezone.utc).isoformat()
    STATUS["last_result"] = res
    return res


def _reset_api_caches() -> None:
    from backend.app import main

    for fn in (main.panel, main.fac, main.products, main.region_wide, main.region_fits, main.sku_daily):
        fn.cache_clear()
    from backend.app.api import weekly
    from backend.app.core import respcache

    weekly._cache.clear()
    respcache.clear()


def _loop() -> None:
    time.sleep(60)  # let the API finish warming up first
    while True:
        try:
            with db.session() as con:
                since = _hours_since_last_ok(con)
            if since is None or since >= INTERVAL_H:
                run_import("scheduled")
        except Exception as e:
            STATUS["last_result"] = {"status": "error", "error": f"{type(e).__name__}: {e}"}
        STATUS["next_run"] = datetime.fromtimestamp(time.time() + 1800, timezone.utc).isoformat()
        time.sleep(1800)  # check every 30 min


def start() -> None:
    if ENABLED:
        threading.Thread(target=_loop, daemon=True, name="auto-import").start()
