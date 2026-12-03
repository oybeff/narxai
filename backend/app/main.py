"""NarxAI API.  Run:  uvicorn backend.app.main:app --reload --port 8000"""
from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from backend.app.core import db
from backend.app.core.respcache import cached
from backend.app.core.config import (MAD_Z_THRESHOLD, NATIONAL_REGION, PROCESSED_DIR,
                                     UNEXPLAINED_Z_THRESHOLD)
from backend.app.factor_info import FACTOR_INFO, VALUE_FOR_PEOPLE
from ml import anomalies as an
from ml import explain as ex
from ml import factors as fx
from ml import matching
from ml import promo as pr
from ml.index import basket_index
from ml.series import factors as load_factors
from ml.series import monthly_panel, wide

app = FastAPI(title="NarxAI API", version="0.1.0",
              description="Мониторинг цен: индекс, регионы, факторы роста, аномалии, фейковые акции, прогноз.")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# feature routers live in backend/app/api/ — one include line each
from backend.app.api.news import router as news_router  # noqa: E402

app.include_router(news_router)
from backend.app.api.priceguard import router as priceguard_router  # noqa: E402

app.include_router(priceguard_router)
from backend.app.api.imports import router as import_router  # noqa: E402

app.include_router(import_router)
from backend.app.api.signals import router as signals_router  # noqa: E402
from backend.app.signals_store import signal_id  # noqa: E402

app.include_router(signals_router)
from backend.app.api.market import router as market_router  # noqa: E402

app.include_router(market_router)
from backend.app.api.weekly import router as weekly_router  # noqa: E402

app.include_router(weekly_router)
from backend.app.api.stores import router as stores_router  # noqa: E402

app.include_router(stores_router)
from backend.app.collectors.narxstat import current_basket  # noqa: E402
from backend.app.api.maps import router as maps_router  # noqa: E402

app.include_router(maps_router)


# ---------------------------------------------------------------- data cache
@lru_cache(maxsize=1)
def panel() -> pd.DataFrame:
    with db.session() as con:
        return monthly_panel(con)


@lru_cache(maxsize=1)
def fac() -> pd.DataFrame:
    with db.session() as con:
        return load_factors(con)


@lru_cache(maxsize=1)
def products() -> pd.DataFrame:
    p = panel()
    nat = p[p["region"] == NATIONAL_REGION]
    g = nat.groupby("product_id").agg(name_ru=("name_ru", "first"), name_uz=("name_uz", "first"),
                                      unit=("unit", "first"), first=("period", "min"), last=("period", "max"),
                                      n_obs=("price", "size"))
    g["n_regions"] = p.groupby("product_id")["region"].nunique()
    return g.reset_index()


@lru_cache(maxsize=32)
def region_wide(region: str) -> pd.DataFrame:
    return wide(panel()[panel()["region"] == region])


@lru_cache(maxsize=32)
def region_fits(region: str) -> dict:
    return fx.fit_region(region_wide(region), fac())


@lru_cache(maxsize=1)
def sku_daily() -> pd.DataFrame:
    with db.session() as con:
        return db.read_df(con, "SELECT * FROM prices WHERE frequency='daily'")


def _pname(pid: str) -> str:
    row = products()[products()["product_id"] == pid]
    return row["name_ru"].iloc[0] if len(row) else pid


def _unit_label(unit: str) -> str:
    return {"kg": "сум/кг", "l": "сум/л", "pcs": "сум/10 шт"}.get(unit, "сум")


def _check_region(region: str) -> None:
    if region not in set(panel()["region"]):
        raise HTTPException(404, f"region not found: {region}")


def _check_product(pid: str) -> None:
    if pid not in set(products()["product_id"]):
        raise HTTPException(404, f"product not found: {pid}")


def _clean(o: Any) -> Any:
    """JSON-safe: NaN -> None, numpy -> python."""
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        return None if np.isnan(o) else float(o)
    if isinstance(o, np.integer):
        return int(o)
    return o


def _read_json(name: str) -> dict | None:
    p = PROCESSED_DIR / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


# ---------------------------------------------------------------- endpoints
@app.get("/api/health")
def health():
    p = panel()
    with db.session() as con:
        errors = con.execute("SELECT COUNT(*) FROM import_log WHERE status='error' AND "
                             "started_at >= (SELECT MAX(started_at) FROM import_log) || ''").fetchone()[0]
    return {"status": "ok" if len(p) else "no_data", "rows_monthly": int(len(p)),
            "rows_daily_demo": int(len(sku_daily())),
            "last_observation": p["period"].max().strftime("%Y-%m") if len(p) else None,
            "frequency": "monthly (SIAT)", "currency": "UZS", "import_errors_last_run": errors,
            "llm": _llm_status()}


_llm_cache: dict = {}


def _llm_status() -> dict:
    """Ollama reachability, re-checked at most once a minute (a down host cost 2.5 s per /api/health)."""
    import time as _t
    c = _llm_cache.get("s")
    if c is None or _t.time() - c[1] > 60:
        c = (ex.llm_status(), _t.time())
        _llm_cache["s"] = c
    return c[0]


@app.get("/api/sources")
def sources():
    with db.session() as con:
        log = db.read_df(con, """SELECT source_id, MAX(finished_at) AS last_import, status, rows, message
                                 FROM import_log GROUP BY source_id ORDER BY source_id""")
    meta = {
        "siat": {"title": "SIAT (stat.uz) — средние цены на дехканских рынках", "kind": "real",
                 "frequency": "monthly", "url": "https://siat.stat.uz", "license": "открытые данные Госкомстата"},
        "cbu": {"title": "ЦБ Узбекистана — официальный курс USD/UZS", "kind": "real", "frequency": "daily→monthly",
                "url": "https://cbu.uz"},
        "demo": {"title": "СИНТЕТИЧЕСКИЕ цены магазинов (для демонстрации детектора акций)", "kind": "demo",
                 "frequency": "daily", "url": None},
    }
    log["family"] = log["source_id"].str.split(":").str[0]
    return {"sources": meta, "imports": log.to_dict("records")}


@app.get("/api/products")
def get_products():
    p = products().copy()
    p["first"] = p["first"].dt.strftime("%Y-%m")
    p["last"] = p["last"].dt.strftime("%Y-%m")
    p["unit_label"] = p["unit"].map(_unit_label)
    p["in_basket"] = p["product_id"].isin(current_basket()[0])
    return p.to_dict("records")


@app.get("/api/regions")
def get_regions():
    p = panel()
    g = p.groupby("region").agg(n_products=("product_id", "nunique"), last=("period", "max"))
    g["last"] = g["last"].dt.strftime("%Y-%m")
    g["is_national"] = g.index == NATIONAL_REGION
    return g.reset_index().to_dict("records")


@app.get("/api/prices")
def get_prices(product_id: str, region: str = NATIONAL_REGION, date_from: str | None = None):
    _check_product(product_id)
    _check_region(region)
    s = region_wide(region).get(product_id)
    if s is None:
        return {"product_id": product_id, "region": region, "series": [], "status": "no_data"}
    s = s.dropna()
    if date_from:
        s = s[s.index >= pd.Timestamp(date_from)]
    return {"product_id": product_id, "name": _pname(product_id), "region": region,
            "unit_label": _unit_label(products().set_index("product_id").loc[product_id, "unit"]),
            "frequency": "monthly", "source": "SIAT", "currency": "UZS",
            "series": [{"period": t.strftime("%Y-%m"), "price": round(float(v), 1)} for t, v in s.items()]}


@app.get("/api/regions/compare")
def regions_compare(product_id: str, period: str | None = None):
    _check_product(product_id)
    p = panel()
    p = p[p["product_id"] == product_id]
    t = pd.Timestamp(period) if period else p["period"].max()
    cur = p[p["period"] == t]
    prev = p[p["period"] == t - pd.DateOffset(years=1)].set_index("region")["price"]
    nat = cur[cur["region"] == NATIONAL_REGION]["price"]
    nat_v = float(nat.iloc[0]) if len(nat) else float(cur["price"].median())
    rows = []
    for _, r in cur.iterrows():
        rows.append({"region": r["region"], "price": round(float(r["price"]), 1),
                     "vs_national_pct": round((r["price"] / nat_v - 1) * 100, 1),
                     "yoy_pct": round((r["price"] / prev[r["region"]] - 1) * 100, 1) if r["region"] in prev else None})
    return {"product_id": product_id, "name": _pname(product_id), "period": t.strftime("%Y-%m"),
            "national_price": round(nat_v, 1), "regions": sorted(rows, key=lambda x: -x["price"])}


@app.get("/api/index")
@cached
def get_index(region: str = NATIONAL_REGION, base_period: str | None = None):
    _check_region(region)
    basket, bmeta = current_basket()
    idx = basket_index(region_wide(region), basket, base_period)
    if idx.empty:
        return {"region": region, "status": "unavailable", "reason": "basket not observed"}
    series = [{"period": r["period"].strftime("%Y-%m"), "index": r["index"], "coverage": r["coverage"],
               "n_items": r["n_items"]} for _, r in idx.iterrows()]
    last = series[-1]
    yoy = next((s for s in series if s["period"] == (pd.Timestamp(last["period"]) - pd.DateOffset(years=1)).strftime("%Y-%m")), None)
    return {"region": region, "base_period": idx.attrs["base_period"], "frequency": "monthly",
            "note": "Внутренний индекс фиксированной корзины (индекс Лоу) на ценах SIAT, веса — официальная "
                    "потребительская корзина NarxStat. Не официальный ИПЦ.",
            "basket_source": bmeta,
            "basket": [{"product_id": k, "name": _pname(k), "weight": v} for k, v in basket.items()],
            "last": last, "yoy_pct": round((last["index"] / yoy["index"] - 1) * 100, 2) if yoy else None,
            "series": series}


@app.get("/api/index/regions")
@cached
def index_by_region(months: int = 12):
    out = []
    for reg in sorted(set(panel()["region"])):
        idx = basket_index(region_wide(reg), current_basket()[0])
        if len(idx) <= months:
            continue
        a, b = idx.iloc[-1 - months], idx.iloc[-1]
        out.append({"region": reg, "change_pct": round((b["index"] / a["index"] - 1) * 100, 2),
                    "from": a["period"].strftime("%Y-%m"), "to": b["period"].strftime("%Y-%m"),
                    "coverage": b["coverage"]})
    return sorted(out, key=lambda x: -x["change_pct"])


@app.get("/api/factors")
def get_factors(product_id: str, region: str = NATIONAL_REGION, months: int = Query(12, ge=3, le=60)):
    _check_product(product_id)
    _check_region(region)
    fr = region_fits(region).get(product_id)
    if fr is None:
        return {"status": "unavailable", "reason": "недостаточно истории (нужно ≥ 30 месячных изменений)"}
    dec = fx.decompose(fr, months)
    c = fr.coefs[max(fr.coefs)]
    tail = fr.frame.tail(months)
    monthly = [{"period": t.strftime("%Y-%m"), "change_pct": round((np.exp(r["r"]) - 1) * 100, 2),
                "expected_pct": round((np.exp(r["pred"]) - 1) * 100, 2), "z": round(float(r["z"]), 2),
                **{k: round(float(r[f"contrib_{k}"]) * 100, 2) for k in fx.FACTOR_LABELS}} for t, r in tail.iterrows()]
    return _clean({"status": "ok", "product_id": product_id, "name": _pname(product_id), "region": region,
                   "decomposition": dec, "monthly": monthly,
                   "elasticities": {"usd": round(c["usd0"] + c["usd1"], 3), "market": round(c["market"], 3),
                                    "season": round(c["season"], 3), "trend_monthly_pct": round(c["trend"] * 100, 3)},
                   "model_quality": {"oos_r2_region_all_products": fx.pooled_r2(region_fits(region)),
                                     "oos_r2_this_product": dec["model_fit_r2_oos"] if dec else None},
                   "model": "Ridge-OLS на Δlog цены (сезонность — фиксированное смещение), "
                            "переобучение ежегодно только на прошлых данных"})


@app.get("/api/factors/info")
def factors_info():
    return {"factors": FACTOR_INFO, "value": VALUE_FOR_PEOPLE}


@app.get("/api/anomalies")
@cached
def get_anomalies(region: str = NATIONAL_REGION, months: int = Query(12, ge=1, le=60),
                  types: str = "unexplained,price_jump,regional_outlier"):
    _check_region(region)
    p = panel()
    since = p["period"].max() - pd.DateOffset(months=months - 1)
    want = set(types.split(","))
    out: list[dict] = []
    if "unexplained" in want:
        for pid, fr in region_fits(region).items():
            for s in fx.unexplained_signals(fr, UNEXPLAINED_Z_THRESHOLD, since):
                out.append({"type": "unexplained", "product_id": pid, "region": region, **s})
    if "price_jump" in want:
        for s in an.price_jumps(region_wide(region), MAD_Z_THRESHOLD, since):
            out.append({**s, "region": region})
    if "regional_outlier" in want and region == NATIONAL_REGION:
        out += an.regional_outliers(p, MAD_Z_THRESHOLD, since, NATIONAL_REGION)
    # one card per (type, product, region) episode: keep latest month, count flagged months
    episodes: dict[tuple, dict] = {}
    for s in sorted(out, key=lambda x: x["period"]):
        k = (s["type"], s["product_id"], s.get("region"))
        prev = episodes.get(k)
        s["months_flagged"] = (prev["months_flagged"] + 1) if prev else 1
        s["first_flagged"] = prev["first_flagged"] if prev else s["period"]
        episodes[k] = s
    out = list(episodes.values())
    for s in out:
        s["name"] = _pname(s["product_id"])
        s["source"] = "SIAT monthly"
        s["severity"] = "high" if abs(s.get("z", 0)) >= 6 else "medium"
        s["id"] = signal_id(s["type"], s["product_id"], s.get("region"), s["period"])  # same id as /api/signals
    out.sort(key=lambda s: (s["period"], abs(s.get("z", 0))), reverse=True)
    return _clean({"region": region, "since": since.strftime("%Y-%m"),
                   "thresholds": {"mad_z": MAD_Z_THRESHOLD, "unexplained_z": UNEXPLAINED_Z_THRESHOLD},
                   "disclaimer": "Сигнал требует проверки специалистом и не является выводом о нарушении закона.",
                   "count": len(out), "signals": out})


@app.get("/api/forecast")
def get_forecast(product_id: str, region: str = NATIONAL_REGION):
    _check_product(product_id)
    _check_region(region)
    with db.session() as con:
        try:
            f = db.read_df(con, "SELECT * FROM forecasts WHERE product_id=? AND region=? ORDER BY period",
                           (product_id, region))
        except Exception:
            f = pd.DataFrame()
    metrics = _read_json("forecast_metrics.json")
    if f.empty:
        return {"status": "unavailable", "reason": "модель не обучена или мало истории: запустите python -m ml.train"}
    hist = region_wide(region)[product_id].dropna().tail(36)
    model = f[f["kind"] == "model"]
    scen = {k: g[["period", "p50", "p10", "p90"]].round(0).to_dict("records")
            for k, g in f[f["kind"] == "scenario"].groupby("scenario")}
    return _clean({"status": "ok", "product_id": product_id, "name": _pname(product_id), "region": region,
                   "unit_label": _unit_label(products().set_index("product_id").loc[product_id, "unit"]),
                   "history": [{"period": t.strftime("%Y-%m"), "price": round(float(v), 1)} for t, v in hist.items()],
                   "forecast": model[["period", "horizon", "method", "p50", "p10", "p90"]].round(0).to_dict("records"),
                   "scenarios": scen,
                   "scenario_labels": {"base": "Базовый: тренд 3 лет продолжается",
                                       "devaluation": "Девальвация: USD/UZS +20% в год",
                                       "high_infl": "Высокая инфляция: +5 п.п. в год к общему росту цен"},
                   "metrics": metrics,
                   "note": "1–12 мес: модель, проверенная backtest (интервал p10–p90 по ошибкам). "
                           "13–36 мес: сценарии, а не прогноз — точность не проверена."})


@app.get("/api/promo")
def get_promo():
    d = sku_daily()
    if d.empty:
        return {"status": "unavailable", "reason": "нет дневных SKU-данных магазинов"}
    checks = []
    for (store, cid), g in d.groupby(["store", "canonical_id"]):
        for c in pr.analyze_promos(g):
            checks.append({**c, "id": signal_id("promo_check", cid, store, c["promo_start"][:7]),
                           "store": store, "canonical_id": cid, "name": _pname(cid),
                           "name_raw": g["name_raw"].iloc[0], "is_demo": bool(g["is_demo"].max())})
    spikes = [{**s, "id": signal_id("store_spike", s["canonical_id"], s["store"], s["date"][:7]),
               "name": _pname(s["canonical_id"]), "is_demo": True} for s in pr.store_spikes(d)]
    return _clean({"status": "ok", "is_demo": bool(d["is_demo"].max()),
                   "rule": "Скидка считается от минимальной цены за 30 дней до акции (EU Omnibus 2019/2161, ст. 6a)",
                   "promo_checks": sorted(checks, key=lambda c: {"fake": 0, "suspicious": 1, "ok": 2}[c["verdict"]]),
                   "store_spikes": spikes, "detection_metrics": _read_json("promo_metrics.json")})


@app.get("/api/sku")
def get_sku(canonical_id: str):
    d = sku_daily()
    d = d[d["canonical_id"] == canonical_id]
    if d.empty:
        raise HTTPException(404, "no SKU data")
    out = {}
    for store, g in d.groupby("store"):
        out[store] = g.sort_values("observed_at")[["observed_at", "price_uzs", "regular_price_uzs", "price_type"]] \
            .to_dict("records")
    return _clean({"canonical_id": canonical_id, "name": _pname(canonical_id), "is_demo": True, "stores": out})


class MatchIn(BaseModel):
    name: str


@app.post("/api/match")
def post_match(body: MatchIn):
    canon = matching.build_canon(products()[["product_id", "name_ru", "name_uz", "unit"]]
                                 .rename(columns={"product_id": "canonical_id"}).to_dict("records"))
    r = matching.match(body.name, canon)
    return {**r.__dict__, "name": _pname(r.canonical_id) if r.canonical_id else None,
            "normalized": matching.normalize(body.name)}


@app.get("/api/metrics")
def get_metrics():
    m = _read_json("matching_metrics.json") or {}
    return {"matching": {k: v for k, v in m.items() if k != "errors"},
            "forecast": _read_json("forecast_metrics.json"), "promo": _read_json("promo_metrics.json"),
            "llm": _read_json("llm_metrics.json")}


class ExplainIn(BaseModel):
    kind: str
    facts: dict
    lang: str = "ru"  # "ru" | "uz" (Uzbek Latin)


def _enrich(kind: str, facts: dict, con) -> dict:
    """Attach news hypotheses to price-move signals (never as proof)."""
    facts = dict(facts)
    if kind in ("unexplained", "price_jump", "regional_outlier") and facts.get("product_id") and facts.get("period"):
        from ml.news import for_signal

        move = facts.get("direction") or ("down" if (facts.get("unexplained_pct") or 0) < 0 else "up")
        hyp = for_signal(con, facts["product_id"], facts["period"], limit=3, direction=move)
        facts["news_hypotheses"] = [f"{h['published_at']}, {h['source']}: {h['title']}"
                                    + (f" (механизм: {h['mechanism']})" if h.get("mechanism") else "") for h in hyp]
        facts["news_hypotheses"] = facts["news_hypotheses"] or ["подходящих новостей за период не найдено"]
    return facts


@app.post("/api/explain")
def post_explain(body: ExplainIn):
    with db.session() as con:
        facts = _enrich(body.kind, body.facts, con)
        res = ex.explain(body.kind, facts, con, lang=body.lang)
        res["news_hypotheses"] = facts.get("news_hypotheses")
        return res


@app.post("/api/explain/stream")
def post_explain_stream(body: ExplainIn):
    """NDJSON stream: {"delta"} chunks, then {"done", "checks", "replace"?}. First words in ~0.5 s."""
    def gen():
        con = db.connect()
        try:
            facts = _enrich(body.kind, body.facts, con)
            if facts.get("news_hypotheses"):
                yield json.dumps({"news_hypotheses": facts["news_hypotheses"]}, ensure_ascii=False) + "\n"
            yield from ex.explain_stream(body.kind, facts, con, lang=body.lang)
        finally:
            con.close()
    return StreamingResponse(gen(), media_type="application/x-ndjson")


@app.on_event("startup")
def _warm_llm() -> None:
    import threading

    threading.Thread(target=ex.warm_up, daemon=True).start()

    def _warm_data():  # build the heavy in-memory caches before the first visitor
        current_basket()  # live NarxStat basket (8 s timeout, built-in copy otherwise)
        panel(), products(), sku_daily()
        region_fits(NATIONAL_REGION)
        get_anomalies(region=NATIONAL_REGION, months=12, types="unexplained,price_jump,regional_outlier")
        # the heavy dashboard answers, computed once so the first visitor does not wait
        from backend.app.api import market as _mk, stores as _st, weekly as _wk
        for f in (get_index, index_by_region, _mk.supply_overview, _mk.inflation, _mk.world_overview,
                  _mk.neighbours_overview, _mk.rise_flags, _wk.weekly_latest, _wk.weekly_anomalies, _st.snapshot):
            try:
                f()
            except Exception as e:  # a missing optional source must not stop the warm-up
                print(f"warm-up {f.__name__}: {type(e).__name__}: {e}")

    threading.Thread(target=_warm_data, daemon=True).start()

    from backend.app import scheduler

    scheduler.start()  # automatic daily import (SIAT + CPI + CBU)


# ---------------------------------------------------------------- dashboard (built frontend)
# `cd frontend && npm run build` -> the whole UI is served from this API on the same port,
# so one link (http://<server>:8000/) opens the dashboard for the team over Tailscale.
from pathlib import Path as _Path  # noqa: E402

from fastapi.responses import FileResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

_DIST = _Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _DIST.exists():
    app.mount("/assets", StaticFiles(directory=_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def _spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "unknown API endpoint")
        f = _DIST / path
        if path and f.is_file():
            return FileResponse(f)
        # index.html must never be cached: after a deploy the browser has to pick up the new
        # hashed /assets bundle, otherwise teammates keep seeing the old site
        return FileResponse(_DIST / "index.html", headers={"Cache-Control": "no-cache, no-store, must-revalidate"})
