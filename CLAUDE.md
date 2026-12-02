# NarxAI — instructions for Claude Code

Hackathon project: price monitoring for Uzbekistan's Competition Committee. Read `README.md`, `docs/METHODOLOGY.md`, `docs/DATA.md`, `tasks/SETUP.md` and your own `tasks/<name>.md` before changing code. Touch only the files listed as yours in that task file. New API endpoints go into a router in `backend/app/api/` + one `include_router` line in `main.py`.

## Layout
- `backend/app/collectors/` — data sources (SIAT, CBU, synthetic stores). Each returns rows of the data contract.
- `backend/app/ingest.py` — import → SQLite (`data/narxai.db`, not in git; rebuild with `python -m backend.app.ingest`).
- `backend/app/main.py` — FastAPI, all endpoints under `/api`.
- `ml/` — matching, index, factors, anomalies, promo, forecast, explain (LLM). Pure functions + small loaders.
- `frontend/` — React 19 + Vite + Tailwind 4 + Recharts. Pages in `src/pages`, shared UI in `src/components/ui.jsx`.
- `tests/` — `pytest -q` must stay green.
- `graphify-out/` — knowledge graph of the repo (see below).

## Commands
```
.venv\Scripts\activate
python -m backend.app.ingest [--offline]
python -m ml.train [--fast]
uvicorn backend.app.main:app --port 8000 --reload
cd frontend && npm run dev
pytest -q
```

## Non-negotiable rules (from the ТЗ)
- Never present a signal as a law violation. Every signal = evidence (numbers, source, date) + "требует проверки".
- Never mix series of different frequency or price type. SIAT monthly ≠ store daily.
- Synthetic data is always flagged `is_demo=1` and labelled in the UI.
- No future leakage: time-based splits only; features known at forecast date only.
- Do not invent metrics. Numbers in the README/slides come from `data/processed/*.json` / `GET /api/metrics`.
- Matching must never merge incompatible goods (unit and grade guards win over similarity).
- The LLM only phrases computed facts; it never computes or decides. The UI must work without it.
- Prices are in UZS (сум). UI text in Russian.
- No secrets in git (`.env` is ignored; use `.env.example`).
- Out of scope until MVP is stable: auth, payments, microservices, LLM fine-tuning, complex deploy.

## Local LLM
Ollama on the team-lead PC (`qwen3:14b`, `bge-m3`). Set `OLLAMA_URL` in `.env` to that machine. If it is unreachable, `/api/explain` returns a template — that is expected, not a bug.

## Knowledge graph
`graphify-out/` holds a graph of modules/functions and their relations (`GRAPH_REPORT.md` = summary). For "where is X / what calls Y / how does Z flow" questions, read the report first. After large changes, rebuild with `/graphify` in Claude Code.

## Git
Branch per task: `<name>/<task-id>`, e.g. `hasan/H1-signals-table`. Small commits, PR into `main`, Oybek merges. Run `pytest -q` and `npm run build` before a PR.
