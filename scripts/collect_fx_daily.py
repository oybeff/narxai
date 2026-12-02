"""Daily official exchange rates of the Central Bank of Uzbekistan -> data/analytics/fx_daily.csv.

Source: https://cbu.uz/ru/arkhiv-kursov-valyut/json/<CCY>/<YYYY-MM-DD>/
The API answers a date with the rate in force on it; `rate_date` is the day that rate
was set, so weekends repeat the previous one. Safe to re-run: days already saved are skipped.
Only the dates build_dataset.py needs are requested.
Run: python scripts/collect_fx_daily.py
"""
import csv
import datetime as dt
import ssl
import time
from pathlib import Path

import httpx

OUT = Path(__file__).resolve().parents[1] / "data" / "analytics" / "fx_daily.csv"
URL = "https://cbu.uz/ru/arkhiv-kursov-valyut/json/{ccy}/{day}/"
COLS = ["date", "ccy", "uzs_per_unit", "nominal", "rate_date"]
CURRENCIES = ["USD"]  # one request per day per currency; add more if needed
PAUSE = 1.0  # seconds between requests: the server drops fast clients
START = dt.date(2021, 1, 1)


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if OUT.exists():
        with open(OUT, encoding="utf-8") as f:
            done = {(r["date"], r["ccy"]) for r in csv.DictReader(f)}
    new_file = not OUT.exists()
    # only the dates the dataset uses: NarxStat Wednesdays since 2023 and the last 120+ days
    today = dt.date.today()
    first_wed = dt.date(2023, 1, 4)
    weekly = {first_wed + dt.timedelta(7 * i) for i in range((today - first_wed).days // 7 + 1)}
    recent = {today - dt.timedelta(i) for i in range(190) if today - dt.timedelta(i) <= today}
    days = sorted(weekly | recent)
    failed = 0
    with httpx.Client(timeout=30, verify=ssl.create_default_context()) as client, \
            open(OUT, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, lineterminator="\n")
        if new_file:
            w.writeheader()
        for ccy in CURRENCIES:
            for day in days:
                if (day.isoformat(), ccy) in done:
                    continue
                for attempt in range(5):
                    try:
                        r = client.get(URL.format(ccy=ccy, day=day.isoformat()))
                        r.raise_for_status()
                        row = r.json()[0]
                        break
                    except Exception as e:
                        error = type(e).__name__
                        time.sleep(10 * (attempt + 1))  # back off, the server asked us to slow down
                else:  # keep going, report at the end; a re-run fills the gaps
                    failed += 1
                    print(f"{ccy} {day}: {error}", flush=True)
                    if failed > 10:
                        raise SystemExit("too many failures, stopping")
                    continue
                nominal = float(row["Nominal"])
                w.writerow({"date": day.isoformat(), "ccy": ccy,
                            "uzs_per_unit": round(float(row["Rate"]) / nominal, 4),
                            "nominal": int(nominal),
                            "rate_date": dt.datetime.strptime(row["Date"], "%d.%m.%Y").date().isoformat()})
                f.flush()
                time.sleep(PAUSE)
            print(f"{ccy} done", flush=True)
    print(f"failed requests: {failed}")


if __name__ == "__main__":
    main()
