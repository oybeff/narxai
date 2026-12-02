"""News as HYPOTHESES for price signals (ТЗ: "новости — гипотезы, не доказанная причина").

Pipeline:  collect  (Google News RSS search per product + macro topics; latest RSS of kun.uz,
                     gazeta.uz, spot.uz, uza.uz; manual events list by the economist)
        -> keyword prefilter (price vocabulary RU/UZ)
        -> classify with local Qwen (JSON): relevant? which products? direction? mechanism?
           fallback without LLM: product from the search query, direction from keywords
        -> SQLite table `news`
        -> link to a signal by product + time window (news BEFORE the rise rank higher)

Run:  python -m ml.news              # collect + classify (needs internet; LLM optional)
      python -m ml.news --no-llm     # keyword classification only (fast)
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import ssl
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import httpx

from backend.app.core import db
from backend.app.core.config import DATA_DIR, LLM_TIMEOUT, OLLAMA_MODEL, OLLAMA_URL

SSL_CTX = ssl.create_default_context()
UA = {"User-Agent": "Mozilla/5.0 (NarxAI hackathon price monitor)"}
GNEWS = "https://news.google.com/rss/search"

# canonical_id -> search phrases (RU, UZ). Economist extends this.
PRODUCT_QUERIES: dict[str, list[str]] = {
    "siat-0036": ["цены подсолнечное масло Узбекистан", "растительное масло подорожало Узбекистан"],
    "siat-035": ["хлопковое масло цена Узбекистан"],
    "siat-073": ["цены на сахар Узбекистан"],
    "siat-001": ["цены на рис Узбекистан"],
    "siat-011": ["цены на муку Узбекистан", "пшеница мука цена Узбекистан"],
    "siat-013": ["цены на хлеб Узбекистан"],
    "siat-017": ["цены на мясо Узбекистан", "говядина подорожала Узбекистан"],
    "siat-0020": ["баранина цена Узбекистан"],
    "siat-022": ["цены на курицу Узбекистан"],
    "siat-034": ["цены на яйца Узбекистан"],
    "siat-027": ["цены на молоко Узбекистан"],
    "siat-037": ["сливочное масло цена Узбекистан"],
    "siat-069": ["цены на картофель Узбекистан"],
    "siat-066": ["цены на лук Узбекистан"],
    "siat-063": ["цены на морковь Узбекистан"],
    "siat-058": ["цены на помидоры Узбекистан"],
    "siat-057": ["цены на огурцы Узбекистан"],
    "siat-065": ["цены на чеснок Узбекистан"],
    "siat-010": ["комбикорм корма цена Узбекистан"],
}
MACRO_QUERIES = [
    "тарифы электроэнергия газ Узбекистан повышение",
    "цены на бензин топливо Узбекистан",
    "курс сума девальвация",
    "пошлина на импорт продуктов Узбекистан",
    "Казахстан запрет экспорта продуктов",
    "Россия ограничение экспорта зерна",
    "неурожай засуха Узбекистан",
    "инфляция Узбекистан продукты Центробанк",
]
LATEST_FEEDS = {
    "kun.uz": "https://kun.uz/news/rss",
    "gazeta.uz": "https://www.gazeta.uz/ru/rss/",
    "spot.uz": "https://www.spot.uz/ru/rss/",
    "uza.uz": "https://uza.uz/ru/rss",
}
PRICE_WORDS = re.compile(
    r"цен|подорож|дорож|подешев|дешев|тариф|пошлин|импорт|экспорт|урожа|дефицит|инфляц|курс|"
    r"narx|qimmat|arzon|tarif|bojxona|import|eksport|hosil|taqchil|inflyats", re.I)
UP_WORDS = re.compile(r"подорож|дорож|рост|вырос|повыш|дефицит|запрет|ограничен|неурожа|засух|qimmat|oshdi", re.I)
DOWN_WORDS = re.compile(r"подешев|дешев|сниж|упал|снизил|арзон|arzon|tushdi|избыт", re.I)

SCHEMA = """
CREATE TABLE IF NOT EXISTS news (
  id TEXT PRIMARY KEY, published_at TEXT, title TEXT, url TEXT, source TEXT, origin TEXT, query TEXT,
  relevant INTEGER, scope TEXT, products TEXT, direction TEXT, mechanism TEXT, confidence REAL,
  engine TEXT, collected_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_news_date ON news(published_at);
"""


# ------------------------------------------------------------------ collect
def _parse_rss(content: bytes, origin: str, query: str | None) -> list[dict]:
    out = []
    for it in ET.fromstring(content).findall(".//item"):
        title = (it.findtext("title") or "").strip()
        src = (it.findtext("source") or "").strip()
        if src and title.endswith(f" - {src}"):
            title = title[: -len(src) - 3].strip()
        try:
            pub = parsedate_to_datetime(it.findtext("pubDate")).astimezone(timezone.utc)
        except Exception:
            continue
        out.append({"title": title, "url": (it.findtext("link") or "").strip(),
                    "source": src or origin, "published_at": pub.date().isoformat(),
                    "origin": origin, "query": query})
    return out


def fetch_google(query: str) -> list[dict]:
    r = httpx.get(GNEWS, params={"q": query, "hl": "ru", "gl": "UZ", "ceid": "UZ:ru"}, timeout=25,
                  verify=SSL_CTX, follow_redirects=True, headers=UA)
    r.raise_for_status()
    return _parse_rss(r.content, "google_news", query)


def fetch_latest() -> list[dict]:
    out = []
    for name, url in LATEST_FEEDS.items():
        try:
            r = httpx.get(url, timeout=20, verify=SSL_CTX, follow_redirects=True, headers=UA)
            r.raise_for_status()
            out += _parse_rss(r.content, name, None)
        except Exception as e:
            print(f"  feed {name}: {type(e).__name__}")
    return out


def load_manual() -> list[dict]:
    """Economist's verified events: data/news/events_manual.csv."""
    p = DATA_DIR / "news" / "events_manual.csv"
    if not p.exists():
        return []
    out = []
    with open(p, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out.append({"title": r["title"], "url": r.get("url"), "source": r.get("source") or "manual",
                        "published_at": r["date"], "origin": "manual", "query": None,
                        "manual": {"products": [x for x in (r.get("products") or "").split(";") if x],
                                   "direction": r.get("direction") or "unclear", "note": r.get("note")}})
    return out


def collect(sleep: float = 0.7) -> list[dict]:
    items: list[dict] = []
    for pid, qs in PRODUCT_QUERIES.items():
        for q in qs:
            try:
                got = fetch_google(q)
                for g in got:
                    g["hint_product"] = pid
                items += got
            except Exception as e:
                print(f"  gnews '{q}': {type(e).__name__}")
            time.sleep(sleep)
    for q in MACRO_QUERIES:
        try:
            got = fetch_google(q)
            for g in got:
                g["hint_product"] = "*"
            items += got
        except Exception as e:
            print(f"  gnews '{q}': {type(e).__name__}")
        time.sleep(sleep)
    items += fetch_latest()
    items += load_manual()
    # dedupe by normalized title
    seen, out = set(), []
    for it in items:
        k = re.sub(r"\W+", " ", it["title"].lower()).strip()
        if k and k not in seen:
            seen.add(k)
            it["id"] = hashlib.sha1(k.encode()).hexdigest()[:16]
            out.append(it)
    return out


# ------------------------------------------------------------------ classify
def keyword_classify(it: dict) -> dict:
    t = it["title"]
    if it.get("manual"):
        m = it["manual"]
        return {"relevant": True, "scope": "product" if m["products"] else "macro", "products": m["products"],
                "direction": m["direction"], "mechanism": m.get("note") or "", "confidence": 0.9, "engine": "manual"}
    up, down = bool(UP_WORDS.search(t)), bool(DOWN_WORDS.search(t))
    hint = it.get("hint_product")
    return {"relevant": bool(PRICE_WORDS.search(t)), "scope": "macro" if hint in (None, "*") else "product",
            "products": [hint] if hint and hint != "*" else [],
            "direction": "up" if up and not down else "down" if down and not up else "unclear",
            "mechanism": "", "confidence": 0.4, "engine": "keywords"}


def _classifier_system(catalog: dict[str, str]) -> str:
    """Static part of the prompt (identical for every news item -> Ollama reuses its KV cache)."""
    return (
        "Ты размечаешь новости для мониторинга цен на продукты в Узбекистане.\n"
        "Каталог товаров (id: название): " + "; ".join(f"{k}: {v}" for k, v in sorted(catalog.items())) + ".\n"
        "Для новости ответь JSON:\n"
        '{"relevant": true/false, "scope": "product"|"macro", "products": [id из каталога], '
        '"direction": "up"|"down"|"unclear", "mechanism": "одно короткое предложение: через что влияет на цену", '
        '"confidence": 0..1}\n'
        "relevant=true только если новость может влиять на цены продуктов в Узбекистане. "
        "macro — влияет на многие товары сразу (курс сума, тарифы, топливо, инфляция, пошлины). "
        "Новости о других странах relevant только при явной связи с Узбекистаном (импорт, экспорт, запреты). "
        "Не придумывай: если направление не следует из заголовка, unclear."
    )


def llm_classify(it: dict, catalog: dict[str, str]) -> dict | None:
    msgs = [{"role": "system", "content": _classifier_system(catalog)},
            {"role": "user", "content": f"Новость: «{it['title']}» ({it['source']}, {it['published_at']})"}]
    try:
        r = httpx.post(f"{OLLAMA_URL}/api/chat", timeout=LLM_TIMEOUT, json={
            "model": OLLAMA_MODEL, "stream": False, "think": False, "format": "json", "keep_alive": "2h",
            "options": {"temperature": 0, "num_ctx": 4096},
            "messages": msgs})
        r.raise_for_status()
        d = json.loads(r.json()["message"]["content"])
        prods = [p for p in d.get("products", []) if p in catalog]
        return {"relevant": bool(d.get("relevant")), "scope": d.get("scope") if d.get("scope") in ("product", "macro") else "product",
                "products": prods, "direction": d.get("direction") if d.get("direction") in ("up", "down") else "unclear",
                "mechanism": str(d.get("mechanism") or "")[:300], "confidence": float(d.get("confidence") or 0.5),
                "engine": OLLAMA_MODEL}
    except Exception:
        return None


def _save(rows: list[tuple]) -> None:
    if rows:
        with db.session() as con:
            con.executescript(SCHEMA)
            con.executemany("INSERT OR REPLACE INTO news VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)


def import_manual() -> int:
    """Reload only the economist's list (data/news/events_manual.csv) without re-collecting news."""
    now = datetime.now(timezone.utc).isoformat()
    rows = []
    for it in load_manual():
        k = re.sub(r"\W+", " ", it["title"].lower()).strip()
        c = keyword_classify(it)
        rows.append((hashlib.sha1(k.encode()).hexdigest()[:16], it["published_at"], it["title"], it["url"], it["source"],
                     "manual", None, 1, c["scope"], json.dumps(c["products"]), c["direction"], c["mechanism"],
                     c["confidence"], c["engine"], now))
    with db.session() as con:
        con.executescript(SCHEMA)
    _save(rows)
    return len(rows)


def run(use_llm: bool = True, since: str = "2024-01-01") -> dict:
    now = datetime.now(timezone.utc).isoformat()
    with db.session() as con:
        con.executescript(SCHEMA)
        catalog = dict(con.execute(
            "SELECT DISTINCT canonical_id, name_ru FROM prices WHERE source_id='siat:1327'").fetchall())
        known = {r[0] for r in con.execute("SELECT id FROM news WHERE engine != 'keywords'")}
    print("collecting…")
    items = collect()
    print(f"  {len(items)} unique items")
    stats = {"items": len(items), "llm": 0, "keywords": 0, "relevant": 0, "skipped_known": 0}
    rows = []
    for i, it in enumerate(items):
        if it["id"] in known:
            stats["skipped_known"] += 1
            continue
        c = keyword_classify(it)
        if use_llm and not it.get("manual") and c["relevant"] and it["published_at"] >= since:
            llm = llm_classify(it, catalog)
            if llm:
                # keep the search hint if the LLM found no specific product but agrees it is relevant
                if llm["relevant"] and not llm["products"] and llm["scope"] == "product" and c["products"]:
                    llm["products"] = c["products"]
                c = llm
        stats["llm" if c["engine"] == OLLAMA_MODEL else "keywords"] += 1
        stats["relevant"] += int(c["relevant"])
        rows.append((it["id"], it["published_at"], it["title"], it["url"], it["source"], it["origin"], it.get("query"),
                     int(c["relevant"]), c["scope"], json.dumps(c["products"]), c["direction"], c["mechanism"],
                     c["confidence"], c["engine"], now))
        if len(rows) >= 25:  # save as we go: an interrupted run keeps its work
            _save(rows)
            rows = []
            print(f"  {i + 1}/{len(items)} {stats}", flush=True)
    _save(rows)
    print(stats, flush=True)
    return stats


# ------------------------------------------------------------------ link to signals
FOREIGN_MARKERS = ("рубл", "росси", "казахстан", "тенге", "киргиз", "кыргыз", "украин", "сша", "европ")
UZ_MARKERS = ("узбек", "ўзбек", "o'zbek", "uzbek", "ташкент")


def _is_local(title: str) -> bool:
    """Macro news must be about Uzbekistan: a story on the rouble or Kazakh prices does not explain prices here."""
    t = (title or "").lower()
    return not any(m in t for m in FOREIGN_MARKERS) or any(m in t for m in UZ_MARKERS)


def for_signal(con, product_id: str, period: str, before_days: int = 75, after_days: int = 31, limit: int = 8,
               direction: str = "up", max_macro: int = 2) -> list[dict]:
    """News that could explain a price move of `product_id` in month `period` (YYYY-MM).

    Window: from `before_days` before the month start to `after_days` after it.
    Score = confidence x time weight x specificity x direction match.
      specificity: news about this product (<=3 goods) 1.0, a short list 0.8, a general price review 0.55,
                   Uzbek macro news (LLM-classified only) 0.5; foreign macro news is dropped.
      direction:   same as the move 1.0, unclear 0.7, opposite -> dropped (it cannot explain the move).
    At most `max_macro` general items (macro + price reviews), near-duplicate titles removed, so product news is not crowded out.
    """
    start = datetime.strptime(period[:7] + "-01", "%Y-%m-%d")
    lo, hi = (start - timedelta(days=before_days)).date().isoformat(), (start + timedelta(days=after_days)).date().isoformat()
    try:
        rows = con.execute("SELECT * FROM news WHERE relevant=1 AND published_at BETWEEN ? AND ?", (lo, hi)).fetchall()
    except Exception:
        return []
    opposite = {"up": "down", "down": "up"}.get(direction)
    out = []
    for r in rows:
        prods = json.loads(r["products"] or "[]")
        if product_id in prods:
            n = len(prods)
            kind, relation = (1.0, "товар") if n <= 3 else (0.8, "товар") if n <= 8 else (0.55, "обзор цен")
            if relation == "обзор цен" and not _is_local(r["title"]):
                continue
        elif r["scope"] == "macro" and r["engine"] != "keywords":  # keyword 'macro' is too noisy
            if not _is_local(r["title"]):
                continue
            kind, relation = (0.7 if r["origin"] == "manual" else 0.5), "макро"
        else:
            continue
        nd = r["direction"] or "unclear"
        if opposite and nd == opposite:
            continue
        dm = 1.0 if nd == direction else 0.7
        d = (datetime.fromisoformat(r["published_at"]) - start).days
        tw = 1.0 if -45 <= d <= 15 else 0.7 if d < -45 else 0.5
        out.append({"title": r["title"], "url": r["url"], "source": r["source"], "published_at": r["published_at"],
                    "scope": r["scope"], "direction": nd, "mechanism": r["mechanism"],
                    "relation": relation, "days_from_month_start": d,
                    "score": round((r["confidence"] or 0.5) * tw * kind * dm, 3), "engine": r["engine"],
                    "verified": r["origin"] == "manual"})
    out.sort(key=lambda x: -x["score"])
    res, seen, macro = [], set(), 0
    for it in out:
        key = re.sub(r"\W+", "", it["title"].lower())[:40]
        if key in seen:
            continue
        if it["relation"] != "товар":  # general news (macro or price reviews) share one cap
            if macro >= max_macro:
                continue
            macro += 1
        seen.add(key)
        res.append(it)
        if len(res) >= limit:
            break
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--since", default="2024-01-01", help="LLM-classify only news published since this date")
    ap.add_argument("--manual-only", action="store_true", help="reload data/news/events_manual.csv only")
    a = ap.parse_args()
    if a.manual_only:
        print(f"manual events loaded: {import_manual()}")
    else:
        run(use_llm=not a.no_llm, since=a.since)
