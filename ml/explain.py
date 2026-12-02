"""Human explanations of signals / forecasts via local LLM (Qwen3 14B in Ollama).

The LLM gets ONLY computed facts (numbers + sources) and must not invent causes or legal verdicts.
Its job is wording for a specialist, not analysis. If Ollama is unreachable, a deterministic
template is returned, so the product never depends on the LLM being up.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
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
SKIP = {"id", "type", "is_demo", "product_id", "canonical_id", "source", "severity", "hist_months", "n_regions",
        "first_flagged", "months_flagged", "factors_pp", "direction"}


def humanize(facts: dict, lang: str = "ru") -> dict:
    labels, rules = (LABELS_UZ, RULES_UZ) if lang == "uz" else (LABELS, RULES_RU)
    out = {}
    for k, v in facts.items():
        if k in SKIP or v is None:
            continue
        if k == "rules":
            v = [rules.get(r, r) for r in v]
        if k == "contributions" and lang == "uz" and isinstance(v, list):
            v = [{**x, "label": FACTOR_UZ.get(x.get("factor"), x.get("label"))} for x in v]
        out[labels.get(k, k)] = v
    return out

SYSTEM_UZ = (
    "Siz O'zbekiston Raqobatni rivojlantirish va iste'molchilar huquqlarini himoya qilish qo'mitasining tahlilchisisiz. "
    "O'zbek tilida (lotin yozuvida) qisqa (4-6 gap), mutaxassis uchun sodda tilda tushuntiring. "
    "FAQAT JSON dagi faktlar va raqamlardan foydalaning. Ma'lumotlarda yo'q sabablarni o'ylab topmang; "
    "tashqi sabablarni (yangiliklar, ob-havo, tariflar) faqat tekshirish uchun gipoteza sifatida ayting. "
    "Hech qachon qonun buzilgan deb da'vo qilmang: bu xulosa emas, tekshirish uchun signal. "
    "Barcha narxlar o'zbek so'mida (so'm, UZS); faktlarda bo'lmasa, rubl yoki dollar yozmang. "
    "Foizlarni aynan faktlardan oling, qayta hisoblamang. "
    "Agar faktlarda «yangilik-gipotezalar» bo'lsa, eng mos 1-2 tasini sana va manba bilan tekshirish uchun "
    "mumkin bo'lgan sabab sifatida ayting va bu isbotlangan sabab emas, gipoteza ekanini aniq yozing. "
    "Oxirida bitta gap bilan: mutaxassis birinchi navbatda nimani tekshirishi kerak. "
    "JSON ni, kalitlarni va jingalak qavslarni takrorlamang: faqat oddiy matn, 4-6 to'liq gap yozing."
)
LABELS_UZ = {
    "verdict": "detektor xulosasi", "rules": "ishlagan qoidalar", "store": "do'kon", "name": "mahsulot",
    "name_raw": "do'kondagi nomi", "promo_start": "aksiya boshlanishi", "promo_end": "aksiya tugashi",
    "promo_price": "aksiya narxi, so'm", "crossed_price": "chizilgan «eski» narx, so'm",
    "claimed_discount_pct": "e'lon qilingan chegirma, %",
    "ref30_min_price": "aksiyadan oldingi 30 kundagi eng past narx, so'm",
    "real_discount_30_pct": "30 kunlik eng past narxdan haqiqiy chegirma, %",
    "baseline_price": "aksiyadan 31–90 kun oldingi odatiy narx (mediana), so'm",
    "real_discount_vs_baseline_pct": "odatiy narxdan haqiqiy chegirma, %",
    "pre_promo_hike_pct": "aksiyadan oldingi 45 kunda odatiy narxning ko'tarilishi, %",
    "max_charged_30d": "30 kunda haqiqatda olingan eng yuqori narx, so'm",
    "change_pct": "narx o'zgarishi, %", "expected_pct": "omillar bo'yicha kutilgan o'zgarish, %",
    "unexplained_pct": "izohlanmagan qism, %", "z": "og'ish kuchi (robust z)",
    "period": "oy", "region": "hudud", "price": "narx, so'm", "prev_price": "bir oy oldingi narx, so'm",
    "seasonal_norm_pct": "odatiy mavsumiy o'zgarish, %", "regions_median": "hududlar medianasi, so'm",
    "premium_pct": "hududlar medianasiga ustama, %", "usual_premium_pct": "shu hududning odatiy ustamasi, %",
    "excess_premium_pct": "odatiy ustamadan oshishi, %",
    "peers_median_change_pct": "boshqa do'konlardagi o'zgarish, %",
    "price_before": "oldingi narx, so'm", "price_after": "keyingi narx, so'm", "window_days": "oyna, kun",
    "total_change_pct": "umumiy o'zgarish, %", "contributions": "omillar hissasi (f.p.)",
    "news_hypotheses": "yangilik-gipotezalar (isbot emas)",
}
RULES_UZ = {"omnibus_gap": "chegirma 30 kunlik eng past narxdan hisoblanmagan",
            "pre_promo_hike": "aksiyadan oldin narx ko'tarilgan",
            "inflated_reference": "chizilgan narx qo'llanilmagan"}
KIND_HINT_UZ = {
    "promo_check": "Bu do'kondagi aksiya/chegirmani 30 kunlik eng past narx qoidasi bo'yicha tekshirish (YeI Omnibus 2019/2161 standarti).",
    "store_spike": "Bu bitta do'konda narxning keskin o'sishi, boshqa do'konlarda bunday bo'lmagan.",
    "unexplained": "Bu dollar kursi, umumiy inflyatsiya va mavsumiylik bilan izohlanmaydigan narx o'sishi.",
    "price_jump": "Bu mahsulotning o'z tarixiga nisbatan (mavsumni hisobga olib) g'ayrioddiy keskin narx o'zgarishi.",
    "regional_outlier": "Bu boshqa hududlar medianasidan ancha yuqori bo'lgan hududdagi narx.",
    "decomposition": "Bu davr mobaynidagi narx o'sishini omillarga ajratish.",
    "forecast": "Bu narx prognozi va ssenariylar.",
}

KIND_HINT = {
    "promo_check": "Это проверка акции/скидки в магазине по правилу минимальной цены за 30 дней (стандарт ЕС Omnibus 2019/2161).",
    "store_spike": "Это резкий рост цены в одном магазине, которого не было у других магазинов.",
    "unexplained": "Это рост цены, который не объясняется курсом доллара, общей инфляцией и сезонностью.",
    "price_jump": "Это необычно резкое изменение цены по сравнению с собственной историей товара (с учётом сезона).",
    "regional_outlier": "Это цена в регионе, сильно выше медианы по другим регионам.",
    "decomposition": "Это разложение роста цены за период на факторы.",
    "forecast": "Это прогноз цены и сценарии.",
}


def _key(kind: str, facts: dict, lang: str = "ru") -> str:
    facts = {k: v for k, v in facts.items() if k != "id"}  # the card id is not a fact: same facts -> same cached text
    lk = "" if lang == "ru" else f"{lang}|"  # Russian keys unchanged, so the precomputed cache stays valid
    return hashlib.sha256(f"{OLLAMA_MODEL}|{lk}{kind}|{json.dumps(facts, sort_keys=True, ensure_ascii=False)}".encode()).hexdigest()


def llm_status() -> dict:
    try:
        r = httpx.get(f"{OLLAMA_URL}/api/tags", timeout=3)
        names = [m["name"] for m in r.json().get("models", [])]
        return {"reachable": True, "url": OLLAMA_URL, "model": OLLAMA_MODEL, "model_available": OLLAMA_MODEL in names}
    except Exception as e:
        return {"reachable": False, "url": OLLAMA_URL, "model": OLLAMA_MODEL, "error": type(e).__name__}


# ------------------------------------------------------------------ quality guard
NUM_RE = re.compile(r"(?<![\w])[-+−]?\d(?:[\d  ]*\d)?(?:[.,]\d+)?")
FORBIDDEN = [
    (re.compile(r"рубл|руб\.|\$", re.I), "валюта не сум"),
    (re.compile(r"(?<!не )(является|это)\s+нарушени|нарушил[аио]?\b|виновн|незаконн", re.I),
     "утверждение о нарушении закона"),
    (re.compile(r"[一-鿿]"), "иероглифы в ответе"),
]
FORBIDDEN_UZ = [
    (re.compile(r"rubl|рубл|\$", re.I), "valyuta so'm emas"),
    (re.compile(r"qonun(ni)?\s+buz(ilgan|gan|di)\b(?!\s+deb\s+bo'lmaydi)|qonunbuzarlik\s+(hisoblanadi|sodir)|aybdor|noqonuniy", re.I),
     "qonun buzilgani haqida da'vo"),
    (re.compile(r"[一-鿿]"), "javobda ierogliflar"),
    (re.compile(r"[а-яё]{4,}", re.I), "javob o'zbek lotin yozuvida emas"),
]
DATE_RE = re.compile(r"[0-9]{1,2}[.][0-9]{1,2}[.][0-9]{2,4}|[0-9]{4}-[0-9]{2}(?:-[0-9]{2})?")
ALWAYS_OK = {0, 1, 2, 3, 4, 5, 6, 7, 10, 12, 30, 31, 45, 75, 90, 100}  # rule constants, counts


def _to_num(tok: str) -> float | None:
    t = tok.replace(" ", "").replace(" ", "").replace("−", "-").replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


def _fact_numbers(facts) -> list[float]:
    out: list[float] = []

    def walk(v):
        if isinstance(v, bool) or v is None:
            return
        if isinstance(v, (int, float)):
            out.append(float(v))
            if isinstance(v, float) and 0 < abs(v) < 1:  # shares are written as percent: 0.961 -> 96.1
                out.append(round(v * 100, 1))
        elif isinstance(v, str):
            out.extend(n for n in (_to_num(m.group()) for m in NUM_RE.finditer(v)) if n is not None)
            out.extend(float(x) for x in re.findall(r"\d+", v))  # dates: 2026-11-19 -> 2026, 11, 19
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, (list, tuple)):
            for x in v:
                walk(x)
    walk(facts)
    return out


def validate(text: str, facts: dict, lang: str = "ru") -> list[str]:
    """Problems in an LLM answer: numbers not present in facts, wrong currency, legal claims."""
    uz = lang == "uz"
    issues = [msg for rx, msg in (FORBIDDEN_UZ if uz else FORBIDDEN) if rx.search(text)]
    if re.search("dollar" if uz else "доллар", text, re.I) and "usd" not in json.dumps(facts, ensure_ascii=False).lower():
        issues.append("valyuta so'm emas" if uz else "валюта не сум")
    known = _fact_numbers(facts)
    bad = []
    # dates (12.11.2026, 2026-11-12, 2026-11) -> separate parts so they are not read as decimals
    # thousands groups with any space ("14 130", narrow no-break space too) are one number
    text = re.sub(r"(?<=\d)[\s\u00a0\u202f\u2009](?=\d{3}(?!\d))", "", text)
    scan = DATE_RE.sub(lambda m: " ; ".join(re.findall(r"[0-9]+", m.group())), text)
    for m in NUM_RE.finditer(scan):
        n = _to_num(m.group().strip())
        if n is None or abs(n) in ALWAYS_OK:
            continue
        tol = (lambda k: 0.5) if float(n).is_integer() else (lambda k: max(0.051, 0.005 * abs(k)))  # "24" for 23.81 is rounding
        if not any(abs(abs(n) - abs(k)) <= tol(k) for k in known):
            bad.append(m.group().strip())
    if bad:
        issues.append(("faktlarda yo'q raqamlar: " if uz else "числа, которых нет в фактах: ")
                      + ", ".join(sorted(set(bad))[:5]))
    if len(text) < 80 or (uz and len(re.findall(r"[.!?](\s|$)", text)) < 3):
        issues.append("juda qisqa javob (kamida 4 gap kerak)" if uz else "слишком короткий ответ")
    if re.search(r'[{}]|"\s*:', text):
        issues.append("javobda JSON" if uz else "в ответе JSON")
    return issues


def _messages(kind: str, facts: dict, feedback: list[str] | None = None, lang: str = "ru") -> list[dict]:
    body = json.dumps(humanize(facts, lang), ensure_ascii=False, indent=1)
    if lang == "uz":
        msgs = [{"role": "system", "content": SYSTEM_UZ},
                {"role": "user", "content": f"{KIND_HINT_UZ.get(kind, '')}\nFaktlar (JSON):\n{body}"}]
        if feedback:
            msgs.append({"role": "user", "content": "Oldingi javob tekshiruvdan o'tmadi: " + "; ".join(feedback)
                         + ". Faqat faktlardagi raqamlar va so'm valyutasi bilan, qonun buzilgani haqida xulosasiz, "
                           "o'zbek lotin yozuvida qayta yozing."})
        return msgs
    prompt = f"{KIND_HINT.get(kind, '')}\nФакты (JSON):\n{body}"
    msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]
    if feedback:
        msgs.append({"role": "user", "content": "Предыдущий ответ отклонён проверкой: " + "; ".join(feedback)
                     + ". Перепиши, используя только числа из фактов, валюту сум и без вывода о нарушении."})
    return msgs


def _clean(text: str) -> str:
    """Drop <think> blocks and an echoed facts JSON / code fence the model sometimes prints first."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    text = re.sub(r"^```\w*\s*\{.*?\}\s*```\s*", "", text, flags=re.S)
    text = re.sub(r"^\{[^{}]*\}\s*", "", text, flags=re.S)
    return text.strip()


def _chat(msgs: list[dict], stream: bool = False):
    body = {"model": OLLAMA_MODEL, "stream": stream, "think": False,
            "keep_alive": "2h",  # keep the 14B model in VRAM — cold load costs ~90 s
            "options": {"temperature": 0.2, "num_ctx": 4096}, "messages": msgs}
    if not stream:
        r = httpx.post(f"{OLLAMA_URL}/api/chat", timeout=LLM_TIMEOUT, json=body)
        r.raise_for_status()
        return _clean(r.json()["message"]["content"])
    return httpx.stream("POST", f"{OLLAMA_URL}/api/chat", timeout=LLM_TIMEOUT, json=body)


def _cache_get(con, key):
    if con is None:
        return None
    return con.execute("SELECT text, model FROM llm_cache WHERE key=?", (key,)).fetchone()


def _cache_put(con, key, text):
    if con is not None:
        con.execute("INSERT OR REPLACE INTO llm_cache(key, model, created_at, text) VALUES (?,?,?,?)",
                    (key, OLLAMA_MODEL, datetime.now(timezone.utc).isoformat(), text))
        con.commit()


def explain(kind: str, facts: dict, con=None, lang: str = "ru") -> dict:
    """Generate -> validate -> one retry with feedback -> template fallback. Only validated text is cached.
    lang: "ru" (default) or "uz" (Uzbek Latin): prompt, evidence labels, guard and template follow it."""
    lang = "uz" if lang == "uz" else "ru"
    key = _key(kind, facts, lang)
    row = _cache_get(con, key)
    if row:
        return {"text": row["text"], "engine": row["model"], "cached": True, "checks": "passed"}
    t0 = time.perf_counter()
    try:
        text = _chat(_messages(kind, facts, lang=lang))
        issues = validate(text, facts, lang)
        attempts = 1
        if issues:
            text = _chat(_messages(kind, facts, issues, lang))
            issues = validate(text, facts, lang)
            attempts = 2
    except Exception as e:
        return {"text": template(kind, facts, lang), "engine": "template", "cached": False, "llm_error": type(e).__name__}
    latency = round(time.perf_counter() - t0, 2)
    if issues:
        return {"text": template(kind, facts, lang), "engine": "template", "cached": False, "checks": "failed",
                "issues": issues, "attempts": attempts, "latency_s": latency}
    _cache_put(con, key, text)
    return {"text": text, "engine": OLLAMA_MODEL, "cached": False, "checks": "passed", "attempts": attempts,
            "latency_s": latency}


def explain_stream(kind: str, facts: dict, con=None, lang: str = "ru"):
    """NDJSON events for the UI: {"delta": "..."} while typing, then {"done": true, ...}.

    If the streamed text fails validation, the final event carries "replace" with a validated
    retry (or the template), so the UI swaps it in — users never keep an unchecked answer.
    """
    lang = "uz" if lang == "uz" else "ru"
    key = _key(kind, facts, lang)
    row = _cache_get(con, key)
    if row:
        yield json.dumps({"delta": row["text"]}, ensure_ascii=False) + "\n"
        yield json.dumps({"done": True, "engine": row["model"], "cached": True, "checks": "passed"}) + "\n"
        return
    t0 = time.perf_counter()
    parts: list[str] = []
    first = None
    try:
        with _chat(_messages(kind, facts, lang=lang), stream=True) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line:
                    continue
                d = json.loads(line)
                piece = d.get("message", {}).get("content", "")
                if piece:
                    first = first or round(time.perf_counter() - t0, 2)
                    parts.append(piece)
                    yield json.dumps({"delta": piece}, ensure_ascii=False) + "\n"
                if d.get("done"):
                    break
    except Exception as e:
        yield json.dumps({"done": True, "engine": "template", "replace": template(kind, facts, lang),
                          "llm_error": type(e).__name__}, ensure_ascii=False) + "\n"
        return
    text = _clean("".join(parts))
    issues = validate(text, facts, lang)
    meta = {"done": True, "engine": OLLAMA_MODEL, "first_token_s": first,
            "latency_s": round(time.perf_counter() - t0, 2)}
    if not issues:
        _cache_put(con, key, text)
        yield json.dumps({**meta, "checks": "passed"}) + "\n"
        return
    try:
        fixed = _chat(_messages(kind, facts, issues, lang))
        if not validate(fixed, facts, lang):
            _cache_put(con, key, fixed)
            yield json.dumps({**meta, "checks": "passed_after_retry", "replace": fixed}, ensure_ascii=False) + "\n"
            return
    except Exception:
        pass
    yield json.dumps({**meta, "engine": "template", "checks": "failed", "issues": issues,
                      "replace": template(kind, facts, lang)}, ensure_ascii=False) + "\n"


def warm_up() -> bool:
    """Load the model into VRAM (called on API start) so the first user request is not a 90 s cold start."""
    try:
        httpx.post(f"{OLLAMA_URL}/api/generate", timeout=300, json={
            "model": OLLAMA_MODEL, "prompt": "ok", "stream": False, "keep_alive": "2h", "options": {"num_predict": 1}})
        return True
    except Exception:
        return False


def template(kind: str, f: dict, lang: str = "ru") -> str:
    """Deterministic fallback — same facts, no LLM."""
    if lang == "uz":
        return _template_uz(kind, f)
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
        warn = " Надёжность разложения низкая: для этого товара модель объясняет цену плохо."             if str(f.get("reliability", "")).startswith("низкая") else ""
        return f"Цена изменилась на {f.get('total_change_pct')}% за {f.get('months')} мес. Вклад факторов: {c}.{warn}"
    return "Подробное объяснение недоступно (LLM офлайн). Смотрите числа в карточке сигнала."


FACTOR_UZ = {"trend": "Mahsulotning o'z trendi", "usd": "USD/UZS kursi (MB)", "market": "Oziq-ovqat narxlarining umumiy o'sishi",
             "season": "Mavsumiylik", "unexplained": "Omillar bilan izohlanmagan"}


def _template_uz(kind: str, f: dict) -> str:
    if kind == "promo_check":
        parts = [f"E'lon qilingan chegirma {f.get('claimed_discount_pct')}%, lekin 30 kunlik eng past narxdan "
                 f"({f.get('ref30_min_price')} so'm) haqiqiy chegirma {f.get('real_discount_30_pct')}%."]
        if f.get("pre_promo_hike_pct") is not None and "pre_promo_hike" in f.get("rules", []):
            parts.append(f"Aksiyadan oldingi 45 kunda odatiy narx {f.get('baseline_price')} so'm darajasidan "
                         f"{f['pre_promo_hike_pct']}% ga ko'tarilgan.")
        if "inflated_reference" in f.get("rules", []):
            parts.append(f"Chizilgan {f.get('crossed_price')} so'm narx oldingi 30 kunda qo'llanilmagan "
                         f"(eng yuqorisi {f.get('max_charged_30d')} so'm bo'lgan).")
        parts.append("Signal narx yorliqlari va cheklarni tekshirishni talab qiladi; bu qonun buzilgani haqida xulosa emas.")
        return " ".join(parts)
    if kind == "store_spike":
        return (f"Narx {f.get('window_days')} kunda {f.get('change_pct')}% ga oshdi "
                f"({f.get('price_before')} → {f.get('price_after')} so'm), boshqa do'konlarda o'zgarish medianasi "
                f"{f.get('peers_median_change_pct')}%. O'sish raqobatchilarda takrorlanmagan — xarid narxlari va "
                "asoslarini tekshirish kerak.")
    if kind == "unexplained":
        return (f"Narx bir oyda {f.get('change_pct')}% ga oshdi, kurs, umumiy inflyatsiya va mavsum esa "
                f"{f.get('expected_pct')}% ni izohlaydi. Izohlanmagan qism {f.get('unexplained_pct')}% (z={f.get('z')}). "
                "Yetkazib beruvchilar, logistika va bozordagi sotuvchilar konsentratsiyasini tekshirish kerak.")
    if kind == "decomposition":
        c = ", ".join(f"{FACTOR_UZ.get(x.get('factor'), x['label'])}: {x['pp']:+} f.p." for x in f.get("contributions", []))
        warn = (" Ajratish ishonchliligi past: bu mahsulot uchun model narxni yomon izohlaydi."
                if str(f.get("reliability", "")).startswith("низкая") else "")
        return f"Narx {f.get('months')} oyda {f.get('total_change_pct')}% ga o'zgardi. Omillar hissasi: {c}.{warn}"
    return "Batafsil izoh mavjud emas (LLM oflayn). Signal kartasidagi raqamlarni ko'ring."
