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
