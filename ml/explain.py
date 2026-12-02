"""Human explanations of signals / forecasts via local LLM (Qwen3 14B in Ollama).

The LLM gets ONLY computed facts (numbers + sources) and must not invent causes or legal verdicts.
Its job is wording for a specialist, not analysis. If Ollama is unreachable, a deterministic
template is returned, so the product never depends on the LLM being up.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone

import httpx

from backend.app.core.config import LLM_TIMEOUT, OLLAMA_MODEL, OLLAMA_URL

SYSTEM = (
    "Ты аналитик Комитета по конкуренции и защите прав потребителей Узбекистана. "
    "Объясняй на русском, кратко (4-6 предложений), простым языком для специалиста. "
    "Используй ТОЛЬКО факты и числа из JSON. Не придумывай причин, которых нет в данных; "
    "внешние причины (новости, погода, тарифы) называй только как гипотезы для проверки. "
    "Никогда не утверждай, что закон нарушен: это сигнал для проверки, а не вывод. "
    "Все цены — в узбекских сумах (сум, UZS); никогда не пиши рубли или доллары, если их нет в фактах. "
    "Проценты бери ровно из фактов, не пересчитывай. "
    "Если в фактах есть «новости-гипотезы», упомяни 1–2 самые подходящие как возможные причины для проверки "
    "(с датой и источником), прямо сказав, что это гипотеза, а не доказанная причина. "
    "Если новостей не найдено, а рост не объясняется факторами, скажи, что это усиливает необходимость проверки. "
    "Закончи одним предложением: что специалисту проверить в первую очередь."
)

LABELS = {
    "verdict": "вердикт детектора", "rules": "сработавшие правила", "store": "магазин", "name": "товар",
    "name_raw": "название в магазине", "promo_start": "начало акции", "promo_end": "конец акции",
    "promo_price": "цена по акции, сум", "crossed_price": "зачёркнутая «старая» цена, сум",
    "claimed_discount_pct": "заявленная скидка, %", "ref30_min_price": "минимальная цена за 30 дней до акции, сум",
    "real_discount_30_pct": "реальная скидка от минимальной цены за 30 дней, %",
    "baseline_price": "обычная цена 31–90 дней до акции (медиана), сум",
    "real_discount_vs_baseline_pct": "реальная скидка от обычной цены, %",
    "pre_promo_hike_pct": "подъём обычной цены за 45 дней до акции, %",
    "max_charged_30d": "максимальная фактически взимавшаяся цена за 30 дней, сум",
    "change_pct": "изменение цены, %", "expected_pct": "ожидаемое изменение по факторам, %",
    "unexplained_pct": "необъяснённая часть, %", "z": "сила отклонения (робастный z)",
    "period": "месяц", "region": "регион", "price": "цена, сум", "prev_price": "цена месяцем ранее, сум",
    "seasonal_norm_pct": "обычное сезонное изменение, %", "regions_median": "медиана по регионам, сум",
    "premium_pct": "надбавка к медиане регионов, %", "usual_premium_pct": "обычная надбавка этого региона, %",
    "excess_premium_pct": "превышение обычной надбавки, %", "peers_median_change_pct": "изменение у других магазинов, %",
    "price_before": "цена до, сум", "price_after": "цена после, сум", "window_days": "окно, дней",
    "total_change_pct": "общее изменение, %", "contributions": "вклад факторов (п.п.)",
    "news_hypotheses": "новости-гипотезы (не доказательство)",
}
RULES_RU = {"omnibus_gap": "скидка посчитана не от минимальной цены за 30 дней",
            "pre_promo_hike": "цену подняли перед акцией", "inflated_reference": "зачёркнутая цена не применялась"}
SKIP = {"type", "is_demo", "product_id", "canonical_id", "source", "severity", "hist_months", "n_regions",
        "first_flagged", "months_flagged", "factors_pp", "direction"}


def humanize(facts: dict) -> dict:
    out = {}
    for k, v in facts.items():
        if k in SKIP or v is None:
            continue
        if k == "rules":
            v = [RULES_RU.get(r, r) for r in v]
        out[LABELS.get(k, k)] = v
    return out

KIND_HINT = {
    "promo_check": "Это проверка акции/скидки в магазине по правилу минимальной цены за 30 дней (стандарт ЕС Omnibus 2019/2161).",
    "store_spike": "Это резкий рост цены в одном магазине, которого не было у других магазинов.",
    "unexplained": "Это рост цены, который не объясняется курсом доллара, общей инфляцией и сезонностью.",
    "price_jump": "Это необычно резкое изменение цены по сравнению с собственной историей товара (с учётом сезона).",
    "regional_outlier": "Это цена в регионе, сильно выше медианы по другим регионам.",
    "decomposition": "Это разложение роста цены за период на факторы.",
    "forecast": "Это прогноз цены и сценарии.",
}


def _key(kind: str, facts: dict) -> str:
    return hashlib.sha256(f"{OLLAMA_MODEL}|{kind}|{json.dumps(facts, sort_keys=True, ensure_ascii=False)}".encode()).hexdigest()


def llm_status() -> dict:
    try:
        r = httpx.get(f"{OLLAMA_URL}/api/tags", timeout=3)
        names = [m["name"] for m in r.json().get("models", [])]
        return {"reachable": True, "url": OLLAMA_URL, "model": OLLAMA_MODEL, "model_available": OLLAMA_MODEL in names}
    except Exception as e:
        return {"reachable": False, "url": OLLAMA_URL, "model": OLLAMA_MODEL, "error": type(e).__name__}


def explain(kind: str, facts: dict, con=None) -> dict:
    key = _key(kind, facts)
    if con is not None:
        row = con.execute("SELECT text, model FROM llm_cache WHERE key=?", (key,)).fetchone()
        if row:
            return {"text": row["text"], "engine": row["model"], "cached": True}
    prompt = f"{KIND_HINT.get(kind, '')}\nФакты (JSON):\n{json.dumps(humanize(facts), ensure_ascii=False, indent=1)}"
    try:
        r = httpx.post(f"{OLLAMA_URL}/api/chat", timeout=LLM_TIMEOUT, json={
            "model": OLLAMA_MODEL, "stream": False, "think": False,
            "keep_alive": "2h",  # keep the 14B model in VRAM — cold load costs ~90 s
            "options": {"temperature": 0.2, "num_ctx": 4096},
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
        })
        r.raise_for_status()
        text = r.json()["message"]["content"]
        text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
        if con is not None:
            con.execute("INSERT OR REPLACE INTO llm_cache(key, model, created_at, text) VALUES (?,?,?,?)",
                        (key, OLLAMA_MODEL, datetime.now(timezone.utc).isoformat(), text))
            con.commit()
        return {"text": text, "engine": OLLAMA_MODEL, "cached": False}
    except Exception as e:
        return {"text": template(kind, facts), "engine": "template", "cached": False, "llm_error": type(e).__name__}


def template(kind: str, f: dict) -> str:
    """Deterministic fallback — same facts, no LLM."""
    if kind == "promo_check":
        parts = [f"Заявленная скидка {f.get('claimed_discount_pct')}%, но от минимальной цены за 30 дней "
                 f"({f.get('ref30_min_price')} сум) реальная скидка {f.get('real_discount_30_pct')}%."]
        if f.get("pre_promo_hike_pct") is not None and "pre_promo_hike" in f.get("rules", []):
            parts.append(f"За 45 дней до акции обычная цена была поднята на {f['pre_promo_hike_pct']}% "
                         f"от базового уровня {f.get('baseline_price')} сум.")
        if "inflated_reference" in f.get("rules", []):
            parts.append(f"Зачёркнутая цена {f.get('crossed_price')} сум не применялась в предыдущие 30 дней "
                         f"(максимум был {f.get('max_charged_30d')} сум).")
        parts.append("Сигнал требует проверки ценников и чеков; это не вывод о нарушении.")
        return " ".join(parts)
    if kind == "store_spike":
        return (f"Цена выросла на {f.get('change_pct')}% за {f.get('window_days')} дней "
                f"({f.get('price_before')} → {f.get('price_after')} сум), у других магазинов медиана изменения "
                f"{f.get('peers_median_change_pct')}%. Рост не повторяется у конкурентов — проверить закупочные цены и обоснование.")
    if kind == "unexplained":
        return (f"Цена выросла на {f.get('change_pct')}% за месяц, хотя курс, общая инфляция и сезон объясняют "
                f"{f.get('expected_pct')}%. Необъяснённая часть {f.get('unexplained_pct')}% (z={f.get('z')}). "
                "Проверить поставщиков, логистику и концентрацию продавцов на рынке.")
    if kind == "decomposition":
        c = ", ".join(f"{x['label']}: {x['pp']:+} п.п." for x in f.get("contributions", []))
        return f"Цена изменилась на {f.get('total_change_pct')}% за {f.get('months')} мес. Вклад факторов: {c}."
    return "Подробное объяснение недоступно (LLM офлайн). Смотрите числа в карточке сигнала."
