"""Automatic import status and manual trigger."""
from __future__ import annotations

import threading

from fastapi import APIRouter

from backend.app import scheduler
from backend.app.core import db

router = APIRouter(prefix="/api/import", tags=["import"])


@router.get("/status")
def import_status():
    with db.session() as con:
        log = [dict(r) for r in con.execute(
            "SELECT source_id, started_at, finished_at, status, rows, message FROM import_log "
            "ORDER BY id DESC LIMIT 20").fetchall()]
    return {**scheduler.STATUS, "recent_log": log}


@router.post("/run")
def import_run():
    """Start a refresh in the background (SIAT + CPI + CBU); poll /api/import/status."""
    if scheduler.STATUS["running"]:
        return {"status": "already_running"}
    threading.Thread(target=scheduler.run_import, args=("manual",), daemon=True).start()
    return {"status": "started"}
