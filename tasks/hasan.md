# Хасан — Backend / ML

Сначала [SETUP.md](SETUP.md): шаг 0 — Claude Code сам ставит всё нужное (Git, Python, Node, Tailscale, зависимости). Если по ходу задачи не хватает пакета, пусть Claude его ставит и дописывает в requirements.txt или package.json. Ваши файлы: `backend/app/api/signals.py` (новый), `backend/app/signals_store.py` (новый), `ml/forecast.py`, `ml/train.py`, `tests/test_signals.py` (новый), `tests/test_forecast.py` (новый).
В `backend/app/main.py` — **только одна строка** `app.include_router(...)` на задачу. Модуль новостей Ойбек делает в отдельных файлах, конфликтов не будет.

Порядок: H1 → H2 → H4 → H3 → H5. К **20:00 2.12** — H1, H2, H4.

---

## H1. Сигналы в базе + карточка сигнала
**Зачем:** сейчас `/api/anomalies` считает сигналы на лету (~1 с на регион), и у сигнала нет постоянного id. Для карточки, экспорта и новостей нужен стабильный id.

**Сделать:**
- Таблица `signals`: `id` (sha1 от type+product_id+region+period), `type`, `product_id`, `region`, `period`, `z`, `severity`, `months_flagged`, `first_flagged`, `facts_json`, `created_at`.
- Функция `rebuild_signals(con)`: прогоняет логику `get_anomalies` (все регионы, 24 месяца) и `promo` и пишет в таблицу. Вызывать в конце `ingest.py` (это одна строка) и через `POST /api/signals/rebuild`.
- Роутер `backend/app/api/signals.py`: `GET /api/signals?region&type&months` (из таблицы, быстро) и `GET /api/signals/{id}` (сигнал + история цены товара за 36 мес. + факторный разбор за 12 мес.).
- `/api/anomalies` не удалять, фронт на нём работает.

**Готово, когда:** `GET /api/signals` < 100 мс; id не меняется при повторном rebuild; тесты в `tests/test_signals.py`.

**Промпт для Claude Code:**
> Прочитай CLAUDE.md, docs/DATA.md и backend/app/main.py (функцию get_anomalies). Сделай задачу H1 из tasks/hasan.md: таблица signals, rebuild_signals, роутер backend/app/api/signals.py с GET /api/signals и GET /api/signals/{id}, подключи роутер одной строкой в main.py, вызов rebuild в конце ingest. Не меняй логику детекторов. Напиши тесты tests/test_signals.py. Прогони pytest -q.

## H2. Экспорт карточки сигнала (P1 по ТЗ)
**Сделать:** `GET /api/signals/{id}/export?format=csv|html`. Формат `html` — одна печатаемая страница для печати в PDF из браузера, без новых тяжёлых зависимостей. На странице: товар, регион, период, все цифры доказательства, источник и дата наблюдения, таблица истории цены, факторный разбор, объяснение (`ml.explain.explain`) и строка «Сигнал требует проверки и не является выводом о нарушении».

**Промпт:**
> Сделай H2 из tasks/hasan.md: GET /api/signals/{id}/export?format=csv|html в backend/app/api/signals.py. HTML — самодостаточная печатаемая страница (inline CSS, валюта сум, источник и дата наблюдения обязательны, дисклеймер обязателен). Добавь тест.

## H4. Тесты граничных случаев
- Прогноз для ряда < 24 мес. возвращает `status: unavailable` с причиной.
- `ingest --offline` работает без интернета (замокать httpx и проверить, что читается `data/raw`).
- Пустая выборка в `/api/anomalies?months=1` по региону без сигналов → `count: 0`, не 500.

## H3. Прогноз лучше naive на 12 месяцев
Сейчас (backtest, WAPE): h=12 naive 11.5%, CatBoost 13.9%. Попробовать:
- признаки `market` (медиана Δlog других товаров региона) с лагом 1–3;
- ИПЦ (`factors.cpi_mom`) с 2021 года (NaN раньше; CatBoost это переварит);
- target clipping или loss `RMSE` против `MAE`;
- отдельная модель для сезонных товаров (овощи, фрукты).

**Правило:** меняется только `ml/forecast.py`. Метрика — только rolling backtest из `ml.train`. Если не стало лучше, записать в `docs/METHODOLOGY.md`, что пробовали и какие цифры. Это тоже результат для жюри.

**Промпт:**
> Задача H3 из tasks/hasan.md. Прочитай ml/forecast.py и ml/train.py. Добавь признаки market-лагов и CPI, сравни в rolling backtest (python -m ml.train --fast) с текущими цифрами из data/processed/forecast_metrics.json. Никакой утечки будущего: признаки только известные на дату t. Покажи таблицу до/после.

## H5. Подбор порога аномалий
Скрипт `ml/threshold_sweep.py`: для z ∈ {2.0, 2.5, 3.0, 3.5, 4.0} показать число сигналов по типам за 12 мес. по стране и Ташкенту. Отдать Жавохиру, порог утверждает он. Новый порог прописать в `.env.example`.
