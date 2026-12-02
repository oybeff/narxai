"""Central Bank of Uzbekistan (cbu.uz) — official USD/UZS rate. Used as a price factor."""
from __future__ import annotations

import time
from datetime import date

import ssl

import httpx

# System trust store (Windows/macOS) — SIAT serves an incomplete chain that certifi rejects.
SSL_CTX = ssl.create_default_context()

URL = "https://cbu.uz/ru/arkhiv-kursov-valyut/json/{ccy}/{d}/"


def fetch_month_rates(start_year: int, ccy: str = "USD") -> list[dict]:
    """USD rate on the 1st day of each month from start_year to today."""
    out = []
    today = date.today()
    y, m = start_year, 1
    with httpx.Client(timeout=20, verify=SSL_CTX, headers={"User-Agent": "NarxAI-hackathon/0.1"}) as c:
        while (y, m) <= (today.year, today.month):
            d = date(y, m, 1)
            for attempt in range(3):
                try:
                    r = c.get(URL.format(ccy=ccy, d=d.isoformat()))
                    r.raise_for_status()
                    data = r.json()
                    if data:
                        out.append({"period": d.isoformat(), "usd_uzs": float(data[0]["Rate"])})
                    break
                except Exception:
                    time.sleep(1 + attempt)
            m += 1
            if m > 12:
                y, m = y + 1, 1
    return out
