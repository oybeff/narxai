"""Time frames for the animated region maps (overview and inspector panel).

Each frame uses the same measure the static map already shows, so the last frame equals today's map:
- overview: 12-month change of the fixed-basket index per region, at every month (SIAT, monthly);
- inspector: highest score per region over the 4 weeks up to each week (NarxStat, weekly).
Monthly and weekly frames are never mixed. A score ranks what to check first; it is not a finding.
"""
from __future__ import annotations

from fastapi import APIRouter, Query

from backend.app.core.respcache import cached

router = APIRouter(prefix="/api/maps", tags=["maps"])


@router.get("/index")
@cached
def index_frames(frames: int = Query(24, ge=2, le=60), window: int = Query(12, ge=1, le=24)):
    # imported here: main.py imports this router while it is still loading
    from backend.app.main import NATIONAL_REGION, current_basket, panel, region_wide
    from ml.index import basket_index

    periods: list[str] | None = None
    out = []
    for reg in sorted(set(panel()["region"])):
        idx = basket_index(region_wide(reg), current_basket()[0]).reset_index(drop=True)
        if len(idx) <= window:
            continue
        chg = (idx["index"] / idx["index"].shift(window) - 1) * 100
        tail = idx.assign(chg=chg).dropna(subset=["chg"]).tail(frames)
        p = [t.strftime("%Y-%m") for t in tail["period"]]
        periods = p if periods is None or len(p) > len(periods) else periods
        out.append({"region": reg, "national": reg == NATIONAL_REGION,
                    "values": dict(zip(p, [round(float(v), 2) for v in tail["chg"]]))})
    periods = periods or []
    return {"frames": periods, "window_months": window, "measure": "change_pct",
            "regions": [{**r, "values": [r["values"].get(f) for f in periods]} for r in out],
            "source": "SIAT, средние цены на дехканских рынках", "frequency": "ежемесячно"}


@router.get("/risk")
@cached
def risk_frames(weeks: int = Query(26, ge=4, le=104)):
    from backend.app.api.priceguard import table

    w = table("weekly")
    per_week = w.groupby(["region", "date"])["risk_score"].max().unstack("region").sort_index()
    rolling = per_week.rolling(4, min_periods=1).max().tail(weeks)
    return {"frames": list(rolling.index), "measure": "risk_score_max_4w",
            "regions": [{"region": r, "values": [None if v != v else round(float(v), 1) for v in rolling[r]]}
                        for r in rolling.columns],
            "source": "NarxStat (narx.stat.uz)", "frequency": "еженедельно",
            "disclaimer": "Балл показывает, что проверить в первую очередь. Это не вероятность и не вывод о нарушении."}
