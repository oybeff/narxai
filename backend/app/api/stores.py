"""Real store snapshots (J3, data/stores/*.csv) vs the SIAT market level. Contract: docs/DATA.md."""
from __future__ import annotations

from fastapi import APIRouter

from backend.app.core import db
from backend.app.core.respcache import cached
from ml import matching
from ml import store_check as sc

router = APIRouter(prefix="/api/stores", tags=["stores"])
DISCLAIMER = ("Один срез цен: правило 30 дней (Omnibus) по нему проверить нельзя. Супермаркет дороже "
              "дехканского рынка — это нормально; сигнал только в соотношении. Требует проверки специалистом.")


def _main():
    from backend.app import main
    return main


@router.get("/snapshot")
@cached
def snapshot(region: str = "г. Ташкент"):
    m = _main()
    with db.session() as con:
        st = db.read_df(con, "SELECT * FROM prices WHERE frequency='snapshot' AND is_demo=0 AND region=?", (region,))
    if st.empty:
        return {"status": "no_data", "items": [], "disclaimer": DISCLAIMER}
    st["match_status"] = st["match_score"].map(lambda s: "match" if s >= matching.ACCEPT else "review")
    p = m.panel()
    p = p[p["region"] == region].sort_values("period")
    last = p.groupby("product_id").tail(1)
    market = {r.product_id: (float(r.price), r.period.strftime("%Y-%m")) for r in last.itertuples()}
    pr = m.products()
    names = dict(zip(pr["product_id"], pr["name_ru"]))
    items = sc.compare(st, market, names)
    return m._clean({
        "source": "korzinka.uz, публичный каталог (сбор Джавохира, J3); рынок — SIAT, месячные цены",
        "region": region, "is_demo": False, "observed_at": sorted(st["observed_at"].unique().tolist()),
        "rows_total": int(len(st)), "rows_matched": len(items),
        "rows_unmatched": int(len(st)) - len(items),
        "flag_rule": f"старая цена ≥ {sc.OLD_MIN}× рынка И цена по акции ≤ {sc.PROMO_MAX}× рынка",
        "flagged": sum(1 for x in items if x["flag"]), "items": items, "disclaimer": DISCLAIMER})
