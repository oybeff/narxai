"""Score fake-promo / spike detectors against injected ground truth (demo data) -> data/processed/promo_metrics.json.

Run: python -m ml.eval_promo
NOTE: metrics on SYNTHETIC data prove the detector logic works, not real-world accuracy.
"""
import json

from backend.app.core import db
from backend.app.core.config import PROCESSED_DIR
from ml import promo


def main() -> dict:
    truth = json.loads((PROCESSED_DIR / "demo_truth.json").read_text(encoding="utf-8"))
    with db.session() as con:
        d = db.read_df(con, "SELECT * FROM prices WHERE frequency='daily'")
    fake_true = {(t["store"], t["canonical_id"]) for t in truth if t["type"].startswith("fake_promo")}
    honest_true = {(t["store"], t["canonical_id"]) for t in truth if t["type"] == "honest_promo"}
    # the pre-promo hike is itself a store-only rise, so it is a true spike as well
    spike_true = {(t["store"], t["canonical_id"]) for t in truth
                  if t["type"] in ("unexplained_spike", "fake_promo_prehike")}

    flagged, cleared = set(), set()
    for (store, cid), g in d.groupby(["store", "canonical_id"]):
        for c in promo.analyze_promos(g):
            (flagged if c["verdict"] == "fake" else cleared).add((store, cid))
    spikes = {(s["store"], s["canonical_id"]) for s in promo.store_spikes(d)}

    res = {
        "data": "SYNTHETIC demo stores (is_demo=1)",
        "fake_promo": {"true": len(fake_true), "detected": len(flagged & fake_true),
                       "false_alarms": sorted(map(list, flagged - fake_true)),
                       "honest_promos_cleared": len(cleared & honest_true), "honest_total": len(honest_true)},
        "store_spike": {"true": len(spike_true), "detected": len(spikes & spike_true),
                        "false_alarms": sorted(map(list, spikes - spike_true))},
    }
    (PROCESSED_DIR / "promo_metrics.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return res


if __name__ == "__main__":
    main()
