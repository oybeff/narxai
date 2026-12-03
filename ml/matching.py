"""Product matching: raw store/marketplace names (RU / UZ-Latin / UZ-Cyrillic) -> canonical SIAT product.

Pipeline:  normalize (lower, translit to Latin, expand abbreviations, strip noise)
        -> extract pack size + unit class (mass / volume / count)
        -> RapidFuzz similarity against every alias of every canonical product
        -> hard guards: unit class must agree, grade (высший/первый) must agree
        -> decision: score >= ACCEPT -> match, REVIEW..ACCEPT -> manual review, else none.
Optional: bge-m3 embeddings via local Ollama to re-rank the review band.

Rule from the ТЗ: never merge incompatible goods — guards win over similarity.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from rapidfuzz import fuzz

ACCEPT = 86.0
REVIEW = 72.0

DICT_PATH = Path(__file__).resolve().parents[1] / "data" / "dictionary" / "aliases.json"

_CYR2LAT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "j", "з": "z", "и": "i",
    "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t",
    "у": "u", "ф": "f", "х": "x", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "", "ы": "i", "ь": "",
    "э": "e", "ю": "yu", "я": "ya", "ў": "o'", "қ": "q", "ғ": "g'", "ҳ": "h",
}

UNIT_RE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(кг|kg|килограмм|гр|г|gr|g|л|l|litr|литр|литра|мл|ml|шт|штук|dona|ta)\b",
    re.IGNORECASE,
)
UNIT_CLASS = {
    "кг": ("mass", 1000), "kg": ("mass", 1000), "килограмм": ("mass", 1000),
    "гр": ("mass", 1), "г": ("mass", 1), "gr": ("mass", 1), "g": ("mass", 1),
    "л": ("volume", 1000), "l": ("volume", 1000), "litr": ("volume", 1000), "литр": ("volume", 1000),
    "литра": ("volume", 1000), "мл": ("volume", 1), "ml": ("volume", 1),
    "шт": ("count", 1), "штук": ("count", 1), "dona": ("count", 1), "ta": ("count", 1),
}
CANON_UNIT_CLASS = {"kg": "mass", "l": "volume", "pcs": "count"}


@dataclass
class Canon:
    canonical_id: str
    name_ru: str
    unit: str  # kg | l | pcs
    aliases_norm: list[str] = field(default_factory=list)


@dataclass
class MatchResult:
    canonical_id: str | None
    score: float
    status: str  # match | review | none
    reason: str
    candidate: str | None = None
    unit_class: str | None = None
    qty_base: float | None = None  # grams / ml / pieces


@lru_cache(maxsize=1)
def _dictionary() -> dict:
    return json.loads(DICT_PATH.read_text(encoding="utf-8"))


def translit(s: str) -> str:
    return "".join(_CYR2LAT.get(ch, ch) for ch in s)


_LAT2CYR = str.maketrans("aceopxykmthb", "асеорхукмтнв")
_MIXED_RE = re.compile(r"\w+")


def _fold_lookalikes(s: str) -> str:
    """'cгущенное' (Latin 'c' inside a Cyrillic word) -> 'сгущенное'. Only words with both scripts."""
    def fix(m: re.Match) -> str:
        w = m.group(0)
        if re.search(r"[a-z]", w) and re.search(r"[а-яёўқғҳ]", w):
            return w.translate(_LAT2CYR)
        return w
    return _MIXED_RE.sub(fix, s)


def _clean(s: str) -> str:
    s = _fold_lookalikes(s.lower()).replace("ё", "е")
    s = re.sub(r"[ʻʼ’‘`´]", "'", s)
    d = _dictionary()
    for k, v in sorted(d["abbreviations"].items(), key=lambda kv: -len(kv[0])):
        s = s.replace(k, f" {v} ")
    return s


def extract_unit(raw: str) -> tuple[str | None, float | None]:
    s = _clean(raw)
    if "десят" in s:
        return "count", 10.0
    m = UNIT_RE.search(s)
    if not m:
        if re.search(r"\b(кг|kg)\b", s):
            return "mass", 1000.0
        if re.search(r"\b(литр|litr)\b", s):
            return "volume", 1000.0
        return None, None
    qty = float(m.group(1).replace(",", "."))
    cls, mult = UNIT_CLASS[m.group(2).lower()]
    return cls, qty * mult


def grade(s: str) -> str | None:
    s = _clean(s)
    for g, markers in _dictionary()["grade_markers"].items():
        if any(mk in s for mk in markers):
            return g
    return None


def normalize(raw: str) -> str:
    s = _clean(raw)
    s = UNIT_RE.sub(" ", s)
    s = re.sub(r"\(.*?\)", " ", s)
    for w in sorted(_dictionary()["noise_words"], key=len, reverse=True):
        s = s.replace(w, " ")
    s = re.sub(r"\b(кг|kg|л|l|литр|litr|шт|dona)\b", " ", s)
    s = re.sub(r"[^\w' ]+", " ", s)
    s = translit(s)
    return re.sub(r"\s+", " ", s).strip()


def build_canon(products: list[dict]) -> list[Canon]:
    """products: [{canonical_id, name_ru, name_uz, unit}] (from SIAT)."""
    extra = _dictionary()["aliases"]
    out = []
    for p in products:
        names = [p["name_ru"], p.get("name_uz") or ""] + extra.get(p["canonical_id"], [])
        norm = sorted({normalize(n) for n in names if n and normalize(n)})
        out.append(Canon(p["canonical_id"], p["name_ru"], p.get("unit") or "kg", norm))
    return out


@lru_cache(maxsize=1)
def _vocab() -> frozenset:
    """Every token of every alias (for the Uzbek possessive-suffix fold below)."""
    d = _dictionary()
    toks = set()
    for names in d["aliases"].values():
        for n in names:
            toks.update(normalize(n).split())
    return frozenset(toks)


def _fold_suffix(q: str, vocab: frozenset) -> str:
    """Uzbek possessive / izofa suffix: 'tuxumi' -> 'tuxum', 'uni' -> 'un', 'sharbati' -> 'sharbat'
    — only when the bare stem is a known alias word, so ordinary words are never cut."""
    out = []
    for t in q.split():
        if t not in vocab:
            for suf in ("si", "i"):
                if t.endswith(suf) and len(t) - len(suf) >= 2 and t[: -len(suf)] in vocab:
                    t = t[: -len(suf)]
                    break
        out.append(t)
    return " ".join(out)


def _blocked(raw_clean: str, q_tokens: set[str], c: Canon, alias: str) -> str | None:
    """Category guards (J1 defects): different product type, raw vs processed good."""
    d = _dictionary()
    for mk in d.get("other_product_markers", []):
        hit = re.search(r"(?<![\w'])" + re.escape(mk), raw_clean) or re.search(r"(?<![\w'])" + re.escape(translit(mk)), translit(raw_clean))
        if hit and translit(mk) not in alias:
            return f"different product: '{mk}'"
    for w in d.get("processed_forms", {}).get(c.canonical_id, []):
        tw = translit(w)
        if tw in q_tokens and tw not in alias.split():
            return f"processed form '{w}' is not the raw product {c.name_ru}"
    return None


def match(raw: str, canon: list[Canon]) -> MatchResult:
    q = _fold_suffix(normalize(raw), _vocab())
    ucls, qty = extract_unit(raw)
    g = grade(raw)
    if not q:
        return MatchResult(None, 0.0, "none", "empty name after normalization")
    raw_clean = _clean(raw)
    q_tokens = set(q.split())
    scored: list[tuple[float, Canon, str]] = []
    for c in canon:
        best_c: tuple[float, str] = (0.0, "")
        for a in c.aliases_norm:
            sc = max(fuzz.token_set_ratio(q, a), fuzz.ratio(q, a))
            # a query that only shares a generic head word ("масло") must not score high
            if fuzz.token_set_ratio(q, a) == 100 and len(a.split()) > len(q.split()) and len(q.split()) == 1:
                sc = min(sc, 80.0)
            if sc > best_c[0]:
                best_c = (sc, a)
        if best_c[0] > 0:
            scored.append((best_c[0], c, best_c[1]))
    if not scored:
        return MatchResult(None, 0.0, "none", "no candidates")
    scored.sort(key=lambda x: -x[0])
    first_reject: MatchResult | None = None
    mass_ok = set(_dictionary().get("mass_as_volume", []))
    for score, c, alias in scored:
        if score < REVIEW:
            break
        why = _blocked(raw_clean, q_tokens, c, alias)
        if why:
            first_reject = first_reject or MatchResult(None, score, "none", why, c.canonical_id, ucls, qty)
            continue
        # hard guards — never merge incompatible goods; a compatible lower candidate may still match
        cu = CANON_UNIT_CLASS.get(c.unit)
        if ucls and cu != ucls and not (ucls == "mass" and cu == "volume" and c.canonical_id in mass_ok):
            first_reject = first_reject or MatchResult(None, score, "none", f"unit mismatch: {ucls} vs {c.unit}",
                                                       c.canonical_id, ucls, qty)
            continue
        cg = grade(c.name_ru)
        if cg and g and cg != g:
            first_reject = first_reject or MatchResult(None, score, "none", f"grade mismatch: {g} vs {cg}",
                                                       c.canonical_id, ucls, qty)
            continue
        if cg and not g and score < 100:
            score = min(score, REVIEW + 5)  # grade unknown -> human check
        status = "match" if score >= ACCEPT else "review" if score >= REVIEW else "none"
        if ucls == "mass" and cu == "volume":  # milk sold by weight (~1 g per ml): only with a fat %
            ucls = "volume"            # printed, otherwise "milk 1 kg" may be powder -> human check
            if not re.search(r"\d+(?:[.,]\d+)?\s*%", raw):
                score = min(score, REVIEW + 5)
                status = "review"
        return MatchResult(c.canonical_id if status != "none" else None, round(score, 1), status,
                           f"best alias '{alias}'", c.canonical_id, ucls, qty)
    if first_reject:
        return first_reject
    score, c, alias = scored[0]
    return MatchResult(None, round(score, 1), "none", f"best alias '{alias}' below threshold", c.canonical_id, ucls, qty)


def evaluate(pairs: list[tuple[str, str, int]], canon: list[Canon]) -> dict:
    """pairs: (raw_name, canonical_id, label 1=same product / 0=different). 'review' counts as not matched."""
    tp = fp = fn = tn = 0
    errors = []
    for raw, cid, label in pairs:
        r = match(raw, canon)
        pred = r.status == "match" and r.canonical_id == cid
        if pred and label:
            tp += 1
        elif pred and not label:
            fp += 1
            errors.append({"raw": raw, "canonical_id": cid, "label": label, "got": r.__dict__})
        elif not pred and label:
            fn += 1
            errors.append({"raw": raw, "canonical_id": cid, "label": label, "got": r.__dict__})
        else:
            tn += 1
    p = tp / (tp + fp) if tp + fp else 0.0
    rcl = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * p * rcl / (p + rcl) if p + rcl else 0.0
    return {"n": len(pairs), "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": round(p, 3), "recall": round(rcl, 3), "f1": round(f1, 3), "errors": errors}


def embed_similarity(a: str, b: str) -> float | None:
    """Optional: cosine similarity via local bge-m3 (Ollama). None if Ollama is unreachable."""
    try:
        import httpx
        import numpy as np

        from backend.app.core.config import OLLAMA_EMBED_MODEL, OLLAMA_URL

        r = httpx.post(f"{OLLAMA_URL}/api/embed", json={"model": OLLAMA_EMBED_MODEL, "input": [a, b]}, timeout=30)
        r.raise_for_status()
        e = np.array(r.json()["embeddings"], dtype=float)
        return float(e[0] @ e[1] / (np.linalg.norm(e[0]) * np.linalg.norm(e[1])))
    except Exception:
        return None
