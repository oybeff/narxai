# Настройка рабочего места (10 минут)

## 1. Tailscale — доступ к ИИ и серверу Ойбека
Сервер (ПК Ойбека) открыт **только внутри нашей приватной сети Tailscale**, не в интернет.

1. Установить Tailscale: https://tailscale.com/download и войти.
2. Написать Ойбеку email, с которым вошли. Он пришлёт приглашение, нужно его принять.
3. Проверить: `curl http://100.112.30.35:11434/api/tags` — должен вернуться список моделей (`qwen3:14b`, `bge-m3`).

| Сервис | Адрес в tailnet |
|---|---|
| Ollama (Qwen3 14B, bge-m3) | `http://100.112.30.35:11434` |
| API NarxAI (общий, с данными) | `http://100.112.30.35:8000` (Swagger: `/docs`) |

## 2. Репозиторий
```bash
git clone https://github.com/oybeff/hackthon.git narxai
cd narxai
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```
В `.env` поставить: `OLLAMA_URL=http://100.112.30.35:11434`

Свои данные (нужно backend- и data-задачам):
```bash
python -m backend.app.ingest      # ~1 мин; без интернета: --offline
python -m ml.train --fast         # ~2 мин
pytest -q                          # должно быть зелёным
```

Только фронтенд, без своего бэкенда:
```bash
cd frontend && npm install
set VITE_API_TARGET=http://100.112.30.35:8000
npm run dev
```

## 3. Claude Code
Откройте папку репо в Claude Code. Он сам прочитает `CLAUDE.md`, там правила проекта. Работайте так:
1. `git checkout -b <имя>/<номер-задачи>`, например `hasan/H1-signals`
2. Скопируйте в Claude Code готовый промпт задачи из своего файла `tasks/<имя>.md`
3. Проверьте результат руками и прогоните `pytest -q` (фронт: `npm run build`)
4. `git push -u origin <ветка>` и Pull Request в `main`. Ойбек мерджит.

**Правило против конфликтов:** трогайте только файлы из раздела «Ваши файлы» своей задачи. Если нужно изменить чужой файл, сначала напишите в чат.
