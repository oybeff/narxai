# Контракт данных и API

## Единый контракт (таблица `prices`)

| Поле | Содержание |
|---|---|
| `source_id`, `source_url`, `collected_at` | Источник (`siat:1327`, `demo:stores`, …), ссылка, время получения |
| `product_id`, `name_raw`, `name_ru`, `name_uz` | Идентификатор у источника, исходное имя, имена |
| `canonical_id`, `match_score` | Сопоставленный товар SIAT (`siat-0036`) и уверенность matching |
| `brand`, `variant`, `pack_qty`, `unit` | Характеристики; `unit` ∈ `kg` / `l` / `pcs`; неизвестное = `null` |
| `region`, `store`, `observed_at`, `frequency` | Регион, магазин, дата наблюдения (YYYY-MM-DD), `daily` / `weekly` / `monthly` / `snapshot` |
| `price_uzs`, `regular_price_uzs`, `price_type`, `in_stock` | Цена; зачёркнутая цена при акции; `aggregate` / `sku_regular` / `sku_promo`; наличие |
| `is_demo` | 1 — синтетика, в live-демо показывается с меткой |

Ряды разной частоты или типа цены **не смешиваются**: аналитика SIAT берёт `frequency='monthly'`, а детектор акций — `frequency='daily'`.

Чтобы подключить новый источник, напишите коллектор в `backend/app/collectors/<name>.py`. Он должен возвращать `list[dict]` по контракту. Затем вызовите `db.upsert_prices` из `backend/app/ingest.py`. Для SKU-источников заполняйте `canonical_id` через `ml.matching.match`.

Таблица `factors`: `period`, `usd_uzs`, `cpi_mom`. Таблица `import_log`: журнал каждой загрузки. Таблица `forecasts`: результат `ml.train`.

## Источники SIAT

Цены (сум за кг; молоко и масло — за литр, яйца — за 10 шт): датасет 1327 — республика; 3771–3784 — регионы (список в `backend/app/collectors/siat.py`). Формат: `https://api.siat.stat.uz/media/uploads/sdmx/sdmx_data_<id>.json`. Нулевая цена в SIAT означает «нет наблюдения», такие строки отбрасываются. Часть товаров (масло, сахар, мука) наблюдается только с 2022-01.

Сертификат SIAT отдаётся с неполной цепочкой. Коллекторы используют системное хранилище сертификатов (`ssl.create_default_context()`).

## API (FastAPI, http://localhost:8000/docs)

| Метод | Ответ |
|---|---|
| `GET /api/health` | статус, объём данных, дата последнего наблюдения, доступность LLM |
| `GET /api/sources` | источники и журнал импорта |
| `GET /api/products`, `GET /api/regions` | справочники |
| `GET /api/prices?product_id&region` | история цены |
| `GET /api/regions/compare?product_id&period` | цена по регионам: к средней по стране, за год |
| `GET /api/index?region&base_period` | индекс корзины, покрытие, база |
| `GET /api/index/regions?months=12` | рост корзины по регионам |
| `GET /api/factors?product_id&region&months` | разложение роста по факторам, эластичности, качество модели |
| `GET /api/factors/info` | зачем каждый фактор и ценность сервиса |
| `GET /api/anomalies?region&months&types` | сигналы с доказательствами |
| `GET /api/forecast?product_id&region` | история, прогноз 1–12, сценарии 13–36, метрики (или `unavailable` с причиной) |
| `GET /api/promo` | проверка акций и скачков в магазинах |
| `GET /api/sku?canonical_id` | дневные цены магазинов |
| `POST /api/match {name}` | сопоставление названия |
| `POST /api/explain {kind, facts}` | объяснение простым языком (Qwen или шаблон) |
| `GET /api/metrics` | все метрики качества |
| `GET /api/import/status` | автоимпорт: последний запуск, результат, журнал |
| `POST /api/import/run` | запустить обновление SIAT + ИПЦ + ЦБ сейчас (в фоне) |

## Новости (гипотезы, `ml/news.py`, `backend/app/api/news.py`)

Сбор: `python -m ml.news` (интернет; Qwen размечает новости с 2024 года, без LLM — `--no-llm`). Таблица `news`: `id, published_at, title, url, source, origin (google_news | kun.uz | gazeta.uz | spot.uz | uza.uz | manual), query, relevant, scope (product | macro), products (JSON-список canonical_id), direction (up | down | unclear), mechanism, confidence, engine (qwen3:14b | keywords | manual)`.

| Метод | Ответ |
|---|---|
| `GET /api/news?product_id&date_from&date_to&limit` | список новостей про цены |
| `GET /api/news/for-signal?product_id&period=YYYY-MM&region` | гипотезы к сигналу (см. ниже) |
| `GET /api/news/stats` | объём, период, сколько размечено LLM |

Ответ `for-signal`:
```json
{"product_id": "siat-017", "period": "2026-06", "region": null,
 "window": "за 75 дней до начала месяца и до 31 дня после",
 "disclaimer": "Новости — гипотезы для проверки, а не доказанная причина…",
 "count": 2,
 "items": [{"title": "…", "url": "…", "source": "Kun.uz", "published_at": "2026-05-20",
            "scope": "product", "relation": "товар", "direction": "up",
            "mechanism": "рост импортных цен на корма", "days_from_month_start": -12,
            "score": 0.8, "engine": "qwen3:14b", "verified": false}],
 "no_news_note": null}
```
`verified: true` — событие из ручного списка экономиста (`data/news/events_manual.csv`). Если `count = 0`, показывать `no_news_note`: отсутствие новостей при необъяснённом росте **усиливает** сигнал.

## Market API (идеи менторов, `backend/app/api/market.py`)

Все цены в сумах, если поле не `usd`. В каждом ответе есть `source` и `frequency`; сигналы несут `disclaimer`.

| Endpoint | Для чего на дашборде | Главные поля |
|---|---|---|
| `GET /api/market/corridor?product_id&date_from&store_date_from` | линия средней цены + коридор min/max | `regions.series[]{period, avg, min, min_region, max, max_region, spread_pct}`, `regions.summary{highest, lowest, avg_change_pct}`, `stores.series[]{date, avg, min, min_store, max, max_store}` (`is_demo`) |
| `GET /api/market/supply?product_id&region` | производство vs цена по годам, состояние рынка | `years[]{year, output, price_avg, output_chg_pct, price_chg_pct, state, label}`, `unit`, `latest`, `pressure_years`, `note` |
| `GET /api/market/supply/overview` | таблица «где дефицит / куда инвестировать» | `products[]{name, year, state, label, price_chg_pct, output_chg_pct, invest_signal}` |
| `GET /api/market/inflation?period&months=1..12&region` | вклад товаров в инфляцию корзины + сверка с ИПЦ | `basket_change_pct`, `items[]{name, price_prev, price, change_pct, weight_pct, contribution_pp}`, `cpi_check.series[]{period, basket_mom, cpi_food_mom, cpi_all_mom}`, `cpi_check.stats` |
| `GET /api/market/inflation/product?product_id&region` | m/m и y/y одного товара | `series[]{period, price, mom_pct, yoy_pct}` |
| `GET /api/market/world?product_id` | мировая цена vs наша | `series[]{period, world_usd, world_uzs, domestic_uzs}`, `latest{world_yoy_uzs_pct, domestic_yoy_pct, gap_pp, verdict}`, `pass_through` |
| `GET /api/market/world/overview` | все товары с мировыми аналогами | `products[]` |
| `GET /api/market/neighbours?product_id` | цены у соседей | `latest[]{country_ru, price_usd, price_uzs, yoy_usd_pct}`, `series{UZB,KAZ,KGZ,TJK,RUS: [...]}`, `verdict{text, gap_pp}` |
| `GET /api/market/neighbours/overview` | таблица по всем товарам | `products[]` |
| `GET /api/market/rise-flags?threshold=20&region` | товары с ростом >20% за год | `flags[]{name, yoy_pct, price, price_year_ago, flag}` |
| `GET /api/marketplaces/offers` | карточки маркетплейсов, фейк-скидки (демо) | `offers[]{marketplace, item, verdict: fake/suspicious/ok/no_promo, claimed_discount_pct, real_discount_30_pct, rules}` |
| `GET /api/marketplaces/offers/{id}` | история цены карточки | `history[]{observed_at, price_uzs, regular_price_uzs, price_type}`, `evidence` |
| `GET /api/marketplaces/ads` | проверка рекламы кредитов (демо) | `ads[]{advertiser, text, verdict: violation_risk/incomplete/ok/not_applicable, warning_share_pct, findings[]{rule, ok, text}}` |
| `POST /api/marketplaces/ads/check` `{text, warning_area_pct?}` | вставить текст рекламы и проверить | как один элемент `ads[]` |

## Weekly API (NarxStat, `backend/app/api/weekly.py`)

Источник: narx.stat.uz (Нацкомстат), открытый API без ключа. В таблице `prices`: `source_id='narxstat'`,
`frequency='weekly'`, `price_type='aggregate'`, `canonical_id` = товар SIAT (маппинг 30 кодов —
`backend/app/collectors/narxstat.py:PRODUCT_MAP`; топливо пропущено). 14 регионов + «Республика Узбекистан»,
недели с 2021-01-06. Пропущенная неделя (0 в API) не заполняется. **Недельные ряды никогда не смешиваются
с месячными SIAT** — отдельные эндпоинты, отдельные графики.

| Эндпоинт | Ответ |
|---|---|
| `GET /api/basket` | `{source, live, fetched_at, n_items, excluded[], items:[{product_id, name, qty_month}]}` — официальная корзина, живой запрос (кеш 6 ч); при недоступности API `live=false` и встроенная копия |
| `GET /api/weekly/latest?region=` | `{items:[{product_id, name, week, price, wow_pct, m4w_pct, y52w_pct, min_region, min_price, max_region, max_price}]}` |
| `GET /api/weekly/prices?product_id=&region=&last_n=156` | `{series:[{week, price, min, min_region, max, max_region}]}` — линия + коридор по регионам |
| `GET /api/weekly/anomalies?weeks=8&region=&threshold=3.5` | `{count, signals:[{type:"weekly_jump", product_id, name, region, week, z, direction, change_pct, price, prev_price, prev_week, seasonal_norm_pct, peers_median_change_pct, scope:"local"/"market-wide", severity, source}], disclaimer}` |

`/api/index` теперь отдаёт `basket_source` (живой запрос или встроенная копия). Месячные `price_jump`
из `/api/anomalies` получили поля эпизода: `reversal_of`, `peak_period`, `peak_price`, `pre_peak_price`,
`peak_change_pct`, `note` — когда месяц отменяет скачок предыдущего, аномалия — месяц-пик.

### Где производят больше / меньше (`GET /api/market/supply/regions?product_id=&year=`)

Продажи по регионам не публикуются, объём = **производство** SIAT (год, 14 регионов). Ответ:
`{name, year, years_available[], measure, unit, republic_output, republic_price_avg, regions_sum,
reconciliation_gap_pct, top, bottom, flag_labels{}, regions:[{region, output, share_pct, output_chg_pct,
price_avg, price_vs_republic_pct, flag, rank_output}], note, disclaimer}`.
`reconciliation_gap_pct` — сверка суммы регионов с итогом республики. `flag`: `deficit_high_price`
(доля ниже медианы и цена ≥ +5% к республике), `surplus_high_price` (верхняя треть по объёму и цена ≥ +5%),
`city` (Ташкент-город, не сигнал), `null`. `measure` говорит, что именно измерено (для хлеба и муки —
производство пшеницы, для мяса — скот на убой в живом весе).

## Реальные цены магазинов (`data/stores/*.csv`, J3) — `GET /api/stores/snapshot?region=г. Ташкент`

Ручной сбор с публичного каталога (сейчас korzinka.uz, 02.12.2026, 55 строк), `frequency='snapshot'`,
`is_demo=0`. Грузится в `ingest` (`import_stores`); товар SIAT ставит **наш матчер**, а не файл
(филе курицы ≠ мясо птицы, тостерный хлеб ≠ хлеб). Новый день сбора = новый CSV в той же папке.
Ответ: `{rows_total, rows_matched, flagged, flag_rule, items:[{name_raw, canonical_id, product, match_status,
price_type, price, old_price, discount_pct, unit_price, old_unit_price, market_price, market_period,
ratio_to_market, old_ratio_to_market, flag}], disclaimer}`. Цена за единицу SIAT (кг, л, 10 яиц).
`flag = discount_to_market_level`: старая цена ≥ 1.15× рынка и цена по акции ≤ 1.05× рынка.
Правило 30 дней на одном срезе не проверяется.
