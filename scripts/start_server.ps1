# Starts the NarxAI team server on the lead PC (Ollama + API) and shares it on the Tailscale tailnet.
# Run from the repo root:  powershell -ExecutionPolicy Bypass -File scripts\start_server.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$ts = "C:\Program Files\Tailscale\tailscale.exe"

# 1. Ollama (desktop app normally runs it; start the server if it is not up)
try { Invoke-RestMethod http://localhost:11434/api/tags -TimeoutSec 3 | Out-Null }
catch { Start-Process ollama -ArgumentList "serve" -WindowStyle Hidden; Start-Sleep 5 }

# 2. Warm up qwen3:14b so the first explanation is fast
Invoke-RestMethod http://localhost:11434/api/generate -Method Post -ContentType "application/json" `
  -Body '{"model":"qwen3:14b","prompt":"ok","stream":false,"keep_alive":"2h","options":{"num_predict":1}}' -TimeoutSec 300 | Out-Null

# 3. Share on the tailnet only (not the public internet)
& $ts serve --bg --tcp=11434 tcp://localhost:11434 | Out-Null
& $ts serve --bg --tcp=8000 tcp://localhost:8000 | Out-Null

# 4. API
if (-not (Test-Path data\narxai.db)) { & .venv\Scripts\python -m backend.app.ingest --offline; & .venv\Scripts\python -m ml.train }
Write-Host "API: http://$(& $ts ip -4):8000/docs   Ollama: http://$(& $ts ip -4):11434"
& .venv\Scripts\python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
