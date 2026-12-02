"""Evaluate matching on labeled pairs -> data/processed/matching_metrics.json.  Run: python -m ml.eval_matching"""
import csv
import json

from backend.app.core import db
from backend.app.core.config import DATA_DIR, PROCESSED_DIR
from backend.app.ingest import canonical_products
from ml import matching


def main() -> dict:
    with db.session() as con:
        canon = matching.build_canon(canonical_products(con))
    with open(DATA_DIR / "labeled" / "match_pairs.csv", encoding="utf-8") as f:
        pairs = [(r["raw_name"], r["canonical_id"], int(r["label"])) for r in csv.DictReader(f)]
    res = matching.evaluate(pairs, canon)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    (PROCESSED_DIR / "matching_metrics.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "errors"}, ensure_ascii=False))
    for e in res["errors"]:
        print("ERR", e["raw"], "->", e["canonical_id"], "label", e["label"], "| got", e["got"]["status"], e["got"]["canonical_id"], e["got"]["score"], e["got"]["reason"])
    return res


if __name__ == "__main__":
    main()
