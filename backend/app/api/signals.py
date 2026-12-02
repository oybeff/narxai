"""Signal cards (H1) + export (H2): fast reads from the pre-computed `signals` table.

`/api/anomalies` keeps working unchanged (frontend depends on it) and recomputes on the fly.
This router serves the same signals with a stable id, from a table built by
`backend.app.signals_store.rebuild_signals` (called at the end of ingest, or on demand here).
"""
from __future__ import annotations

import csv
import inspect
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

LANGS = ("ru", "uz")  # same two languages and the same ?lang=uz switch as the dashboard

# Signals built on SIAT monthly aggregates. Store signals (promo_check, store_spike) come from
# DAILY store prices: for them the monthly series and its factor model are a different frequency
# and a different price type, and the ТЗ forbids mixing them in one card.
MONTHLY_TYPES = {"unexplained", "price_jump", "regional_outlier"}

# Everything the card writes itself. The LLM explanation and the names of the evidence fields
# come from ml/explain.py and follow its own language (see _explanation below).
STRINGS = {
    "ru": {
        "disclaimer": "Сигнал требует проверки специалистом и не является выводом о нарушении закона.",
        "demo": "СИНТЕТИЧЕСКИЕ ДАННЫЕ. Цены магазинов сгенерированы для демонстрации детектора акций, "
                "это не наблюдения реального рынка.",
        "daily": "История цены и факторный разбор здесь не показаны: сигнал построен на ДНЕВНЫХ ценах "
                 "магазина, а ряд SIAT — месячные средние цены рынков. Ряды разной частоты и разного "
                 "типа цены не смешиваются.",
        "card": "Карточка сигнала", "type": "Тип", "region": "Регион", "store": "Магазин",
        "period": "Период", "prices_in": "Цены в сумах", "source": "Источник",
        "observed": "Наблюдение по состоянию на", "evidence": "Доказательства",
        "field": "Поле", "value": "Значение", "history": "История цены",
        "history_meta": "36 мес., SIAT, месячные", "price": "Цена", "no_data": "нет данных",
        "decomposition": "Разложение по факторам", "factor": "Фактор", "contribution": "Вклад",
        "total_change": "Общее изменение", "explained": "объяснено факторами", "pp": "п.п.",
        "no_decomposition": "Факторный разбор недоступен (недостаточно истории).",
        "explanation": "Объяснение", "signal_type": "тип сигнала", "csv_demo": "СИНТЕТИЧЕСКИЕ ДАННЫЕ",
        "types": {
            "unexplained": "Рост без объясняющих факторов",
            "price_jump": "Резкое изменение против истории",
            "regional_outlier": "Регион дороже своей обычной нормы",
            "promo_check": "Проверка акции: скидка от минимальной цены за 30 дней",
            "store_spike": "Скачок цены в одном магазине",
        },
        "units": {"kg": "сум/кг", "l": "сум/л", "pcs": "сум/10 шт", None: "сум"},
        "verdicts": {"fake": "фиктивная скидка", "suspicious": "сомнительная скидка",
                     "ok": "признаков фиктивной скидки нет"},
    },
    "uz": {
        "disclaimer": "Signal mutaxassis tomonidan tekshirilishi kerak va qonunbuzarlik haqidagi "
                      "xulosa emas.",
        "demo": "SINTETIK MA'LUMOTLAR. Do'kon narxlari aksiya detektorini ko'rsatish uchun "
                "yaratilgan, bu haqiqiy bozor kuzatuvlari emas.",
        "daily": "Narx tarixi va omillar tahlili bu yerda ko'rsatilmaydi: signal do'konning KUNLIK "
                 "narxlari asosida qurilgan, SIAT qatori esa — bozorlarning oylik o'rtacha narxlari. "
                 "Davriyligi va narx turi har xil qatorlar aralashtirilmaydi.",
        "card": "Signal kartasi", "type": "Turi", "region": "Hudud", "store": "Do'kon",
        "period": "Davr", "prices_in": "Narxlar so'mda", "source": "Manba",
        "observed": "Kuzatuv holati sanasi", "evidence": "Dalillar",
        "field": "Maydon", "value": "Qiymat", "history": "Narx tarixi",
        "history_meta": "36 oy, SIAT, oylik", "price": "Narx", "no_data": "ma'lumot yo'q",
        "decomposition": "Omillar bo'yicha taqsimot", "factor": "Omil", "contribution": "Hissa",
        "total_change": "Umumiy o'zgarish", "explained": "omillar bilan izohlangan", "pp": "f.p.",
        "no_decomposition": "Omillar tahlili mavjud emas (tarix yetarli emas).",
        "explanation": "Oddiy tilda tushuntirish", "signal_type": "signal turi",
        "csv_demo": "SINTETIK MA'LUMOTLAR",
        "types": {
            "unexplained": "Omillar bilan izohlanmaydigan o'sish",
            "price_jump": "Tarixga nisbatan keskin o'zgarish",
            "regional_outlier": "Hudud o'zining odatiy darajasidan qimmat",
            "promo_check": "Aksiya tekshiruvi: chegirma 30 kunlik eng past narxdan",
            "store_spike": "Bitta do'konda narx sakrashi",
        },
        "units": {"kg": "so'm/kg", "l": "so'm/l", "pcs": "so'm/10 dona", None: "so'm"},
        "verdicts": {"fake": "soxta chegirma", "suspicious": "shubhali chegirma",
                     "ok": "soxta chegirma belgilari yo'q"},
    },
}

# Region names come from SIAT in Russian only (backend/app/collectors/siat.py). Same wording as
# frontend/src/i18n/uz.js — keep the two in sync until the region list itself carries both names.
REGIONS_UZ = {
    "Республика Узбекистан": "O'zbekiston Respublikasi",
    "Республика Каракалпакстан": "Qoraqalpog'iston Respublikasi",
    "г. Ташкент": "Toshkent shahri",
    "Андижанская область": "Andijon viloyati",
    "Бухарская область": "Buxoro viloyati",
    "Джизакская область": "Jizzax viloyati",
    "Кашкадарьинская область": "Qashqadaryo viloyati",
    "Навоийская область": "Navoiy viloyati",
    "Наманганская область": "Namangan viloyati",
    "Самаркандская область": "Samarqand viloyati",
    "Сурхандарьинская область": "Surxondaryo viloyati",
    "Сырдарьинская область": "Sirdaryo viloyati",
    "Ташкентская область": "Toshkent viloyati",
    "Ферганская область": "Farg'ona viloyati",
    "Хорезмская область": "Xorazm viloyati",
}

# kept for callers that only need the Russian wording (tests, other modules)
DISCLAIMER = STRINGS["ru"]["disclaimer"]
TYPE_LABELS = STRINGS["ru"]["types"]


def _region(name: str | None, lang: str) -> str:
    """Store names stay as they are; only SIAT region names have an Uzbek form."""
    if not name:
        return "—"
    return REGIONS_UZ.get(name, name) if lang == "uz" else name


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


def _detail(signal_id: str, con, lang: str = "ru") -> dict:
    """Signal card (+ 36-month price history and 12-month factor decomposition for SIAT monthly
    signals only). Shared by the detail and export endpoints so they never drift apart."""
    row = con.execute("SELECT * FROM signals WHERE id=?", (signal_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "signal not found")
    out = _row_out(row)
    from backend.app.main import panel, products, region_fits, region_wide  # lazy: main.py imports this

    t = STRINGS[lang]
    prod = products().set_index("product_id")
    unit = prod["unit"].get(out["product_id"])
    name_uz = prod["name_uz"].get(out["product_id"])
    card = {"signal": out, "lang": lang, "t": t, "unit_label": t["units"].get(unit, t["units"][None]),
            # the SIAT catalogue carries both names; fall back to Russian if the Uzbek one is missing
            "name": (name_uz if lang == "uz" and name_uz else out.get("name", out["product_id"])),
            "type_label": t["types"].get(out["type"], out["type"]),
            "price_history": [], "factor_decomposition": None, "history_region": None,
            "demo_note": t["demo"] if out.get("is_demo") else None,
            "frequency_note": None if out["type"] in MONTHLY_TYPES else t["daily"]}
    if out["type"] not in MONTHLY_TYPES:
        return card  # daily store data: never shown next to the monthly SIAT series
    p = panel()
    hist_region = out["region"] if out.get("region") in set(p["region"]) else NATIONAL_REGION
    series = region_wide(hist_region).get(out["product_id"])
    card["history_region"] = hist_region
    card["price_history"] = [{"period": ts.strftime("%Y-%m"), "price": round(float(v), 1)}
                             for ts, v in series.dropna().tail(36).items()] if series is not None else []
    fr = region_fits(hist_region).get(out["product_id"])
    card["factor_decomposition"] = fx.decompose(fr, 12) if fr is not None else None
    return card


@router.get("/{signal_id}")
def get_signal(signal_id: str, lang: str = Query("ru", pattern="^(ru|uz)$")):
    with db.session() as con:
        c = _detail(signal_id, con, lang)
    return {**c["signal"], "lang": lang, "disclaimer": c["t"]["disclaimer"], "name": c["name"],
            "type_label": c["type_label"], "unit_label": c["unit_label"], "demo_note": c["demo_note"],
            "frequency_note": c["frequency_note"], "history_region": c["history_region"],
            "price_history": c["price_history"], "factor_decomposition": c["factor_decomposition"]}


@router.post("/rebuild")
def post_rebuild():
    with db.session() as con:
        n = rebuild_signals(con)
    return {"status": "ok", "count": n, "rebuilt_at": datetime.now(timezone.utc).isoformat()}


# ---------------------------------------------------------------------- H2: export
def _export_csv(c: dict) -> Response:
    out, history, t = c["signal"], c["price_history"], c["t"]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([t["field"].lower(), t["value"].lower()])
    w.writerow([t["signal_type"], c["type_label"]])
    if c["demo_note"]:
        w.writerow([t["csv_demo"], c["demo_note"]])
    for k, v in out.items():
        if isinstance(v, (dict, list)):
            v = json.dumps(v, ensure_ascii=False)
        w.writerow([k, v])
    w.writerow([])
    if history:
        w.writerow([t["history"].lower(), t["period"].lower(), f"{t['price'].lower()}, {c['unit_label']}"])
        for h in history:
            w.writerow(["", h["period"], h["price"]])
    else:
        w.writerow([t["history"].lower(), c["frequency_note"] or t["no_data"]])
    w.writerow([])
    w.writerow(["disclaimer", t["disclaimer"]])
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
    out, history, decomposition, t = c["signal"], c["price_history"], c["factor_decomposition"], c["t"]
    shown = {k: v for k, v in out.items() if k not in ("id", "name")}
    if "verdict" in shown:
        shown["verdict"] = t["verdicts"].get(shown["verdict"], shown["verdict"])
    facts_rows = "".join(f"<tr><td>{escape(label)}</td><td>{_fmt(v)}</td></tr>"
                         for label, v in ex.humanize(shown).items())
    if c["frequency_note"]:  # store signal: no monthly series, no factor model (different frequency)
        series_html = f"<h2>{escape(t['history'])}</h2><p>{escape(c['frequency_note'])}</p>"
    else:
        hist_rows = "".join(f"<tr><td>{h['period']}</td><td>{h['price']:,.0f}</td></tr>".replace(",", " ")
                            for h in history) or f"<tr><td colspan='2'>{escape(t['no_data'])}</td></tr>"
        series_html = (f"<h2>{escape(t['history'])}, {escape(_region(c['history_region'], c['lang']))} "
                       f"({escape(t['history_meta'])})</h2>"
                       f"<table><tr><th>{escape(t['period'])}</th>"
                       f"<th>{escape(t['price'])}, {escape(c['unit_label'])}</th></tr>{hist_rows}</table>")
        if decomposition:
            contrib_rows = "".join(f"<tr><td>{escape(f['label'])}</td>"
                                   f"<td>{f['pp']:+.2f} {escape(t['pp'])}</td></tr>"
                                   for f in decomposition["contributions"])
            series_html += (f"<h2>{escape(t['decomposition'])} "
                            f"({decomposition['from']}–{decomposition['to']})</h2>"
                            f"<p>{escape(t['total_change'])}: {decomposition['total_change_pct']:+.2f}%, "
                            f"{escape(t['explained'])}: {decomposition['explained_share'] * 100:.0f}%</p>"
                            f"<table><tr><th>{escape(t['factor'])}</th>"
                            f"<th>{escape(t['contribution'])}</th></tr>{contrib_rows}</table>")
        else:
            series_html += f"<p>{escape(t['no_decomposition'])}</p>"
    demo_html = f'<p class="demo">{escape(c["demo_note"])}</p>' if c["demo_note"] else ""
    return f"""<!DOCTYPE html>
<html lang="{escape(c["lang"])}"><head><meta charset="utf-8">
<title>{escape(t["card"])} {escape(out["id"][:12])} — {escape(c["name"])}</title>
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
<h1>{escape(t["card"])}: {escape(c["name"])}</h1>
{demo_html}
<p class="meta">{escape(t["type"])}: {escape(c["type_label"])} ·
{escape(t["store"] if out["type"] not in MONTHLY_TYPES else t["region"])}: {escape(_region(out.get("region"), c["lang"]))} ·
{escape(t["period"])}: {escape(out["period"])} · {escape(t["prices_in"])} ({escape(c["unit_label"])}) ·
{escape(t["source"])}: {escape(str(out.get("source", "—")))} ·
{escape(t["observed"])}: {escape(out["period"])} · id: {escape(out["id"])}</p>

<h2>{escape(t["evidence"])}</h2>
<table><tr><th>{escape(t["field"])}</th><th>{escape(t["value"])}</th></tr>{facts_rows}</table>

{series_html}

<h2>{escape(t["explanation"])}</h2>
<p>{escape(explanation)}</p>

<p class="disclaimer">{escape(t["disclaimer"])}</p>
</body></html>"""


def _explanation(c: dict, con) -> str:
    """Plain-language text from ml.explain. Its wording and the names of the evidence fields are
    Russian today; `lang` is forwarded as soon as ml/explain.py takes it (Ойбек's module), so the
    card switches to Uzbek without a change here."""
    out = c["signal"]
    # same facts as the card on the Signals page (+ news) -> the pre-computed, validated text is reused
    from backend.app.main import _enrich  # lazy: main.py imports this router

    facts = _enrich(out["type"], out, con)
    if "lang" in inspect.signature(ex.explain).parameters:
        return ex.explain(out["type"], facts, con, lang=c["lang"])["text"]
    return ex.explain(out["type"], facts, con)["text"]


@router.get("/{signal_id}/export")
def export_signal(signal_id: str, format: str = Query("html", pattern="^(csv|html)$"),
                  lang: str = Query("ru", pattern="^(ru|uz)$")):
    with db.session() as con:
        c = _detail(signal_id, con, lang)
        if format == "csv":
            return _export_csv(c)
        explanation = _explanation(c, con)
    return Response(content=_export_html(c, explanation), media_type="text/html")
