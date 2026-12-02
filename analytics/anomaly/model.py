"""Price-rise signals on real weekly prices: regional (against the other regions) and nationwide.

    python analytics/anomaly/model.py

Fit on weeks before 2024, thresholds from 2024, everything reported on 2025-2026.
There are no labelled real cases: detection rates come from ARTIFICIAL rises added to real
held-out series, so they measure sensitivity, not precision. A signal means "needs checking".
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor, IsolationForest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "analytics" / "eda")]
from eda import NATIONAL  # noqa: E402

OUT = Path(__file__).resolve().parent / "output"
DW = ROOT / "analytics/warehouse/output/narxai_dw.sqlite"
CAL, TEST = pd.Timestamp("2024-01-01"), pd.Timestamp("2025-01-01")
SEEDS = range(5)
RATE = 0.005                 # target weekly alarm rate per series
NAT_RATE, MIN_RISING = 0.01, 0.7  # nationwide: target weekly alarm rate, minimum share of rising regions
VOLATILE = 0.05              # weekly std before 2024, seasonal vegetables
F = ["raw", "peer", "season", "gap26", "peer4", "prev", "log_season_scale", "log_scale", "gap_d1"]
SHAPES, SIZES = ("step", "ramp4", "spike2"), (0.05, 0.10, 0.20)
REASONS = {"raw": "рост за неделю необычно велик для этого ряда", "peer": "рост сильнее, чем в других регионах",
           "season": "рост необычен для этого сезона", "gap26": "наценка к другим регионам выше обычной за полгода",
           "peer4": "за 4 недели обгоняет другие регионы"}


def robust(x) -> float:
    x = np.asarray(x, float)
    return max(1.4826 * float(np.nanmedian(np.abs(x - np.nanmedian(x)))), 0.003)


class Regional:
    def __init__(self, P: pd.DataFrame):
        self.P, self.cols = P, list(P.columns)
        self.month = np.asarray(P.index.month)
        self.fit, self.cal, self.test = P.index < CAL, (P.index >= CAL) & (P.index < TEST), P.index >= TEST
        self.others = {}  # median of the OTHER regions
        for p in {c[0] for c in self.cols}:
            for r in P[p].columns:
                self.others[p, r] = P[p].drop(columns=r).median(axis=1)
        raw = {c: P[c].diff() for c in self.cols}
        gap1 = {c: (P[c] - self.others[c]).diff() for c in self.cols}
        self.s_raw = {c: robust(raw[c][self.fit]) for c in self.cols}
        self.s_gap = {c: robust(gap1[c][self.fit]) for c in self.cols}
        self.volatile = {c: bool(raw[c][self.fit].std() > VOLATILE) for c in self.cols}
        self.s_season = {}
        for p in {c[0] for c in self.cols}:
            A = np.column_stack([gap1[c][self.fit].values for c in self.cols if c[0] == p])
            for k in range(1, 13):
                near = np.isin(self.month[self.fit], [(k - 2) % 12 + 1, k, k % 12 + 1])
                s = robust(A[near].ravel())
                for c in self.cols:
                    if c[0] == p:
                        self.s_season[c, k] = s
        self.base = {c: self.features(c, P[c]) for c in self.cols}

    def features(self, c, x: pd.Series) -> pd.DataFrame:
        g = x - self.others[c]
        d = g.diff()
        s = np.array([self.s_season[c, k] for k in self.month])
        return pd.DataFrame({
            "raw": x.diff() / self.s_raw[c], "peer": d / self.s_gap[c], "season": d / s,
            "gap26": (g - g.shift(1).rolling(26, min_periods=13).median()) / s, "peer4": g.diff(4) / s,
            "prev": d.shift(1) / s, "log_season_scale": np.log(s), "log_scale": np.log(self.s_gap[c]), "gap_d1": d})

    def rows(self, mask) -> pd.DataFrame:
        parts = [self.base[c][mask].assign(volatile=self.volatile[c]) for c in self.cols]
        return pd.concat(parts).replace([np.inf, -np.inf], np.nan).dropna()

    def inject(self, mask, n, rng, window, sizes=SIZES) -> list:
        idx, out = np.where(mask)[0], []
        while len(out) < n:
            c, i = self.cols[rng.integers(len(self.cols))], int(rng.choice(idx[2:-6]))
            if self.P[c].iloc[i - 2:i + 6].isna().any():
                continue
            z, kind = sizes[rng.integers(len(sizes))], SHAPES[rng.integers(len(SHAPES))]
            a, full = np.zeros(len(self.P)), np.log(1 + z)
            if kind == "spike2":
                a[i:i + 2] = full
            else:
                a[i:] = full
            if kind == "ramp4":
                a[i:i + 4] = full * np.arange(1, 5) / 4
            out.append((z, kind, self.volatile[c], self.features(c, self.P[c] + a).iloc[i:i + window]))
        return out

    def train(self, seed: int):
        rng = np.random.default_rng(seed)
        neg = self.rows(self.fit)
        pos = pd.concat([d if k == "ramp4" else d.iloc[[0]]
                         for _, k, _, d in self.inject(self.fit, 3000, rng, 4, (0.05, 0.08, 0.10, 0.15, 0.20))]).dropna()
        X = pd.concat([neg[F], pos[F]])
        y = np.r_[np.zeros(len(neg)), np.ones(len(pos))]
        model = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, l2_regularization=1.0,
                                               random_state=seed).fit(X, y)
        iso = IsolationForest(n_estimators=200, random_state=seed).fit(neg[F])
        # a rise signal needs a rise and a price above the usual gap to the other regions
        up = lambda d: (((d["gap_d1"] > 0) | (d["peer4"] > 0)) & (d["gap26"] > 0)).values  # noqa: E731
        return {"weekly rise": lambda d: d["raw"].values, "others' deviation": lambda d: np.where(d["gap26"] > 0, d["peer"], -9.0),
                "isolation forest": lambda d: np.where(up(d), -iso.score_samples(d[F].fillna(0)), -9.0),
                "boosting": lambda d: np.where(up(d), model.predict_proba(d[F])[:, 1], 0.0)}

    def evaluate(self) -> tuple[list, list, dict]:
        detect, calib, keep = [], [], {}
        cal, test = self.rows(self.cal), self.rows(self.test)
        for seed in SEEDS:
            methods = self.train(seed)
            inj = self.inject(self.test, 1500, np.random.default_rng(1000 + seed), 5)
            for name, score in methods.items():
                for v in (False, True):
                    sc, st = score(cal[cal["volatile"] == v]), score(test[test["volatile"] == v])
                    thr = np.quantile(sc, 1 - RATE)
                    rec = {"method": name, "group": "volatile" if v else "stable", "seed": seed,
                           "alarm_rate_2025_26": float((st > thr).mean())}
                    for k in SHAPES:
                        for z in SIZES:
                            hits = [(score(d) > thr).any() for zz, kk, vv, d in inj if (zz, kk, vv) == (z, k, v)]
                            rec[f"{k}_{int(z * 100)}"] = float(np.mean(hits))
                    detect.append(rec)
                    if seed == 0 and name in ("boosting", "others' deviation"):
                        for target in (0.005, 0.01, 0.02):
                            calib.append({"method": name, "group": rec["group"], "target": target,
                                          "realised": float((st > np.quantile(sc, 1 - target)).mean())})
                    if seed == 0 and name == "boosting":
                        keep[v] = thr
            if seed == 0:
                keep["score"] = methods["boosting"]
        return detect, calib, keep

    def hard_negative(self, n: int = 300, size: float = 0.15) -> list:
        """The SAME rise in every region must not raise a regional alarm: share of series with an alarm within 5 weeks."""
        out = []
        cal = self.rows(self.cal)
        for seed in SEEDS:
            methods, rng, hits = self.train(seed), np.random.default_rng(2000 + seed), []
            thr = {(v, m): np.quantile(f(cal[cal["volatile"] == v]), 1 - RATE) for v in (False, True) for m, f in methods.items()}
            while len(hits) < n:
                c, i = self.cols[rng.integers(len(self.cols))], int(rng.choice(np.where(self.test)[0][2:-6]))
                if self.P[c].iloc[i - 2:i + 6].isna().any():
                    continue
                a = pd.Series(0.0, self.P.index)
                a.iloc[i:] = np.log(1 + size)
                keep = self.others[c]
                self.others[c] = keep + a
                f = self.features(c, self.P[c] + a).iloc[i:i + 5]
                self.others[c] = keep
                b, v = self.base[c].iloc[i:i + 5], self.volatile[c]
                hits.append({m: bool((fn(f) > thr[v, m]).any()) for m, fn in methods.items()}
                            | {f"{m} (no rise added)": bool((fn(b) > thr[v, m]).any()) for m, fn in methods.items()})
            out.append(pd.DataFrame(hits).mean())
        return pd.DataFrame(out).mean().round(3).to_dict()

    def signals(self, keep: dict) -> pd.DataFrame:
        out = []
        for c in self.cols:
            d = self.base[c]
            x, o = self.P[c], self.others[c]
            usual = (x - o).shift(1).rolling(26, min_periods=13).median()
            d = d[self.test].replace([np.inf, -np.inf], np.nan).dropna()
            if d.empty:
                continue
            score = keep["score"](d)
            thr = keep[self.volatile[c]]
            for t, s in zip(d.index[score > thr], score[score > thr]):
                top = d.loc[t, list(REASONS)].sort_values(ascending=False).head(2)
                out.append({"date": t, "canonical_id": c[0], "region": c[1], "scope": "region", "price": np.exp(x[t]),
                            "expected": np.exp(o[t] + usual[t]), "score": s, "strength": s / thr,
                            "group": "volatile" if self.volatile[c] else "stable",
                            "reason_1": REASONS[top.index[0]], "z_1": top.iloc[0],
                            "reason_2": REASONS[top.index[1]], "z_2": top.iloc[1]})
        return pd.DataFrame(out)


class National:
    """Nationwide jump: the median price of all regions against a one-week forecast that does not know it."""

    def __init__(self, P: pd.DataFrame):
        self.N = N = P.T.groupby(level=0).median().T
        self.R = P
        self.prods = list(N.columns)
        self.wk, self.yr = N.index.isocalendar().week.astype(int).values, N.index.year.values
        self.fit, self.cal, self.test = N.index < CAL, (N.index >= CAL) & (N.index < TEST), N.index >= TEST
        self.season = {p: self.usual(N[p]) for p in self.prods}
        tr = pd.concat([self.X(N[p], p).assign(y=N[p].diff())[self.fit] for p in self.prods]).dropna(subset=["y", "l13"])
        self.model = HistGradientBoostingRegressor(max_iter=150, learning_rate=0.05, loss="absolute_error",
                                                   min_samples_leaf=40, random_state=0).fit(tr.drop(columns="y"), tr["y"])
        self.volatile = {p: bool(N[p].diff()[self.fit].std() > 0.03) for p in self.prods}
        self.scale = {p: robust(self.resid(N[p], p)[self.fit]) for p in self.prods}
        # one rule for both groups, chosen before looking at 2025-2026
        self.thr = {v: np.nanquantile(np.concatenate([self.z(N[p], p)[self.cal].values for p in self.prods
                                                      if self.volatile[p] == v]), 1 - NAT_RATE) for v in (False, True)}

    def usual(self, x: pd.Series) -> pd.Series:
        """Median change in the same week +-2 of EARLIER years."""
        d, out = x.diff().values, np.full(len(x), np.nan)
        for i in range(len(x)):
            dist = np.abs(self.wk - self.wk[i])
            m = (self.yr < self.yr[i]) & (np.minimum(dist, 52 - dist) <= 2) & ~np.isnan(d)
            if m.sum() >= 5:
                out[i] = np.median(d[m])
        return pd.Series(out, x.index)

    def X(self, x, p) -> pd.DataFrame:
        z = x.shift(1)
        return pd.DataFrame({"l1": z.diff(), "l4": z.diff(4), "l13": z.diff(13), "season": self.season[p],
                             "product": self.prods.index(p), "week": self.wk}, index=x.index)

    def resid(self, x, p) -> pd.Series:
        return x.diff() - pd.Series(self.model.predict(self.X(x, p)), x.index)

    def rising_share(self, x, p) -> pd.Series:
        """Share of regions that rose this week; x may carry an artificial nationwide rise."""
        added = (x - self.N[p]).diff().fillna(0)
        d = self.R[p].diff().add(added, axis=0)
        return (d > 0).sum(axis=1) / d.notna().sum(axis=1)

    def z(self, x, p) -> pd.Series:
        ok = (x.diff() > 0) & (self.rising_share(x, p) >= MIN_RISING)
        return (self.resid(x, p) / self.scale[p]).where(ok, -9.0)

    def evaluate(self) -> list:
        out = []
        raw_scale = {p: robust(self.N[p].diff()[self.fit]) for p in self.prods}
        for v in (False, True):
            ps = [p for p in self.prods if self.volatile[p] == v]
            naive = lambda x, p: x.diff() / raw_scale[p]  # noqa: E731
            for name, fn in (("weekly rise", naive), ("forecast residual", self.z)):
                thr = np.nanquantile(np.concatenate([fn(self.N[p], p)[self.cal].values for p in ps]), 1 - NAT_RATE)
                clean = np.concatenate([fn(self.N[p], p)[self.test].values for p in ps])
                rec = {"method": name, "group": "volatile" if v else "stable", "target": NAT_RATE,
                       "alarm_rate_2025_26": float(np.nanmean(clean > thr))}
                for kind in ("step", "ramp8"):
                    for z in SIZES:
                        hit = []
                        for p in ps:
                            for i in np.where(self.test)[0][2:-9:3]:
                                a = np.zeros(len(self.N))
                                a[i:] = np.log(1 + z)
                                if kind == "ramp8":
                                    a[i:i + 8] = np.log(1 + z) * np.arange(1, 9) / 8
                                s = fn(self.N[p] + a, p).iloc[i:i + (2 if kind == "step" else 8)]
                                hit.append(bool((s > thr).any()))
                        rec[f"{kind}_{int(z * 100)}"] = float(np.mean(hit))
                out.append(rec)
        return out

    def signals(self) -> pd.DataFrame:
        out = []
        for p in self.prods:
            s, x, e = self.z(self.N[p], p), self.N[p], self.resid(self.N[p], p)
            thr = self.thr[self.volatile[p]]
            for t in x.index[self.test]:
                if s[t] > thr:
                    out.append({"date": t, "canonical_id": p, "region": NATIONAL, "scope": "national", "price": np.exp(x[t]),
                                "expected": np.exp(x[t] - e[t]), "score": s[t], "strength": s[t] / thr,
                                "group": "volatile" if self.volatile[p] else "stable",
                                "reason_1": f"рост в {int(round(self.rising_share(x, p)[t] * self.R[p].loc[t].notna().sum()))} из {int(self.R[p].loc[t].notna().sum())} регионов, выше прогноза на неделю", "z_1": s[t],
                                "reason_2": "", "z_2": np.nan})
        return pd.DataFrame(out)


def episodes(s: pd.DataFrame) -> pd.DataFrame:
    """Alarms of one series less than 5 weeks apart are one episode, kept by its strongest week."""
    s = s.sort_values(["scope", "canonical_id", "region", "date"]).copy()
    k = ["scope", "canonical_id", "region"]
    s["episode"] = (s.groupby(k)["date"].diff().dt.days.fillna(999) > 35).groupby([s[c] for c in k]).cumsum()
    first = s.groupby(k + ["episode"])["date"].agg(first_week="min", last_week="max", weeks="count").reset_index()
    best = s.loc[s.groupby(k + ["episode"])["strength"].idxmax()]
    return best.merge(first, on=k + ["episode"]).drop(columns="episode")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(f"file:{DW.as_posix()}?mode=ro", uri=True) as con:
        d = pd.read_sql("select f.date, f.region, f.canonical_id, f.price, p.name from fact_price_weekly f "
                        "join dim_product p using(canonical_id) where p.model_ready = 1 and f.region <> ?",
                        con, params=[NATIONAL], parse_dates=["date"])
    names = d.groupby("canonical_id")["name"].first()
    P = np.log(d.pivot_table(index="date", columns=["canonical_id", "region"], values="price"))
    reg = Regional(P)
    detect, calib, keep = reg.evaluate()
    hard = reg.hard_negative()
    nat = National(P)
    nat_eval = nat.evaluate()
    sig = pd.concat([reg.signals(keep), nat.signals()], ignore_index=True)
    sig["product_name"] = sig["canonical_id"].map(names)
    sig["excess_pct"] = (sig["price"] / sig["expected"] - 1) * 100
    sig["action"] = "Требует проверки"
    sig["source"] = "NarxStat (weekly regional averages), https://narx.stat.uz/data"
    ep = episodes(sig)
    for t in (sig, ep):
        t["date"] = t["date"].dt.strftime("%Y-%m-%d")
    for c in ("first_week", "last_week"):
        ep[c] = ep[c].dt.strftime("%Y-%m-%d")
    det = pd.DataFrame(detect)
    mean = det.drop(columns="seed").groupby(["group", "method"]).mean().round(3).reset_index()
    sd = det.groupby(["group", "method"])["step_10"].std().round(3).reset_index(name="step_10_sd_over_seeds")
    metrics = {"design": "fit < 2024, thresholds 2024, test 2025-2026; artificial rises added to real held-out series",
               "target_weekly_alarm_rate": {"regional": RATE, "national": NAT_RATE}, "regional": mean.merge(sd).to_dict("records"),
               "calibration": calib, "hard_negative_15pct_in_all_regions": hard, "national": nat_eval,
               "signals": {"weekly_alarms": len(sig), "episodes": len(ep),
                           "by_scope": ep["scope"].value_counts().to_dict()},
               "limits": ["no labelled real cases: these are detection rates, not precision",
                          "the boosting model is trained on the same three shapes it is tested on",
                          "slow nationwide rises are not detected", "shop-level behaviour is not observable"]}
    sig.round(4).to_csv(OUT / "signals_weekly.csv", index=False, encoding="utf-8-sig")
    ep.round(4).to_csv(OUT / "signals.csv", index=False, encoding="utf-8-sig")
    (OUT / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    pd.set_option("display.width", 260, "display.max_columns", 30)
    print(mean.round(2).to_string(index=False))
    print(sd.to_string(index=False))
    print(pd.DataFrame(calib).round(4).to_string(index=False))
    print(pd.DataFrame(nat_eval).round(2).to_string(index=False))
    print("hard negative", hard)
    print(metrics["signals"])
    show = ["scope", "product_name", "region", "first_week", "last_week", "price", "expected", "excess_pct", "strength"]
    print(ep[ep["last_week"] >= "2026-10-01"].sort_values("excess_pct", ascending=False)[show].head(15).round(1).to_string(index=False))
    print(ep[(ep["scope"] == "national") & (ep["last_week"] >= "2026-06-01")][show].round(1).to_string(index=False))


if __name__ == "__main__":
    main()
