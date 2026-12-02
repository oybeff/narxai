"""Pre-generate LLM explanations for everything the demo shows + measure LLM quality and speed.

Industry pattern: compute offline what can be computed offline, stream the rest.
- Every signal (all regions, last 12 months), every promo check / store spike and the
  factor decomposition of each basket product get a validated explanation in `llm_cache`,
  so the UI opens them instantly.
- The same run is the LLM evaluation: share of answers passing the guard (numbers from facts,
  currency, no legal claims) on the first try / after retry, and latency p50 / p95.

Run:  python -m ml.precompute            (needs Ollama; ~1-3 s per item when warm)
      python -m ml.precompute --limit 20 (quick check)
"""
from __future__ import annotations

import argparse
import json
import time

import numpy as np

from backend.app.core import db
from backend.app.core.config import NATIONAL_REGION, PROCESSED_DIR
from ml import explain as ex


def jobs(limit: int | None) -> list[tuple[str, dict]]:
    from fastapi.testclient import TestClient

    from backend.app.main import app
    from ml.index import DEFAULT_BASKET

    c = TestClient(app)
    out: list[tuple[str, dict]] = []
    promo = c.get("/api/promo").json()
    out += [("promo_check", p) for p in promo.get("promo_checks", [])]
    out += [("store_spike", s) for s in promo.get("store_spikes", [])]
    for reg in [r["region"] for r in c.get("/api/regions").json()]:
        out += [(s["type"], s) for s in c.get("/api/anomalies", params={"region": reg, "months": 12}).json()["signals"]]
    for pid in DEFAULT_BASKET:
        f = c.get("/api/factors", params={"product_id": pid, "region": NATIONAL_REGION, "months": 12}).json()
        if f.get("decomposition"):
            out.append(("decomposition", {"name": f["name"], "region": f["region"], **f["decomposition"]}))
    seen, uniq = set(), []
    for k, f in out:  # national + regional lists overlap on regional_outlier
        key = (k, json.dumps(f, sort_keys=True, ensure_ascii=False))
        if key not in seen:
            seen.add(key)
            uniq.append((k, f))
    return uniq[:limit] if limit else uniq


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    from backend.app.main import _enrich

    if not ex.warm_up():
        print("Ollama недоступна — нечего предрасчитывать")
        return
    todo = jobs(a.limit)
    print(f"{len(todo)} explanations to prepare")
    stats = {"total": 0, "cached": 0, "first_try": 0, "after_retry": 0, "failed": 0, "llm_error": 0}
    lat, issues = [], {}
    with db.session() as con:
        for i, (kind, facts) in enumerate(todo, 1):
            facts = _enrich(kind, facts, con)
            t0 = time.perf_counter()
            r = ex.explain(kind, facts, con)
            stats["total"] += 1
            if r.get("cached"):
                stats["cached"] += 1
            elif r.get("llm_error"):
                stats["llm_error"] += 1
            elif r.get("checks") == "failed":
                stats["failed"] += 1
                for it in r.get("issues", []):
                    issues[it.split(":")[0]] = issues.get(it.split(":")[0], 0) + 1
            else:
                stats["first_try" if r.get("attempts") == 1 else "after_retry"] += 1
                lat.append(time.perf_counter() - t0)
            if i % 10 == 0:
                print(f"  {i}/{len(todo)} {stats}")
    gen = stats["first_try"] + stats["after_retry"] + stats["failed"]
    res = {
        "model": ex.OLLAMA_MODEL, "measured_at": time.strftime("%Y-%m-%d %H:%M"), **stats,
        # share of ALL explanations that end up validated (cached ones passed the check earlier)
        "validated_share_total": round((stats["cached"] + stats["first_try"] + stats["after_retry"]) / stats["total"], 3)
        if stats["total"] else None,
        "pass_rate_first_try": round(stats["first_try"] / gen, 3) if gen else None,
        "pass_rate_with_retry": round((stats["first_try"] + stats["after_retry"]) / gen, 3) if gen else None,
        "latency_p50_s": round(float(np.percentile(lat, 50)), 2) if lat else None,
        "latency_p95_s": round(float(np.percentile(lat, 95)), 2) if lat else None,
        "failure_reasons": issues,
        "note": "Проверка: каждое число ответа есть в фактах, валюта — сум, нет утверждений о нарушении. "
                "Не прошедшие проверку ответы заменяются шаблоном и не кешируются.",
    }
    (PROCESSED_DIR / "llm_metrics.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
