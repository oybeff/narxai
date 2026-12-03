"""One command: data checks + warehouse -> signals -> check of the sealed forecast.

    python analytics/run_all.py

Stops at the first failing step. The sealed forecast is only verified here, never rewritten.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STEPS = [
    ("Warehouse and data-quality guard", ["analytics/warehouse/build.py"]),
    ("Price-rise signals and their test", ["analytics/anomaly/model.py"]),
    ("Market tables: index, corridor, production, inflation, world, week", ["analytics/market/build.py"]),
    ("Check of five signals", ["analytics/review/build.py"]),
    ("Data for the website", ["analytics/site/export.py"]),
    ("Sealed forecast: hash and new weeks", ["analytics/seal/forecast.py", "--verify", "data/raw/narxstat_dataset.json"]),
]

for title, cmd in STEPS:
    print(f"\n=== {title}", flush=True)
    code = subprocess.call([sys.executable, "-W", "ignore", *cmd], cwd=ROOT)
    if code:
        sys.exit(f"stopped: {cmd[0]} returned {code}")
print("\nAll steps finished")
