"""NarxStat weekly prices + official basket (live). Contract: docs/DATA.md "Weekly API (NarxStat)"."""
from __future__ import annotations

import threading
import time

import pandas as pd
from fastapi import APIRouter, HTTPException, Query

from backend.app.collectors import narxstat
from backend.app.core import db
from ml import weekly as wk
from ml.series import weekly_panel

router = APIRouter(prefix="/api", tags=["weekly"])
DISCLAIMER = "Сигнал требует проверки специалистом и не является выводом о нарушении закона."
_cache: dict = {}
_lock = threading.Lock()


def _main():
    from backend.app import main
    return main


def _weekly() -> pd.DataFrame:
    with _lock:
        c = _cache.get("w")
        if c is None or time.time() - c[1] > 3600:
            with db.session() as con:
                c = (weekly_panel(con), time.time())
            _cache["w"] = c
        return c[0]


def _names() -> dict[str, str]:
    pr = _main().products()
    return dict(zip(pr["product_id"], pr["name_ru"]))


@router.get("/basket")
def basket():
    """Official NarxStat basket used by the index (live request, cached; built-in copy as fallback)."""
    b, meta = narxstat.current_basket()
    names = _names()
    return {**meta, "items": [{"product_id": k, "name": names.get(k, k), "qty_month": v} for k, v in b.items()]}


@router.get("/weekly/latest")
def weekly_latest(region: str = narxstat.NATIONAL):
    w = _weekly()
    if w.empty:
        return {"status": "no_data", "items": []}
    return _main()._clean({"source": "NarxStat (narx.stat.uz), средние недельные цены", "frequency": "weekly",
                           "region": region, "items": wk.weekly_latest(w, _names(), region)})


@router.get("/weekly/prices")
def weekly_prices(product_id: str, region: str = narxstat.NATIONAL, last_n: int = Query(156, ge=8, le=320)):
    _main()._check_product(product_id)
    rows = wk.weekly_series(_weekly(), product_id, region, last_n)
    if not rows:
        raise HTTPException(404, f"no weekly series for {product_id} in {region}")
    return _main()._clean({"product_id": product_id, "name": _names().get(product_id, product_id), "region": region,
                           "source": "NarxStat (narx.stat.uz)", "frequency": "weekly",
                           "note": "Недельные цены не смешиваются с месячными SIAT: это отдельный ряд.",
                           "series": rows})


@router.get("/weekly/anomalies")
def weekly_anomalies(weeks: int = Query(8, ge=1, le=52), region: str | None = None,
                     threshold: float = Query(3.5, ge=2, le=10)):
    key = ("anom", weeks, region, threshold)
    hit = _cache.get(key)
    if hit and time.time() - hit[1] < 3600:
        sig = hit[0]
    else:
        sig = wk.weekly_jumps(_weekly(), _names(), threshold, weeks, region)
        _cache[key] = (sig, time.time())
    return _main()._clean({"source": "NarxStat weekly", "frequency": "weekly", "weeks": weeks, "threshold_z": threshold,
                           "count": len(sig), "signals": sig, "disclaimer": DISCLAIMER})
