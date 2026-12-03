"""J11: second independent holdout for product matching, from a different source (olcha.uz), labelled
without looking at the alias dictionary.

    python analytics/matching/build_holdout2.py TITLES.tsv   # rebuild the CSV from fetched titles (slug, lang, title)
    python analytics/matching/build_holdout2.py --eval       # evaluate the existing CSV

Source: product page titles on olcha.uz (robots.txt allows /ru/product/view and /uz/product/view), fetched on 2026-12-03
one request per second. Russian titles and Uzbek (Cyrillic) titles of the same product.
Labels follow the first holdout: shop milk -> siat-027 = 1; condensed milk, canned or processed meat, cat food,
books, toys and cosmetics that share a word with a product = 0 against that product.
"""
from __future__ import annotations

import csv
import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/labeled/match_pairs_holdout2.csv"
METRICS = Path(__file__).resolve().parent / "output/matching_metrics_holdout2.json"

# slug -> (canonical_id, label, note). Slugs not listed are skipped (duplicates, unclear goods).
LABELS = {
    "moloko-1l-lactel-6": ("siat-027", 1, "shop milk"),
    "moloko-ekoniva-15-ultrapasterilizovannoe-1000-ml": ("siat-027", 1, "shop milk, UHT"),
    "moloko-lactel-sutim-2-200ml": ("siat-027", 1, "shop milk, 200 ml pack"),
    "moloko-lactel-sutim-legkoe-2-1l": ("siat-027", 1, "shop milk"),
    "moloko-pitevoe-selo-zelenoe-ultra-pasterizovannoe-6-950-ml": ("siat-027", 1, "shop milk, 950 ml"),
    "moloko-sterilizovannoe-musaffo-2-1-l": ("siat-027", 1, "shop milk, sterilised"),
    "ultrapasterilizovannoe-moloko-ekoniva-15-1000-ml": ("siat-027", 1, "word order reversed"),
    "agro-bravo-sgusennoe-moloko-900-g": ("siat-027", 0, "condensed milk"),
    "amali-varenoe-sgushhennoe-moloko-900-g": ("siat-027", 0, "boiled condensed milk"),
    "cgushhennoe-celnoe-moloko-rogacev-s-saxarom-85-270-g": ("siat-027", 0, "condensed milk with sugar; Latin C in Cyrillic word"),
    "lakki-sgushhennoe-moloko-390-g": ("siat-027", 0, "condensed milk"),
    "moloko-sgushh-alekseevskoe-85-650gr": ("siat-027", 0, "condensed milk, abbreviation сгущ"),
    "moloko-sgushhennoe-lyubavinka-85-09-l": ("siat-027", 0, "condensed milk sold in litres"),
    "moloko-sgushhennoe-oasis-s-saxarom-350-g": ("siat-027", 0, "condensed milk"),
    "moloko-sgushhennoe-varenoe-s-saxarom-85-egorka-360-g": ("siat-027", 0, "boiled condensed milk"),
    "sgushhennoe-moloko-doreen-milky-1000-ml": ("siat-027", 0, "condensed milk sold in ml"),
    "sgushhennoe-moloko-marimoloko-s-saxarom-480-g": ("siat-027", 0, "condensed milk; brand contains молоко"),
    "sgushhennoe-moloko-s-saxarom-molocnyi-soyuz-85-270-g": ("siat-027", 0, "condensed milk"),
    "sgushhennoe-moloko-zaika-maselko-85-900-g": ("siat-027", 0, "condensed milk"),
    "sgushhennoe-varennoe-moloko-maselko-lakomka-82-900-gr": ("siat-027", 0, "boiled condensed milk"),
    "vafli-korovka-vkus-toplenoe-moloko-150-g": ("siat-027", 0, "wafers, baked-milk flavour"),
    "vetiver-moloko-w-edp-100-ml-replika": ("siat-027", 0, "perfume named Moloko"),
    "no-moloko-k-scastyu-41530-215x1454yko": ("siat-027", 0, "book title"),
    "ocishhayushhee-molocko-selfie-baby-300-ml-morkov-c30f991d": ("siat-063", 0, "cosmetic cleansing milk, carrot"),
    "km-maska-dlya-lica-morkov-selderei-10-ml-eaes-n-ru-d-ruab47v0827020-ot-01092020-cd649c4d": ("siat-063", 0, "face mask, carrot"),
    "cipsy-kartofelnye-lays-zelyonyi-luk-37-g": ("siat-066", 0, "potato chips, green onion flavour"),
    "cipsy-kartofelnye-pringles-165-g-smetana-i-luk": ("siat-066", 0, "chips, onion flavour"),
    "cipsy-lays-max-smetana-i-luk-140gr": ("siat-066", 0, "chips, onion flavour"),
    "cipsy-lays-smetana-i-luk-225g": ("siat-066", 0, "chips, onion flavour"),
    "cipsy-kartofelnye-pringles-165-g-udarnaya-smetana": ("siat-069", 0, "potato chips"),
    "govyadina-foodmaxx-tusyonaya-kuskovaya-325-g": ("siat-017", 0, "canned stewed beef"),
    "govyadina-tusenaya-338-g": ("siat-017", 0, "canned stewed beef"),
    "govyadina-tusenaya-ansor-halol-125-g": ("siat-017", 0, "canned stewed beef"),
    "govyadina-tusenaya-bars-vyssii-sort-325-g": ("siat-017", 0, "canned beef; 'высший сорт' grade word"),
    "govyadina-tusenaya-beef-stew-338-g": ("siat-017", 0, "canned beef"),
    "govyadina-tusyonaya-kuskovaya-naturalnaya-338-g": ("siat-017", 0, "canned beef; 'натуральная'"),
    "myasnye-konservy-govyadina-tusenaya-250-gr-netto-vyssii-sort": ("siat-017", 0, "canned beef"),
    "felix-sup-vlaznyi-korm-dlya-kosek-zidkii-sup-govyadina": ("siat-017", 0, "cat food"),
    "vlaznyi-korm-dlya-kosek-felix-govyadina-v-zele-5-st": ("siat-017", 0, "cat food"),
    "felix-sup-vlaznyi-korm-dlya-kosek-zidkii-sup-kurica-1": ("siat-022", 0, "cat food, chicken"),
    "vlaznyi-korm-dlya-kosek-felix-dvoinaya-vkusnyatina-yagnenok-i-kurica-5-st": ("siat-0020", 0, "cat food, lamb and chicken"),
    "osoboe-myaso-67745": ("siat-017", 0, "book title"),
    "derevyannaya-lopata-dlya-yaica-sk-3085-3086-uigg": ("siat-034", 0, "kitchen tool for eggs"),
    "gorsok-detskii-didit-dp-201-v-vide-yaica-konfetnyi": ("siat-034", 0, "child's potty shaped like an egg"),
    "noz-dlya-yabloki-dh2627-hlw1": ("siat-0040", 0, "apple knife"),
    "zolotye-yabloki-solnca-65835-xrjq": ("siat-0040", 0, "book title"),
    "zarenye-zelenye-pomidory-v-kafepolustanok-novaya-oblozka-17752-130x200": ("siat-058", 0, "book title"),
    "ogenri-koroli-i-kapusta": ("siat-055", 0, "book title"),
    "malenkii-princ-ris-avtora-14129-z22h": ("siat-001", 0, "book; рис. = illustrations"),
    "nol-dan-boshlangan-biznes-erik-ris": ("siat-001", 0, "book; author Ries"),
    "saxar-i-zoloto-57298-sxg0": ("siat-073", 0, "book title"),
    "shokolad-millennium-golden-nut-c-izyumom-i-orekhami-90g": ("siat-071", 0, "chocolate; English 'nut' vs нут"),
}


# Reviewed 2026-12-03, all rows re-read. Titles that lost the word saying the meat is canned are dropped:
# the name alone cannot tell them from fresh beef, so they would test the source, not the matcher.
EXCLUDE = {"Мол гўшти ансор ҳалол 125 гр", "Мол гўшти, 338 г"}
NOTE_FIX = {"Қовурилган мол гўшти Барс премиум, 325 г": "olcha.uz uz; canned beef sold as 'fried beef'"}


def build(tsv: Path) -> None:
    rows = []
    with tsv.open(encoding="utf-8") as f:
        for slug, lang, title in csv.reader(f, delimiter="\t"):
            name = html.unescape(title).strip()
            if slug in LABELS and name and name not in EXCLUDE:
                cid, label, note = LABELS[slug]
                rows.append([name, cid, label, NOTE_FIX.get(name, f"olcha.uz {lang}; {note}")])
    seen, unique = set(), []
    for r in rows:  # some Uzbek pages repeat the Russian title: keep one copy
        if r[0] not in seen:
            seen.add(r[0])
            unique.append(r)
    rows = unique
    with OUT.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["raw_name", "canonical_id", "label", "note"])
        w.writerows(rows)
    pos = sum(r[2] for r in rows)
    print(f"{OUT.name}: {len(rows)} pairs, {pos} positive, {len(rows) - pos} negative; slugs labelled {len(LABELS)}")


def evaluate() -> dict:
    sys.path.insert(0, str(ROOT))
    from backend.app.core import db
    from backend.app.ingest import canonical_products
    from ml import matching

    with db.session() as con:
        canon = matching.build_canon(canonical_products(con))
    with OUT.open(encoding="utf-8") as f:
        pairs = [(r["raw_name"], r["canonical_id"], int(r["label"])) for r in csv.DictReader(f)]
    res = matching.evaluate(pairs, canon)
    METRICS.parent.mkdir(parents=True, exist_ok=True)
    METRICS.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "errors"}, ensure_ascii=False))
    for e in res["errors"]:
        print("ERR", e["raw"], "->", e["canonical_id"], "label", e["label"], "| got", e["got"]["status"], e["got"]["canonical_id"], e["got"]["reason"])
    return res


if __name__ == "__main__":
    if sys.argv[1:] == ["--eval"]:
        evaluate()
    else:
        build(Path(sys.argv[1]))
        evaluate()
