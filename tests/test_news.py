"""News module: parsing, keyword fallback and signal linking (no network, in-memory DB)."""
import json
import sqlite3

from ml import news as nw

RSS = """<?xml version="1.0"?><rss><channel>
<item><title>Масло подорожало на 20% - Kun.uz</title><link>https://x/1</link>
<pubDate>Mon, 02 Feb 2026 10:00:00 GMT</pubDate><source url="https://kun.uz">Kun.uz</source></item>
</channel></rss>""".encode("utf-8")


def test_parse_rss_strips_source_suffix():
    (it,) = nw._parse_rss(RSS, "google_news", "q")
    assert it["title"] == "Масло подорожало на 20%"
    assert it["published_at"] == "2026-02-02" and it["source"] == "Kun.uz"


def test_keyword_classify_direction_and_hint():
    c = nw.keyword_classify({"title": "Цены на сахар выросли", "hint_product": "siat-073"})
    assert c["relevant"] and c["direction"] == "up" and c["products"] == ["siat-073"]
    c = nw.keyword_classify({"title": "Картофель подешевел", "hint_product": "siat-069"})
    assert c["direction"] == "down"
    c = nw.keyword_classify({"title": "Открылась новая станция метро", "hint_product": "*"})
    assert not c["relevant"]


def _db(rows):
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(nw.SCHEMA)
    for i, (date, products, scope, engine) in enumerate(rows):
        con.execute("INSERT INTO news VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (str(i), date, f"t{i}", "u", "s", "google_news", None, 1, scope, json.dumps(products),
                     "up", "", 0.8, engine, "now"))
    return con


def test_for_signal_window_product_and_macro():
    con = _db([
        ("2026-05-20", ["siat-017"], "product", "qwen3:14b"),   # 12 days before -> in, product
        ("2026-04-10", [], "macro", "qwen3:14b"),               # macro, in window
        ("2026-04-10", [], "macro", "keywords"),                # keyword macro -> excluded (noisy)
        ("2026-01-01", ["siat-017"], "product", "qwen3:14b"),   # too early -> out
        ("2026-05-20", ["siat-073"], "product", "qwen3:14b"),   # other product -> out
    ])
    items = nw.for_signal(con, "siat-017", "2026-06")
    assert [i["relation"] for i in items] == ["товар", "макро"]
    assert items[0]["score"] > items[1]["score"]


def test_for_signal_ranking_rules():
    con = _db([
        ("2026-05-20", ["siat-017"], "product", "qwen3:14b"),                        # specific -> top
        ("2026-05-20", [f"siat-{i:03d}" for i in range(17, 40)], "product", "qwen3:14b"),  # price review
        ("2026-05-10", [], "macro", "qwen3:14b"),
        ("2026-05-11", [], "macro", "qwen3:14b"),
        ("2026-05-12", [], "macro", "qwen3:14b"),                                     # 3rd macro -> capped
    ])
    con.execute("UPDATE news SET title='Курс рубля упал' WHERE id='2'")              # foreign macro -> dropped
    con.execute("UPDATE news SET title='Тарифы в Узбекистане' WHERE id='3'")
    con.execute("UPDATE news SET title='Цены на бензин в Ташкенте' WHERE id='4'")
    items = nw.for_signal(con, "siat-017", "2026-06")
    assert [i["relation"] for i in items] == ["товар", "обзор цен", "макро"]
    assert all("рубл" not in i["title"] for i in items)
    # news pointing the other way cannot explain the move
    con.execute("UPDATE news SET direction='down' WHERE id='0'")
    assert all(i["title"] != "t0" for i in nw.for_signal(con, "siat-017", "2026-06"))
    assert nw.for_signal(con, "siat-017", "2026-06", direction="down")[0]["title"] == "t0"
