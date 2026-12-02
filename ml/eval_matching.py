"""Evaluate matching on labeled pairs -> data/processed/matching_metrics.json.

Run: python -m ml.eval_matching [--holdout]
--holdout evaluates data/labeled/match_pairs_holdout.csv (independent set, dictionary untouched)
and writes data/processed/matching_metrics_holdout.json.
"""
import argparse
import csv
import json

from backend.app.core import db
from backend.app.core.config import DATA_DIR, PROCESSED_DIR
from backend.app.ingest import canonical_products
from ml import matching


def main(holdout: bool = False) -> dict:
    with db.session() as con:
        canon = matching.build_canon(canonical_products(con))
    src = "match_pairs_holdout.csv" if holdout else "match_pairs.csv"
    out = "matching_metrics_holdout.json" if holdout else "matching_metrics.json"
    with open(DATA_DIR / "labeled" / src, encoding="utf-8") as f:
        pairs = [(r["raw_name"], r["canonical_id"], int(r["label"])) for r in csv.DictReader(f)]
    res = matching.evaluate(pairs, canon)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    (PROCESSED_DIR / out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "errors"}, ensure_ascii=False))
    for e in res["errors"]:
        print("ERR", e["raw"], "->", e["canonical_id"], "label", e["label"], "| got", e["got"]["status"], e["got"]["canonical_id"], e["got"]["score"], e["got"]["reason"])
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--holdout", action="store_true", help="evaluate the independent holdout set")
    main(ap.parse_args().holdout)
