# Graph Report - .  (2026-12-02)

## Corpus Check
- Corpus is ~28,907 words - fits in a single context window. You may not need a graph.

## Summary
- 345 nodes · 643 edges · 22 communities (20 shown, 2 thin omitted)
- Extraction: 88% EXTRACTED · 12% INFERRED · 0% AMBIGUOUS · INFERRED: 74 edges (avg confidence: 0.89)
- Token cost: 89,535 input · 0 output

## Community Hubs (Navigation)
- [[_COMMUNITY_Правила проекта и API|Правила проекта и API]]
- [[_COMMUNITY_FastAPI эндпоинты|FastAPI эндпоинты]]
- [[_COMMUNITY_React UI|React UI]]
- [[_COMMUNITY_Аномалии и факторная модель|Аномалии и факторная модель]]
- [[_COMMUNITY_Детектор акций и правила сигналов|Детектор акций и правила сигналов]]
- [[_COMMUNITY_Импорт данных и ЦБ|Импорт данных и ЦБ]]
- [[_COMMUNITY_Прогноз и backtest|Прогноз и backtest]]
- [[_COMMUNITY_SQLite и конфиг|SQLite и конфиг]]
- [[_COMMUNITY_Индекс корзины и тесты|Индекс корзины и тесты]]
- [[_COMMUNITY_Matching RUUZ|Matching RU/UZ]]
- [[_COMMUNITY_Коллектор SIAT|Коллектор SIAT]]
- [[_COMMUNITY_LLM-объяснения|LLM-объяснения]]
- [[_COMMUNITY_API smoke-тесты|API smoke-тесты]]
- [[_COMMUNITY_Тексты о факторах|Тексты о факторах]]

## God Nodes (most connected - your core abstractions)
1. `useApi()` - 14 edges
2. `fmt()` - 12 edges
3. `panel()` - 11 edges
4. `_pname()` - 11 edges
5. `FastAPI endpoints /api` - 11 edges
6. `region_wide()` - 10 edges
7. `get_forecast()` - 10 edges
8. `pct()` - 10 edges
9. `products()` - 9 edges
10. `_clean()` - 8 edges

## Surprising Connections (you probably didn't know these)
- `Never mix series of different frequency or price type` --semantically_similar_to--> `Разделение рядов по частоте (monthly/daily)`  [INFERRED] [semantically similar]
  CLAUDE.md → docs/DATA.md
- `B3. Цифры только из /api/metrics` --semantically_similar_to--> `Do not invent metrics`  [INFERRED] [semantically similar]
  TASKS.md → CLAUDE.md
- `LLM only phrases computed facts` --semantically_similar_to--> `Что LLM делает и чего не делает`  [INFERRED] [semantically similar]
  CLAUDE.md → docs/METHODOLOGY.md
- `Общий рост цен на продукты (медиана других товаров)` --shares_data_with--> `SIAT (Госкомстат)`  [INFERRED]
  docs/METHODOLOGY.md → README.md
- `O4. Прогреть кеш LLM` --conceptually_related_to--> `llm_cache в SQLite`  [INFERRED]
  TASKS.md → docs/METHODOLOGY.md

## Import Cycles
- None detected.

## Hyperedges (group relationships)
- **Collectors → ingest → ML → FastAPI pipeline** — collectors_siat, collectors_cbu, collectors_demo_stores, app_ingest, ml_matching, app_main [EXTRACTED 1.00]
- **Factor model components (FX, market, season, trend, residual)** — docs_methodology_usd_uzs_factor, docs_methodology_market_factor, docs_methodology_seasonality, docs_methodology_trend, docs_methodology_unexplained, docs_methodology_factor_model [EXTRACTED 1.00]
- **Fake discount detection rules (Omnibus R1–R3)** — docs_methodology_eu_omnibus, docs_methodology_r1_omnibus_gap, docs_methodology_r2_pre_promo_hike, docs_methodology_r3_inflated_reference, docs_methodology_promo_verdict, ml_promo [EXTRACTED 1.00]

## Communities (22 total, 2 thin omitted)

### Community 0 - "Правила проекта и API"
Cohesion: 0.06
Nodes (43): Branch-per-task Git workflow, Synthetic data flagged is_demo=1, graphify-out knowledge graph, NarxAI — instructions for Claude Code, Do not invent metrics, Ollama local LLM (qwen3:14b, bge-m3), Signal is evidence, not a law violation, FastAPI endpoints /api (+35 more)

### Community 1 - "FastAPI эндпоинты"
Cohesion: 0.15
Nodes (34): Any, _check_product(), _check_region(), _clean(), ExplainIn, fac(), get_anomalies(), get_factors() (+26 more)

### Community 2 - "React UI"
Cohesion: 0.17
Nodes (28): DemoBadge(), Explain(), PageHead(), Section(), Select(), SourceLine(), Status(), useApi() (+20 more)

### Community 3 - "Аномалии и факторная модель"
Cohesion: 0.10
Nodes (32): Схлопывание повторов эпизода, Факторная модель r(t)−season(t)=a+b1·usd+b2·usd(t−1)+b3·market+e, regional_outlier, Сценарии 13–36 мес, _mad(), price_jumps(), DataFrame, ndarray (+24 more)

### Community 4 - "Детектор акций и правила сигналов"
Cohesion: 0.08
Nodes (29): Never mix series of different frequency or price type, Разделение рядов по частоте (monthly/daily), EU Omnibus Directive 2019/2161, ст. 6a, price_jump, Вердикт fake / suspicious, R1 omnibus_gap, R2 pre_promo_hike, R3 inflated_reference (+21 more)

### Community 5 - "Импорт данных и ЦБ"
Cohesion: 0.09
Nodes (27): canonical_products(), import_demo(), import_factors(), import_siat(), _log(), main(), Import pipeline: SIAT (real) + CBU factors (real) + demo stores (synthetic, flag, Path (+19 more)

### Community 6 - "Прогноз и backtest"
Cohesion: 0.12
Nodes (26): No future leakage (time-based splits), Таблица forecasts, Прямые модели h=1,3,6,12, Ежегодное переобучение на расширяющемся окне, Rolling-origin backtest, Выбор метода по минимальному WAPE и интервал p10–p90, backtest(), feature_cols() (+18 more)

### Community 7 - "SQLite и конфиг"
Cohesion: 0.15
Nodes (17): DataFrame, Connection, connect(), SQLite storage. One table per contract entity; no ORM to keep it hackathon-simpl, Insert or replace (dedup by primary key). Missing contract fields become NULL., read_df(), session(), upsert_prices() (+9 more)

### Community 8 - "Индекс корзины и тесты"
Cohesion: 0.14
Nodes (13): Индекс Ласпейреса на корзине из 12 товаров, basket_index(), DataFrame, Fixed-basket price index (Laspeyres):  I(t) = sum p(t)*q / sum p(0)*q * 100., prices_wide: period x product_id. Returns period, index, coverage, n_items., Индекс корзины (Ласпейрес), J2. Веса корзины DEFAULT_BASKET, _daily() (+5 more)

### Community 9 - "Matching RU/UZ"
Cohesion: 0.20
Nodes (18): Unit and grade guards win over similarity, build_canon(), Canon, _clean(), _dictionary(), embed_similarity(), evaluate(), extract_unit() (+10 more)

### Community 10 - "Коллектор SIAT"
Cohesion: 0.23
Nodes (12): Path, dataset_to_records(), fetch_cpi(), fetch_dataset(), meta_value(), parse_period(), SIAT (stat.uz) collector: monthly average prices on dehkan markets by region., Monthly CPI (% to previous month) — the all-items row only. (+4 more)

### Community 11 - "LLM-объяснения"
Cohesion: 0.25
Nodes (9): LLM only phrases computed facts, llm_cache в SQLite, Что LLM делает и чего не делает, explain(), humanize(), _key(), Human explanations of signals / forecasts via local LLM (Qwen3 14B in Ollama)., Deterministic fallback — same facts, no LLM. (+1 more)

## Knowledge Gaps
- **25 isolated node(s):** `Path`, `DataFrame`, `Any`, `NAV`, `FACTOR_COLOR` (+20 more)
  These have ≤1 connection - possible missing edges or undocumented components.
- **2 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `NarxAI — instructions for Claude Code` connect `Правила проекта и API` to `FastAPI эндпоинты`, `Импорт данных и ЦБ`?**
  _High betweenness centrality (0.086) - this node is a cross-community bridge._
- **Why does `FastAPI endpoints /api` connect `Правила проекта и API` to `FastAPI эндпоинты`?**
  _High betweenness centrality (0.060) - this node is a cross-community bridge._
- **Why does `Задачи команды 2–3 декабря` connect `Правила проекта и API` to `Детектор акций и правила сигналов`?**
  _High betweenness centrality (0.045) - this node is a cross-community bridge._
- **What connects `Central Bank of Uzbekistan (cbu.uz) — official USD/UZS rate. Used as a price fac`, `USD rate on the 1st day of each month from start_year to today.`, `Path` to the rest of the system?**
  _76 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `Правила проекта и API` be split into smaller, more focused modules?**
  _Cohesion score 0.05758582502768549 - nodes in this community are weakly interconnected._
- **Should `FastAPI эндпоинты` be split into smaller, more focused modules?**
  _Cohesion score 0.14714714714714713 - nodes in this community are weakly interconnected._
- **Should `Аномалии и факторная модель` be split into smaller, more focused modules?**
  _Cohesion score 0.10160427807486631 - nodes in this community are weakly interconnected._