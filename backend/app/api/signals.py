"""Signal cards (H1) + export (H2): fast reads from the pre-computed `signals` table.

`/api/anomalies` keeps working unchanged (frontend depends on it) and recomputes on the fly.
This router serves the same signals with a stable id, from a table built by
`backend.app.signals_store.rebuild_signals` (called at the end of ingest, or on demand here).
"""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from html import escape

from fastapi import APIRouter, HTTPException, Query, Response

from backend.app.core import db
from backend.app.core.config import NATIONAL_REGION
from backend.app.signals_store import rebuild_signals
from ml import explain as ex
from ml import factors as fx

router = APIRouter(prefix="/api/signals", tags=["signals"])

DISCLAIMER = "Сигнал требует проверки специалистом и не является выводом о нарушении закона."

# Signals built on SIAT monthly aggregates. Store signals (promo_check, store_spike) come from
# DAILY store prices: for them the monthly series and its factor model are a different frequency
# and a different price type, and the ТЗ forbids mixing them in one card.
MONTHLY_TYPES = {"unexplained", "price_jump", "regional_outlier"}
TYPE_LABELS = {
    "unexplained": "Рост без объясняющих факторов",
    "price_jump": "Резкое изменение против истории",
    "regional_outlier": "Регион дороже своей обычной нормы",
    "promo_check": "Проверка акции: скидка от минимальной цены за 30 дней",
    "store_spike": "Скачок цены в одном магазине",
}
UNIT_LABELS = {"kg": "сум/кг", "l": "сум/л", "pcs": "сум/10 шт"}
VERDICTS_RU = {"fake": "фиктивная скидка", "suspicious": "сомнительная скидка",
               "ok": "признаков фиктивной скидки нет"}
DEMO_NOTE = ("СИНТЕТИЧЕСКИЕ ДАННЫЕ. Цены магазинов сгенерированы для демонстрации детектора акций, "
             "это не наблюдения реального рынка.")
DAILY_NOTE = ("История цены и факторный разбор здесь не показаны: сигнал построен на ДНЕВНЫХ ценах "
              "магазина, а ряд SIAT — месячные средние цены рынков. Ряды разной частоты и разного "
              "типа цены не смешиваются.")


def _row_out(r) -> dict:
    facts = json.loads(r["facts_json"])
    facts.pop("months_flagged", None)
    facts.pop("first_flagged", None)
    return {"id": r["id"], "type": r["type"], "product_id": r["product_id"], "region": r["region"],
            "period": r["period"], "z": r["z"], "severity": r["severity"],
            "months_flagged": r["months_flagged"], "first_flagged": r["first_flagged"], **facts}


@router.get("")
def list_signals(region: str | None = None, type: str | None = Query(None, alias="type"),
                 months: int = Query(24, ge=1, le=60)):
    sql, args = "SELECT * FROM signals WHERE 1=1", []
    if region:
        sql += " AND region=?"
        args.append(region)
    if type:
        types = type.split(",")
        sql += f" AND type IN ({','.join('?' * len(types))})"
        args += types
    sql += " ORDER BY period DESC"
    with db.session() as con:
        try:
            rows = con.execute(sql, args).fetchall()
        except Exception:
            return {"status": "unavailable", "reason": "сигналы не собраны: POST /api/signals/rebuild",
                    "count": 0, "signals": []}
    cutoff = _months_ago(months)
    out = [_row_out(r) for r in rows if r["period"] >= cutoff]
    return {"status": "ok", "disclaimer": DISCLAIMER, "count": len(out), "signals": out}


def _months_ago(months: int) -> str:
    today = datetime.now(timezone.utc)
    y, m = today.year, today.month - (months - 1)
    while m <= 0:
        m += 12
        y -= 1
    return f"{y:04d}-{m:02d}"


def _detail(signal_id: str, con) -> dict:
    """Signal card (+ 36-month price history and 12-month factor decomposition for SIAT monthly
    signals only). Shared by the detail and export endpoints so they never drift apart."""
    row = con.execute("SELECT * FROM signals WHERE id=?", (signal_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "signal not found")
    out = _row_out(row)
    from backend.app.main import panel, products, region_fits, region_wide  # lazy: main.py imports this

    unit = products().set_index("product_id")["unit"].get(out["product_id"])
    card = {"signal": out, "unit_label": UNIT_LABELS.get(unit, "сум"),
            "price_history": [], "factor_decomposition": None, "history_region": None,
            "demo_note": DEMO_NOTE if out.get("is_demo") else None,
            "frequency_note": None if out["type"] in MONTHLY_TYPES else DAILY_NOTE}
    if out["type"] not in MONTHLY_TYPES:
        return card  # daily store data: never shown next to the monthly SIAT series
    p = panel()
    hist_region = out["region"] if out.get("region") in set(p["region"]) else NATIONAL_REGION
    series = region_wide(hist_region).get(out["product_id"])
    card["history_region"] = hist_region
    card["price_history"] = [{"period": t.strftime("%Y-%m"), "price": round(float(v), 1)}
                             for t, v in series.dropna().tail(36).items()] if series is not None else []
    fr = region_fits(hist_region).get(out["product_id"])
    card["factor_decomposition"] = fx.decompose(fr, 12) if fr is not None else None
    return card


@router.get("/{signal_id}")
def get_signal(signal_id: str):
    with db.session() as con:
        c = _detail(signal_id, con)
    return {**c["signal"], "disclaimer": DISCLAIMER, "type_label": TYPE_LABELS.get(c["signal"]["type"]),
            "unit_label": c["unit_label"], "demo_note": c["demo_note"],
            "frequency_note": c["frequency_note"], "history_region": c["history_region"],
            "price_history": c["price_history"], "factor_decomposition": c["factor_decomposition"]}


@router.post("/rebuild")
def post_rebuild():
    with db.session() as con:
        n = rebuild_signals(con)
    return {"status": "ok", "count": n, "rebuilt_at": datetime.now(timezone.utc).isoformat()}


# ---------------------------------------------------------------------- H2: export
def _export_csv(c: dict) -> Response:
    out, history = c["signal"], c["price_history"]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["поле", "значение"])
    w.writerow(["тип сигнала", TYPE_LABELS.get(out["type"], out["type"])])
    if c["demo_note"]:
        w.writerow(["СИНТЕТИЧЕСКИЕ ДАННЫЕ", c["demo_note"]])
    for k, v in out.items():
        if isinstance(v, (dict, list)):
            v = json.dumps(v, ensure_ascii=False)
        w.writerow([k, v])
    w.writerow([])
    if history:
        w.writerow(["история цены", "период", f"цена, {c['unit_label']}"])
        for h in history:
            w.writerow(["", h["period"], h["price"]])
    else:
        w.writerow(["история цены", c["frequency_note"] or "нет данных"])
    w.writerow([])
    w.writerow(["disclaimer", DISCLAIMER])
    data = "﻿" + buf.getvalue()  # BOM so Excel opens Cyrillic as UTF-8, not CP1251
    return Response(content=data, media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="signal_{out["id"][:12]}.csv"'})


def _fmt(v) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:,.2f}".replace(",", " ")
    if isinstance(v, (list, dict)):
        return escape(json.dumps(v, ensure_ascii=False))
    return escape(str(v))


def _export_html(c: dict, explanation: str) -> str:
    out, history, decomposition = c["signal"], c["price_history"], c["factor_decomposition"]
    shown = {k: v for k, v in out.items() if k not in ("id", "name")}
    if "verdict" in shown:
        shown["verdict"] = VERDICTS_RU.get(shown["verdict"], shown["verdict"])
    facts_rows = "".join(f"<tr><td>{escape(label)}</td><td>{_fmt(v)}</td></tr>"
                         for label, v in ex.humanize(shown).items())
    if c["frequency_note"]:  # store signal: no monthly series, no factor model (different frequency)
        series_html = f"<h2>История цены</h2><p>{escape(c['frequency_note'])}</p>"
    else:
        hist_rows = "".join(f"<tr><td>{h['period']}</td><td>{h['price']:,.0f}</td></tr>".replace(",", " ")
                            for h in history) or "<tr><td colspan='2'>нет данных</td></tr>"
        series_html = (f"<h2>История цены, {escape(c['history_region'])} (36 мес., SIAT, месячные)</h2>"
                       f"<table><tr><th>Период</th><th>Цена, {escape(c['unit_label'])}</th></tr>{hist_rows}</table>")
        if decomposition:
            contrib_rows = "".join(f"<tr><td>{escape(f['label'])}</td><td>{f['pp']:+.2f} п.п.</td></tr>"
                                   for f in decomposition["contributions"])
            series_html += (f"<h2>Разложение по факторам ({decomposition['from']}–{decomposition['to']})</h2>"
                            f"<p>Общее изменение: {decomposition['total_change_pct']:+.2f}%, "
                            f"объяснено факторами: {decomposition['explained_share'] * 100:.0f}%</p>"
                            f"<table><tr><th>Фактор</th><th>Вклад</th></tr>{contrib_rows}</table>")
        else:
            series_html += "<p>Факторный разбор недоступен (недостаточно истории).</p>"
    demo_html = f'<p class="demo">{escape(c["demo_note"])}</p>' if c["demo_note"] else ""
    return f"""<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<title>Сигнал {escape(out["id"][:12])} — {escape(str(out.get("name", out["product_id"])))}</title>
<style>
body {{ font-family: Arial, Helvetica, sans-serif; color: #222; max-width: 900px; margin: 2em auto; }}
h1 {{ font-size: 1.4em; }} h2 {{ font-size: 1.1em; margin-top: 1.5em; border-bottom: 1px solid #ccc; }}
table {{ border-collapse: collapse; width: 100%; margin: 0.5em 0 1em; }}
td, th {{ border: 1px solid #ccc; padding: 4px 8px; text-align: left; font-size: 0.92em; }}
th {{ background: #f0f0f0; }}
.disclaimer {{ margin-top: 2em; padding: 1em; border: 2px solid #b00; font-weight: bold; }}
.demo {{ padding: 0.6em 1em; border: 2px dashed #8a6d00; background: #fff8e1; font-weight: bold; }}
.meta {{ color: #555; font-size: 0.9em; }}
@media print {{ body {{ margin: 0; }} }}
</style></head>
<body>
<h1>Карточка сигнала: {escape(str(out.get("name", out["product_id"])))}</h1>
{demo_html}
<p class="meta">Тип: {escape(TYPE_LABELS.get(out["type"], out["type"]))} ·
{escape("Магазин" if out["type"] not in MONTHLY_TYPES else "Регион")}: {escape(str(out.get("region") or "—"))} ·
Период: {escape(out["period"])} · Цены в сумах ({escape(c["unit_label"])}) ·
Источник: {escape(str(out.get("source", "—")))} ·
Наблюдение по состоянию на: {escape(out["period"])} · id: {escape(out["id"])}</p>

<h2>Доказательства</h2>
<table><tr><th>Поле</th><th>Значение</th></tr>{facts_rows}</table>

{series_html}

<h2>Объяснение</h2>
<p>{escape(explanation)}</p>

<p class="disclaimer">{escape(DISCLAIMER)}</p>
</body></html>"""


@router.get("/{signal_id}/export")
def export_signal(signal_id: str, format: str = Query("html", pattern="^(csv|html)$")):
    with db.session() as con:
        c = _detail(signal_id, con)
        if format == "csv":
            return _export_csv(c)
        # same facts as the card on the Signals page (+ news) -> the pre-computed, validated text is reused
        from backend.app.main import _enrich  # lazy: main.py imports this router

        out = c["signal"]
        explanation = ex.explain(out["type"], _enrich(out["type"], out, con), con)["text"]
    return Response(content=_export_html(c, explanation), media_type="text/html")
