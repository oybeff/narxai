from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"


def _load_dotenv() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


_load_dotenv()

DB_PATH = Path(os.getenv("NARXAI_DB", str(DATA_DIR / "narxai.db")))

# Local LLM (Ollama). Runs on the team-lead PC; teammates point OLLAMA_URL at it
# (LAN / tunnel). If unreachable, the API falls back to rule-based explanations.
# 127.0.0.1, not "localhost": on Windows "localhost" tries IPv6 ::1 first and every Ollama request
# waited ~2.1 s for the fallback (measured 2.51 s vs 0.38 s for /api/tags)
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").replace("//localhost", "//127.0.0.1")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3:14b")
OLLAMA_EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "bge-m3")
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "120"))

# Anomaly thresholds (agree with economist; documented in docs/METHODOLOGY.md)
MAD_Z_THRESHOLD = float(os.getenv("MAD_Z_THRESHOLD", "3.5"))
UNEXPLAINED_Z_THRESHOLD = float(os.getenv("UNEXPLAINED_Z_THRESHOLD", "3.0"))
PROMO_LOOKBACK_DAYS = int(os.getenv("PROMO_LOOKBACK_DAYS", "30"))

NATIONAL_REGION = "Республика Узбекистан"
