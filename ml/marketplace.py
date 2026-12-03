"""Marketplaces: fake-discount check on price history + advertising compliance of credit / instalment offers.

1. Fake discounts. A marketplace card shows a crossed-out "old" price and "-60%". We keep the daily
   price history of the card and run the same Omnibus rules as for stores (ml/promo.py), plus one
   marketplace rule:
     never_charged_90d  the crossed-out price was never actually charged in the 90 days before.
   Example from the mentors: an item always sold for 400 000 is shown as "1 000 000 → 400 000, -60%".

2. Ads for credit, microloans and instalments (law ZRU-1187 of 10.11.2026, amendments to art. 43 of
   the Law "On Advertising"; source: podrobno.uz, spot.uz, daryo.uz 10-11.11.2026, text to be checked
   against lex.uz). Rules:
     A1 risk_warning     a warning that failing to meet obligations may lead to negative financial
                         consequences (RU / UZ wording)
     A2 warning_share    the warning takes at least 10% of the ad (share of text; area or airtime
                         when the caller passes it)
     A3 cost_disclosure  overpayment and total cost are stated (required by a separate resolution)
     A4 zero_claim       "0%", "без переплаты", "foizsiz" next to credit/instalment: check the terms

The data in DEMO_* below is synthetic (is_demo) with invented names (no real companies), built for the demo until the collector and the
browser extension exist. Output is evidence for a specialist, never a legal conclusion.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

import numpy as np
import pandas as pd

from ml.promo import analyze_promos

WARNING_MIN_SHARE = 10.0  # % of the ad, ZRU-1187

TODAY = date(2026, 12, 2)

# ---------------------------------------------------------------- demo data
# (offer id, marketplace, seller, item, scenario, base price)
DEMO_OFFERS = [
    ("mp-01", "Маркетплейс А (демо)", "Продавец A", "Смартфон 128 ГБ", "inflated_reference", 400_000),
    ("mp-02", "Маркетплейс А (демо)", "Продавец B", "Пылесос беспроводной", "honest", 1_250_000),
    ("mp-03", "Маркетплейс Б (демо)", "Продавец C", "Мультиварка 5 л", "pre_promo_hike", 520_000),
    ("mp-04", "Маркетплейс В (демо)", "Продавец D", "Кроссовки беговые", "platform_campaign_hike", 380_000),
    ("mp-05", "Маркетплейс Г (демо)", "Продавец E", "Наушники беспроводные", "omnibus_gap", 300_000),
    ("mp-06", "Маркетплейс Д (демо)", "Продавец F", "Телевизор 43\"", "honest", 3_400_000),
    ("mp-07", "Маркетплейс А (демо)", "Продавец G", "Масло подсолнечное 5 л", "honest", 98_000),
    ("mp-08", "Маркетплейс Б (демо)", "Продавец H", "Рис девзира 5 кг", "inflated_reference", 120_000),
    ("mp-09", "Маркетплейс В (демо)", "Продавец I", "Детская куртка", "no_promo", 450_000),
]
SCENARIO_RU = {
    "inflated_reference": "Всегда продавался по одной цене, «старая» цена выдумана",
    "pre_promo_hike": "Цену подняли перед акцией, «скидка» вернула прежнюю цену",
    "platform_campaign_hike": "Маркетплейс объявил распродажу −60%; продавец поднял цену заранее",
    "omnibus_gap": "Скидка посчитана не от минимальной цены за 30 дней",
    "honest": "Честная скидка от обычной цены",
    "no_promo": "Без акции",
}


def demo_offer_history(offer: tuple, days: int = 120) -> pd.DataFrame:
    """Deterministic daily history: observed_at, price_uzs, regular_price_uzs, price_type."""
    oid, _, _, _, scen, base = offer
    rng = np.random.default_rng(int(oid[-2:]))
    start = TODAY - timedelta(days=days - 1)
    rows = []
    promo_from = days - 12  # the promo runs for the last 12 days
    for i in range(days):
        d = start + timedelta(days=i)
        price = base * (1 + rng.normal(0, 0.004))
        crossed, ptype = None, "sku_regular"
        if scen in ("pre_promo_hike", "platform_campaign_hike") and promo_from - 25 <= i < promo_from:
            price = base * (1.30 if scen == "pre_promo_hike" else 1.55)
        if scen == "omnibus_gap" and promo_from - 15 <= i < promo_from - 5:
            price = base * 0.93  # a quiet dip inside the 30-day window
        if i >= promo_from and scen != "no_promo":
            ptype = "sku_promo"
            if scen == "inflated_reference":
                crossed, price = base * 2.5, base  # "1 000 000 -> 400 000, -60 %"
            elif scen == "pre_promo_hike":
                crossed, price = base * 1.30, base * 1.0
            elif scen == "platform_campaign_hike":
                crossed, price = base * 2.5, base  # campaign banner "-60 %", price back to the usual one
            elif scen == "omnibus_gap":
                crossed, price = base, base * 0.85
            else:  # honest
                crossed, price = base, base * 0.85
        rows.append({"observed_at": d.isoformat(), "price_uzs": round(price, -2),
                     "regular_price_uzs": round(crossed, -2) if crossed else None, "price_type": ptype})
    return pd.DataFrame(rows)


def analyze_offer(offer: tuple, hist: pd.DataFrame) -> dict:
    oid, mp, seller, item, scen, _ = offer
    checks = analyze_promos(hist)
    base = {"id": oid, "marketplace": mp, "seller": seller, "item": item, "is_demo": True,
            "scenario": SCENARIO_RU.get(scen, scen), "current_price": float(hist["price_uzs"].iloc[-1])}
    if not checks:
        return {**base, "verdict": "no_promo", "rules": [], "evidence": None}
    c = checks[-1]
    start = pd.Timestamp(c["promo_start"])
    h = hist.assign(t=pd.to_datetime(hist["observed_at"]))
    w90 = h[(h["t"] >= start - pd.Timedelta(days=90)) & (h["t"] < start)]["price_uzs"]
    rules = list(c["rules"])
    if len(w90) and c["crossed_price"] > float(w90.max()) * 1.02:
        rules.append("never_charged_90d")
    verdict = c["verdict"]
    if "never_charged_90d" in rules and verdict == "ok":
        verdict = "suspicious"
    ev = {**c, "rules": rules, "max_charged_90d": round(float(w90.max()), 0) if len(w90) else None,
          "min_charged_90d": round(float(w90.min()), 0) if len(w90) else None}
    return {**base, "verdict": verdict, "rules": rules, "claimed_discount_pct": c["claimed_discount_pct"],
            "real_discount_30_pct": c["real_discount_30_pct"], "crossed_price": c["crossed_price"],
            "promo_price": c["promo_price"], "evidence": ev}


def demo_offers() -> list[dict]:
    order = {"fake": 0, "suspicious": 1, "ok": 2, "no_promo": 3}
    out = [analyze_offer(o, demo_offer_history(o)) for o in DEMO_OFFERS]
    return sorted(out, key=lambda x: order.get(x["verdict"], 9))


def offer_detail(oid: str) -> dict | None:
    o = next((x for x in DEMO_OFFERS if x[0] == oid), None)
    if not o:
        return None
    h = demo_offer_history(o)
    return {**analyze_offer(o, h), "history": h.where(h.notna(), None).to_dict("records")}


# ---------------------------------------------------------------- ad compliance
CREDIT_RX = re.compile(r"кредит|рассрочк|микрозайм|микрозаём|заём|займ|nasiya|kredit|mikroqarz|muddatli to.lov|qarz", re.I)
WARNING_RX = [
    re.compile(r"невыполнени\w*\s+(?:\w+\s+){0,4}обязательств\w*.{0,80}?(?:негативн|отрицательн)\w*\s+финансов\w*\s+последстви", re.I | re.S),
    re.compile(r"majburiyat\w*\s+(?:\w+\s+){0,3}bajarmaslik.{0,80}?salbiy\s+moliyaviy\s+oqibat", re.I | re.S),
    re.compile(r"финансов\w*\s+риск", re.I),
    re.compile(r"moliyaviy\s+xavf|moliyaviy\s+risk", re.I),
]
OVERPAY_RX = re.compile(r"переплат\w*[^.\n]{0,40}\d|ortiqcha\s+to.lov[^.\n]{0,40}\d", re.I)
TOTAL_RX = re.compile(r"(?:полн|итогов|общ)\w*\s+стоимост\w*[^.\n]{0,40}\d|(?:umumiy|to.liq|yakuniy)\s+(?:qiymat|narx)\w*[^.\n]{0,40}\d", re.I)
ZERO_RX = re.compile(r"\b0\s?%|без\s+переплат|без\s+процент|foizsiz|ortiqcha\s+to.lovsiz", re.I)


def _warning_span(text: str) -> str | None:
    """The sentence holding the risk warning (its length gives the share of the ad)."""
    for rx in WARNING_RX:
        m = rx.search(text)
        if m:
            s = text.rfind(".", 0, m.start()) + 1
            e = text.find(".", m.end())
            return text[s: (e + 1 if e != -1 else len(text))].strip()
    return None


def check_ad(text: str, warning_area_pct: float | None = None) -> dict:
    """Rule-based check of one ad (RU/UZ). Returns findings with evidence; never a legal verdict."""
    if not CREDIT_RX.search(text):
        return {"applies": False, "verdict": "not_applicable",
                "note": "Реклама не о кредите, займе или рассрочке — требования ЗРУ-1187 не применяются"}
    span = _warning_span(text)
    share = warning_area_pct if warning_area_pct is not None else (
        round(len(span) / max(len(text), 1) * 100, 1) if span else 0.0)
    findings = []
    if not span:
        findings.append({"rule": "risk_warning", "ok": False,
                         "text": "Нет предупреждения о негативных финансовых последствиях невыполнения обязательств"})
    else:
        findings.append({"rule": "risk_warning", "ok": True, "text": f"Предупреждение найдено: «{span[:160]}»"})
        findings.append({"rule": "warning_share", "ok": share >= WARNING_MIN_SHARE,
                         "text": f"Предупреждение занимает {share}% рекламы (требуется не менее {WARNING_MIN_SHARE:.0f}%)"
                                 + ("" if warning_area_pct is not None else "; оценка по доле текста")})
    has_over, has_total = bool(OVERPAY_RX.search(text)), bool(TOTAL_RX.search(text))
    findings.append({"rule": "cost_disclosure", "ok": has_over and has_total,
                     "text": "Сумма переплаты: " + ("указана" if has_over else "НЕ указана")
                             + "; итоговая стоимость: " + ("указана" if has_total else "НЕ указана")})
    if ZERO_RX.search(text):
        findings.append({"rule": "zero_claim", "ok": None,
                         "text": "Заявлено «0% / без переплаты»: проверить фактические условия договора и комиссии"})
    bad = [f for f in findings if f["ok"] is False]
    verdict = "violation_risk" if any(f["rule"] == "risk_warning" for f in bad) else ("incomplete" if bad else "ok")
    return {"applies": True, "verdict": verdict, "warning_share_pct": share, "findings": findings,
            "law": "ЗРУ-1187 от 10.11.2026 (изменения в ст. 43 Закона «О рекламе»); текст сверить на lex.uz",
            "disclaimer": "Сигнал требует проверки специалистом и не является выводом о нарушении закона."}


DEMO_ADS = [
    ("ad-01", "Сервис рассрочки N (демо)", "ru",
     "Смартфон в рассрочку на 12 месяцев! Ежемесячный платёж от 299 000 сум. Оформление за 5 минут."),
    ("ad-02", "Банк X", "ru",
     "Кредит наличными до 50 000 000 сум под 24% годовых. Переплата за 12 месяцев — 6 600 000 сум, "
     "полная стоимость кредита — 56 600 000 сум. Невыполнение обязательств по кредиту может привести "
     "к негативным финансовым последствиям, включая штрафы и ухудшение кредитной истории."),
    ("ad-03", "Микрофинансовая организация Y", "uz",
     "Mikroqarz 10 daqiqada! 5 000 000 so'mgacha, foizsiz birinchi oy. "
     "Kredit bo'yicha majburiyatlarni bajarmaslik salbiy moliyaviy oqibatlarga olib kelishi mumkin."),
    ("ad-04", "Магазин техники Z", "ru",
     "Телевизор без переплаты! Рассрочка 0% на 6 месяцев, итоговая стоимость 3 400 000 сум, переплата 0 сум. "
     "Финансовые риски: невыполнение обязательств по рассрочке может привести к негативным финансовым последствиям."),
    ("ad-05", "Интернет-магазин Q (демо)", "ru", "Скидки до 50% на всю бытовую технику до конца недели!"),
    ("ad-06", "Автосалон W", "ru",
     "Новый автомобиль в кредит уже сегодня! Первоначальный взнос от 20%, срок до 60 месяцев, решение "
     "за 1 час, бесплатное КАСКО на первый год, зимние шины в подарок и бесплатное техобслуживание "
     "на 3 года. Переплата от 18 000 000 сум, полная стоимость от 168 000 000 сум. Приезжайте в наш "
     "салон на проспекте Амира Темура, работаем без выходных с 9:00 до 21:00, тест-драйв бесплатно. "
     "Есть финансовые риски."),
]


def demo_ads() -> list[dict]:
    return [{"id": i, "advertiser": who, "lang": lang, "text": t, "is_demo": True, **check_ad(t)}
            for i, who, lang, t in DEMO_ADS]
