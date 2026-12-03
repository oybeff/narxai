---
version: 1
slug: "frontend-src-app-jsx"
primary_target: "frontend/src/App.jsx"
related_targets: ["frontend/src/pages/Overview.jsx"]
---

Scope: whole frontend shell + 5 main pages (Обзор, Карточка товара, Панель инспектора, Рынок, Сигналы). Mode: Operate. Build path: code-led.
Audience/job: Competition Committee inspector deciding what to check first; jury watching a live demo.

## Direction contract
THESIS: An inspector's market console that reads like a statistics publication: every chart is a self-contained exhibit (title, view tabs, source line), not a decorated dashboard tile. Refuses the left-sidebar admin template and the four floating KPI cards.
OWN-WORLD: Cool paper ground, white exhibit panels with 1px hairlines and 12px radius, one ultramarine accent for action and selection, sequential blue for magnitude, saffron/pomegranate only for signal status with a label. Onest for UI, PT Serif bold for exhibit titles. Light and selected dark theme.
STORY: The visitor sees the basket index and its change, sees which regions moved most on a map, and goes to signals or a product card with one click or a search.
FIRST VIEWPORT: Sticky top bar (wordmark, grouped menus, RU/UZ, theme), search row with data freshness; page title with filters right; one stat strip of four figures; the index exhibit full-width with Линия/Таблица tabs.
FORM: pinned by the user, seed: none (pinned) — "Микс: каркас из NarxAI_Unified: меню сверху, поиск, карточки с цифрами. Графики и карты в стиле OWID: вкладки Таблица/Карта/Линия, источник под графиком"; "Сверху, по группам"; "в поиске убери подсказку ctrl k".
Signature interaction: exhibit view tabs (Линия / Карта / Столбцы / Таблица) switching in place, the map shared with the inspector panel.
FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
