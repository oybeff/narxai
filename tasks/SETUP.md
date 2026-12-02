# Настройка рабочего места

## 0. Пусть Claude Code поставит всё сам
Нужен только Claude Code. Если чего-то нет (Git, Python 3.12, Node.js 20+, Tailscale, зависимости), его ставит Claude.
Откройте Claude Code в пустой папке (например, `Desktop`) и вставьте:

> Подготовь мой компьютер к проекту NarxAI. Проверь и, если нет, установи: Git, Python 3.12, Node.js 20+ (LTS), Tailscale. Склонируй https://github.com/oybeff/narxai.git в папку narxai. Внутри: создай .venv, `pip install -r requirements.txt`, скопируй .env.example в .env и поставь в нём `OLLAMA_URL=http://100.112.30.35:11434`. Затем `cd frontend && npm install`. Затем `python -m backend.app.ingest` и `python -m ml.train --fast`, потом `pytest -q`. Если что-то падает — почини и объясни, что было. В конце покажи, что установлено и какие версии.

Если Claude просит подтвердить установку или права администратора, подтвердите. После установки откройте папку `narxai` в Claude Code: он прочитает `CLAUDE.md` с правилами проекта.

## 1. Tailscale — доступ к ИИ и серверу Ойбека
Сервер (ПК Ойбека) открыт **только в приватной сети Tailscale**, не в интернет.

**Что сделать вам:**
1. Установить Tailscale (шаг 0 или https://tailscale.com/download) и войти **любым** аккаунтом: Google, Microsoft или GitHub.
2. Отправить Ойбеку в чат **email этого аккаунта**.
3. Открыть приглашение, которое пришлёт Ойбек (ссылка или письмо), и нажать **Accept**.
4. Проверить: `curl http://100.112.30.35:11434/api/tags` — вернётся список моделей (`qwen3:14b`, `bge-m3`). Если не открывается, напишите Ойбеку.

**Что делает Ойбек (через UI, сеть не трогает):** https://login.tailscale.com/admin/machines → машина `oybekspc` → меню `...` → **Share** → ввести email человека (или **Copy share link** и кинуть ссылку в чат). Через Share человек видит **только этот ПК**, а не всю сеть Ойбека (Mac, телефон).

| Сервис | Адрес в tailnet |
|---|---|
| Ollama (Qwen3 14B, bge-m3) | `http://100.112.30.35:11434` |
| **Дашборд (открыть в браузере)** | **http://100.112.30.35:8000** (по имени `oybekspc…ts.net` у тех, кому дали доступ через Share, может не открываться — используйте IP) |
| API NarxAI (общий, с данными) | `http://100.112.30.35:8000` (Swagger: `/docs`) |

## 2. Репозиторий вручную (если не через шаг 0)
```bash
git clone https://github.com/oybeff/narxai.git narxai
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

## 3. Как работать с Claude Code
1. `git pull` → `git checkout -b <имя>/<номер-задачи>`, например `hasan/H1-signals`
2. Скопируйте в Claude Code готовый промпт задачи из своего файла `tasks/<имя>.md`
3. Если Claude пишет, что не хватает пакета или программы, **пусть ставит сам** (`pip install ...`, `npm install ...`) и добавит пакет в `requirements.txt` или `frontend/package.json`
4. Проверьте результат руками и прогоните `pytest -q` (фронт: `npm run build`)
5. `git push -u origin <ветка>` и Pull Request в `main`. Ойбек мерджит.

**Правило против конфликтов:** трогайте только файлы из раздела «Ваши файлы» своей задачи. Если нужно изменить чужой файл, сначала напишите в чат.
