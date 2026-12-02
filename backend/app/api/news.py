"""News endpoints. News are hypotheses for a specialist, never proof of a cause."""
from __future__ import annotations

import json

from fastapi import APIRouter, Query

from backend.app.core import db
from ml import news as nw

router = APIRouter(prefix="/api/news", tags=["news"])

DISCLAIMER = ("Новости — гипотезы для проверки, а не доказанная причина роста цены. "
              "Совпадение по времени не доказывает причинную связь.")


@router.get("")
def list_news(product_id: str | None = None, date_from: str | None = None, date_to: str | None = None,
              relevant_only: bool = True, limit: int = Query(50, le=500)):
    sql, args = "SELECT * FROM news WHERE 1=1", []
    if relevant_only:
        sql += " AND relevant=1"
    if date_from:
        sql += " AND published_at >= ?"
        args.append(date_from)
    if date_to:
        sql += " AND published_at <= ?"
        args.append(date_to)
    sql += " ORDER BY published_at DESC LIMIT ?"
    args.append(limit * 5 if product_id else limit)
    with db.session() as con:
        try:
            rows = [dict(r) for r in con.execute(sql, args).fetchall()]
        except Exception:
            return {"status": "unavailable", "reason": "новости не собраны: python -m ml.news", "items": []}
    for r in rows:
        r["products"] = json.loads(r["products"] or "[]")
    if product_id:
        rows = [r for r in rows if product_id in r["products"] or r["scope"] == "macro"][:limit]
    return {"status": "ok", "count": len(rows), "disclaimer": DISCLAIMER, "items": rows}


@router.get("/for-signal")
def news_for_signal(product_id: str, period: str, region: str | None = None, direction: str = "up"):
    """Hypotheses for a signal: product news + macro news around the month of the move (period = YYYY-MM)."""
    with db.session() as con:
        items = nw.for_signal(con, product_id, period, direction=direction)
    return {"product_id": product_id, "period": period[:7], "region": region,
            "window": "за 75 дней до начала месяца и до 31 дня после", "direction": direction, "disclaimer": DISCLAIMER,
            "count": len(items), "items": items,
            "no_news_note": None if items else
            "В новостях не найдено объяснения. Если рост не объясняется и факторами, это усиливает сигнал для проверки."}


@router.get("/stats")
def news_stats():
    with db.session() as con:
        try:
            r = con.execute("""SELECT COUNT(*) n, SUM(relevant) rel, MIN(published_at) mn, MAX(published_at) mx,
                                      SUM(engine NOT IN ('keywords','manual')) llm FROM news""").fetchone()
            by_src = [dict(x) for x in con.execute(
                "SELECT origin, COUNT(*) n FROM news GROUP BY origin ORDER BY n DESC").fetchall()]
        except Exception:
            return {"status": "unavailable"}
    return {"status": "ok", "total": r["n"], "relevant": r["rel"], "from": r["mn"], "to": r["mx"],
            "classified_by_llm": r["llm"], "by_origin": by_src}
