"""Write the Power BI project analytics/dashboard/NarxAI_Signals.pbip (3 pages) from the warehouse and model outputs.

    python analytics/dashboard/make_pbi.py     # after analytics/run_all.py, then open the .pbip and press Refresh

Regional signals only. Every page states the source and that a signal means "needs checking".
The generated project holds a local folder path, so it is not committed; the generator is.
"""
from __future__ import annotations

import json
import sqlite3
import sys
import uuid
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "analytics" / "eda"), str(ROOT / "analytics" / "anomaly")]
import model as M  # noqa: E402
from eda import NATIONAL  # noqa: E402
from scripts.powerbi_analytics import COORDS  # noqa: E402

HERE = Path(__file__).resolve().parent
DATA, PBI = HERE / "data", HERE / "project"
BLUE, ORANGE, RED, YELLOW, GRAY = "#2a78d6", "#eb6834", "#d03b3b", "#f0b429", "#c9c9c9"
TOPO = "uzbekistan_regions.topo.json"
SOURCE = "Источник: NarxStat, средние недельные цены по регионам. Сигнал требует проверки и не означает нарушения."
RECENT_WEEKS = 26


# ------------------------------------------------------------------ data
def export() -> dict[str, pd.DataFrame]:
    with sqlite3.connect(f"file:{M.DW.as_posix()}?mode=ro", uri=True) as con:
        d = pd.read_sql("select f.date, f.region, f.canonical_id, f.price, p.name, p.unit from fact_price_weekly f "
                        "join dim_product p using(canonical_id) where p.model_ready = 1 and f.region <> ?",
                        con, params=[NATIONAL], parse_dates=["date"])
        dq = pd.read_sql("select check_name, value, limit_rule, passed from dq_check", con)
    P = np.log(d.pivot_table(index="date", columns=["canonical_id", "region"], values="price"))
    reg = M.Regional(P)
    parts = []
    for cid, region in P.columns:
        x, o = P[cid, region], reg.others[cid, region]
        usual = (x - o).shift(1).rolling(26, min_periods=13).median()
        parts.append(pd.DataFrame({"date": P.index, "region": region, "canonical_id": cid,
                                   "price": np.exp(x).round(0), "expected": np.exp(o + usual).round(0)}))
    weekly = pd.concat(parts).dropna()
    weekly = weekly[weekly["date"] >= "2025-01-01"]
    sig = pd.read_csv(ROOT / "analytics/anomaly/output/signals.csv")
    sig = sig[sig["scope"] == "region"]
    last = pd.Timestamp(P.index.max())
    sig["is_recent"] = (pd.to_datetime(sig["last_week"]) > last - pd.Timedelta(weeks=RECENT_WEEKS)).astype(int)
    sig["group"] = sig["group"].map({"stable": "обычный", "volatile": "сезонный: сигнал слабее"})
    cols = ["first_week", "last_week", "region", "canonical_id", "product_name", "price", "expected", "excess_pct",
            "strength", "reason_1", "reason_2", "group", "action", "source", "is_recent"]
    sig = sig[sig["is_recent"] == 1]  # the queue is for current work; all episodes stay in analytics/anomaly/output/signals.csv
    signals = sig[cols].round({"price": 0, "expected": 0, "excess_pct": 1, "strength": 2})
    f = pd.read_csv(ROOT / "analytics/seal/output/sealed_2026-11-25_v2.csv")
    meta = json.loads((ROOT / "analytics/seal/output/sealed_2026-11-25_v2.json").read_text(encoding="utf-8"))
    names = d.groupby("canonical_id")["name"].first()
    f["product_name"] = f["canonical_id"].map(names)
    metrics = pd.DataFrame([{"horizon": int(h[0]), "naive_wape": m["wape_naive"], "model_wape": m["wape_model"],
                             "interval_coverage": round(m["interval_coverage_2026"] * 100, 1)}
                            for h, m in meta["backtest_2026"].items()])
    am = json.loads((ROOT / "analytics/anomaly/output/metrics.json").read_text(encoding="utf-8"))
    det = pd.DataFrame([r for r in am["regional"] if r["group"] == "stable"])[
        ["method", "step_10", "ramp4_10", "alarm_rate_2025_26"]]
    det = det.rename(columns={"step_10": "found_sharp_10pct", "ramp4_10": "found_slow_10pct"})
    det["found_sharp_10pct"] = (det["found_sharp_10pct"] * 100).round(0)
    det["found_slow_10pct"] = (det["found_slow_10pct"] * 100).round(0)
    det["weekly_alarm_pct"] = (det.pop("alarm_rate_2025_26") * 100).round(2)
    det["common_rise_alarm_pct"] = [round(am["hard_negative_15pct_in_all_regions"][m] * 100, 1) for m in det["method"]]
    det["method"] = det["method"].replace({"boosting": "Бустинг", "others' deviation": "Отклонение от других регионов",
                                           "isolation forest": "Isolation Forest", "weekly rise": "Простой рост за неделю"})
    product = d.groupby("canonical_id").agg(product_name=("name", "first"), unit=("unit", "first")).reset_index()
    region = pd.DataFrame([(r, *COORDS[r]) for r in sorted(P.columns.get_level_values(1).unique())], columns=["region", "lat", "lon"])
    dates = pd.DataFrame({"date": pd.date_range("2025-01-01", max(pd.to_datetime(f["target_week"]).max(), last))})
    weekly = weekly.assign(date=weekly["date"].dt.strftime("%Y-%m-%d"))
    dates["date"] = dates["date"].dt.strftime("%Y-%m-%d")
    sealed = f[["target_week", "horizon_weeks", "canonical_id", "product_name", "region", "unusual", "price_now", "forecast", "low_90", "high_90"]]
    sealed = sealed[sealed["region"] != NATIONAL]
    out = {"weekly": weekly, "signals": signals, "sealed": sealed, "forecast_test": metrics, "detector_test": det,
           "data_checks": dq, "threshold": pd.DataFrame({"factor": [round(1 + i / 10, 1) for i in range(9)]}), "dim_product": product, "dim_region": region, "dim_date": dates}
    DATA.mkdir(parents=True, exist_ok=True)
    for name, df in out.items():
        df.to_csv(DATA / f"{name}.csv", index=False, encoding="utf-8")
    return {n: pd.read_csv(DATA / f"{n}.csv") for n in out}


# ------------------------------------------------------------------ semantic model
DATES = {"date", "first_week", "last_week", "target_week"}
TEXT = {"region", "canonical_id", "product_name", "unit", "reason_1", "reason_2", "group", "action", "source",
        "method", "check_name", "value", "limit_rule"}
HIDDEN = {"is_recent", "canonical_id"}


def csv_table(name: str, df: pd.DataFrame, measures: list) -> dict:
    cols, types = [], []
    for c in df.columns:
        if c in DATES:
            dt, mt = "dateTime", "type date"
        elif c in TEXT:
            dt, mt = "string", "type text"
        elif pd.api.types.is_integer_dtype(df[c]):
            dt, mt = "int64", "Int64.Type"
        else:
            dt, mt = "double", "type number"
        col = {"name": c, "dataType": dt, "sourceColumn": c, "summarizeBy": "none"}
        if dt == "dateTime":
            col["formatString"] = "dd.MM.yyyy"
        if c in ("price", "expected", "price_now", "forecast", "low_90", "high_90"):
            col["formatString"] = "#,0"
        if c in ("lat", "lon"):
            col["dataCategory"] = {"lat": "Latitude", "lon": "Longitude"}[c]
        if c in HIDDEN:
            col["isHidden"] = True
        cols.append(col)
        types.append(f'{{"{c}", {mt}}}')
    expr = ["let",
            f'    Source = Csv.Document(File.Contents(DataFolder & "{name}.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),',
            "    Headers = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),",
            f'    Typed = Table.TransformColumnTypes(Headers, {{{", ".join(types)}}}, "en-US")', "in", "    Typed"]
    t = {"name": name, "columns": cols,
         "partitions": [{"name": name, "mode": "import", "source": {"type": "m", "expression": expr}}]}
    if measures:
        t["measures"] = [{"name": n, "expression": e, **({"formatString": f} if f else {})} for n, e, f in measures]
    return t


THR = "VAR t = SELECTEDVALUE(threshold[factor], 1)"
MEASURES = {
    "signals": [
        ("Сигналов за 26 недель", "CALCULATE(COUNTROWS(signals), signals[is_recent] = 1) + 0", "#,0"),
        ("Сигналов выше порога", f"{THR} RETURN CALCULATE(COUNTROWS(signals), signals[is_recent] = 1, signals[strength] >= t) + 0", "#,0"),
        ("Цвет уровня", f'VAR n = [Сигналов выше порога] RETURN SWITCH(TRUE(), n = 0, "{GRAY}", n = 1, "{YELLOW}", "{RED}")', None),
        ("Регион с самым сильным сигналом", """VAR s = CALCULATE(MAX(signals[strength]), signals[is_recent] = 1)
RETURN CONCATENATEX(FILTER(signals, signals[is_recent] = 1 && signals[strength] = s), signals[region] & ": " & signals[product_name], ", ")""", None),
    ],
    "dim_region": [("Долгота", "AVERAGE(dim_region[lon])", "0.0"), ("Широта", "AVERAGE(dim_region[lat])", "0.0")],
    "weekly": [
        ("Цена", "IF(HASONEVALUE(dim_product[canonical_id]), AVERAGE(weekly[price]))", "#,0"),
        ("Ожидаемая цена", "IF(HASONEVALUE(dim_product[canonical_id]), AVERAGE(weekly[expected]))", "#,0"),
        ("Отклонение, %", "IF(NOT ISBLANK([Цена]) && NOT ISBLANK([Ожидаемая цена]), DIVIDE([Цена], [Ожидаемая цена]) * 100 - 100)", "0.0"),
    ],
    "sealed": [
        ("Прогноз", "IF(HASONEVALUE(dim_product[canonical_id]), AVERAGE(sealed[forecast]))", "#,0"),
        ("Нижняя граница 90%", "IF(HASONEVALUE(dim_product[canonical_id]), AVERAGE(sealed[low_90]))", "#,0"),
        ("Верхняя граница 90%", "IF(HASONEVALUE(dim_product[canonical_id]), AVERAGE(sealed[high_90]))", "#,0"),
    ],
    "data_checks": [
        ("Проверок пройдено", 'SUM(data_checks[passed]) & " из " & COUNTROWS(data_checks)', None),
    ],
}


def build_model(data: dict[str, pd.DataFrame]) -> dict:
    tables = [csv_table(n, df, MEASURES.get(n, [])) for n, df in data.items()]
    links = [("weekly", "region", "dim_region", "region"), ("weekly", "canonical_id", "dim_product", "canonical_id"),
             ("weekly", "date", "dim_date", "date"), ("signals", "region", "dim_region", "region"),
             ("signals", "canonical_id", "dim_product", "canonical_id"), ("sealed", "region", "dim_region", "region"),
             ("sealed", "canonical_id", "dim_product", "canonical_id"), ("sealed", "target_week", "dim_date", "date")]
    rels = [{"name": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{a}.{c}")), "fromTable": a, "fromColumn": c, "toTable": b, "toColumn": k}
            for a, c, b, k in links]
    folder = str(DATA) + "\\"
    return {"compatibilityLevel": 1567,
            "model": {"culture": "ru-RU", "defaultPowerBIDataSourceVersion": "powerBI_V3", "sourceQueryCulture": "en-US",
                      "tables": tables, "relationships": rels,
                      "expressions": [{"name": "DataFolder", "kind": "m", "expression":
                                       f'"{folder}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]'}],
                      "annotations": [{"name": "__PBI_TimeIntelligenceEnabled", "value": "0"}]}}


# ------------------------------------------------------------------ report
RU = {"last_week": "Неделя", "region": "Регион", "product_name": "Товар", "price": "Цена, сум", "expected": "Ожидаемая, сум",
      "excess_pct": "Превышение, %", "strength": "Сила", "reason_1": "Причина 1", "reason_2": "Причина 2", "group": "Группа",
      "action": "Действие", "check_name": "Проверка", "value": "Значение", "limit_rule": "Норма", "passed": "Пройдено",
      "method": "Метод", "found_sharp_10pct": "Резкий рост", "found_slow_10pct": "Медленный рост", "weekly_alarm_pct": "Сигналов в неделю, %",
      "common_rise_alarm_pct": "Ложных при общем росте, %", "horizon": "Недель вперёд", "naive_wape": "Наивный", "model_wape": "Модель",
      "interval_coverage": "Охват интервала", "factor": "Порог"}


def lit(v: str) -> dict:
    return {"expr": {"Literal": {"Value": v}}}


def color(hex_: str) -> dict:
    return {"solid": {"color": lit(f"'{hex_}'")}}


def visual(n, kind, box, roles, title="", objects=None, order=None) -> dict:
    x, y, w, h = box
    aliases, select, projections = {}, [], {}
    for role, fields in roles.items():
        for k, table, field in fields:
            alias = aliases.setdefault(table, f"t{len(aliases)}")
            ref = f"{table}.{field}"
            if not any(s["Name"] == ref for s in select):
                key = "Column" if k == "c" else "Measure"
                select.append({key: {"Expression": {"SourceRef": {"Source": alias}}, "Property": field}, "Name": ref})
            projections.setdefault(role, []).append({"queryRef": ref})
    single = {"visualType": kind, "drillFilterOtherVisuals": True}
    if select:
        query = {"Version": 2, "From": [{"Name": a, "Entity": t, "Type": 0} for t, a in aliases.items()], "Select": select}
        if order:
            k, table, field = order
            key = "Column" if k == "c" else "Measure"
            query["OrderBy"] = [{"Direction": 2, "Expression": {key: {"Expression": {"SourceRef": {"Source": aliases[table]}}, "Property": field}}}]
        single["projections"], single["prototypeQuery"] = projections, query
    names = {q["queryRef"]: {"displayName": RU[q["queryRef"].split(".", 1)[1]]}
             for ps in projections.values() for q in ps if q["queryRef"].split(".", 1)[1] in RU}
    if names:
        single["columnProperties"] = names
    if objects:
        single["objects"] = objects
    if title:
        safe = title.replace("'", "''")
        single["vcObjects"] = {"title": [{"properties": {"show": lit("true"), "text": lit(f"'{safe}'"), "fontSize": lit("12D"), "fontColor": color("#333333")}}]}
    config = {"name": uuid.uuid5(uuid.NAMESPACE_URL, f"s{n}-{title}-{x}-{y}-{kind}").hex[:20],
              "layouts": [{"id": 0, "position": {"x": x, "y": y, "z": n, "width": w, "height": h, "tabOrder": n}}], "singleVisual": single}
    return {"x": x, "y": y, "z": n, "width": w, "height": h, "filters": "[]", "config": json.dumps(config, ensure_ascii=False)}


def text(n, box, value, size="16pt") -> dict:
    return visual(n, "textbox", box, {}, objects={"general": [{"properties": {"paragraphs": [
        {"textRuns": [{"value": value, "textStyle": {"fontSize": size}}]}]}}]})


def two_colors(first: str, second: str) -> dict:
    return {"dataPoint": [{"properties": {"fill": color(c)}, "selector": {"metadata": ref}}
                          for ref, c in ((first, BLUE), (second, ORANGE))]}


C = lambda t, f: ("c", t, f)  # noqa: E731
Me = lambda t, f: ("m", t, f)  # noqa: E731
REGION, PRODUCT, DATE = C("dim_region", "region"), C("dim_product", "product_name"), C("dim_date", "date")


def slicer(n, box, field, title, chosen=None):
    obj = {"data": [{"properties": {"mode": lit("'Dropdown'")}}], "header": [{"properties": {"show": lit("false")}}]}
    if chosen:
        safe = chosen.replace("'", "''")
        obj["general"] = [{"properties": {"filter": {"filter": {
            "Version": 2, "From": [{"Name": "d", "Entity": field[1], "Type": 0}],
            "Where": [{"Condition": {"In": {"Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "d"}}, "Property": field[2]}}],
                                            "Values": [[lit(f"'{safe}'")["expr"]]]}}}]}}}}]
    return visual(n, "slicer", box, {"Values": [field]}, title, obj)


def pages(top: tuple[str, str]) -> list:
    # gray: no signal, yellow: 1, red: 2 or more, for the chosen threshold
    by_level = {"dataPoint": [{"properties": {"fill": {"solid": {"color": {"expr": {"Measure": {
        "Expression": {"SourceRef": {"Entity": "signals"}}, "Property": "Цвет уровня"}}}}}},
        "selector": {"data": [{"dataViewWildcard": {"matchingOption": 1}}]}}]}
    blue = {"dataPoint": [{"properties": {"fill": color(BLUE)}}]}
    p1 = [text(0, (16, 6, 800, 64), "NarxAI: где цены растут сильнее, чем в других регионах", "18pt"),
          slicer(1, (1000, 6, 264, 64), PRODUCT, "Товар"),
          visual(2, "card", (16, 76, 300, 100), {"Values": [Me("signals", "Сигналов за 26 недель")]}, "Сигналов за 26 недель"),
          visual(3, "card", (324, 76, 300, 100), {"Values": [Me("signals", "Сигналов выше порога")]}, "Из них выше порога"),
          slicer(4, (632, 76, 220, 100), C("threshold", "factor"), "Порог силы сигнала (What-If)"),
          visual(5, "card", (860, 76, 404, 100), {"Values": [Me("signals", "Регион с самым сильным сигналом")]}, "Самый сильный сигнал",
                 {"labels": [{"properties": {"fontSize": lit("14D")}}], "categoryLabels": [{"properties": {"show": lit("false")}}]}),
          visual(6, "shapeMap", (16, 184, 700, 480), {"Category": [REGION], "Value": [Me("signals", "Сигналов выше порога")]},
                 "Карта сигналов по регионам", by_level | {"shape": [{"properties": {"map": {"geoJson": {
                     "type": lit("'packaged'"), "name": lit(f"'{TOPO}'"),
                     "content": {"expr": {"ResourcePackageItem": {"PackageName": "RegisteredResources", "PackageType": 1, "ItemName": TOPO}}}}},
                     "projectionEnum": lit("'mercator'")}}]}),
          visual(7, "clusteredBarChart", (724, 184, 540, 480), {"Category": [REGION], "Y": [Me("signals", "Сигналов выше порога")]},
                 "Сигналы по регионам", by_level, order=Me("signals", "Сигналов выше порога")),
          text(8, (16, 668, 1248, 50), "Серый: сигналов нет, жёлтый: 1, красный: 2 и больше: больше проверок, не нарушение. " + SOURCE
               + " Границы: © OpenStreetMap contributors, geoBoundaries, ODbL.", "10pt")]
    q = [C("signals", "last_week"), REGION, PRODUCT] + [C("signals", c) for c in ["price", "expected", "excess_pct", "strength", "reason_1", "reason_2", "group", "action"]]
    p2 = [text(0, (16, 6, 640, 64), "Очередь проверки и доказательства", "18pt"),
          slicer(1, (720, 6, 264, 64), REGION, "Регион"), slicer(2, (1000, 6, 264, 64), PRODUCT, "Товар"),
          visual(3, "tableEx", (16, 76, 1248, 270), {"Values": q}, "Очередь за 26 недель, новые сверху; нажмите строку. Сила = отношение балла к порогу, не вероятность",
                 order=C("signals", "last_week")),
          visual(4, "lineChart", (16, 354, 820, 300), {"Category": [DATE], "Y": [Me("weekly", "Цена"), Me("weekly", "Ожидаемая цена")]},
                 "Цена и ожидаемая цена, сум (нажмите строку очереди)", two_colors("weekly.Цена", "weekly.Ожидаемая цена")),
          visual(5, "lineChart", (844, 354, 420, 300), {"Category": [DATE], "Y": [Me("weekly", "Отклонение, %")]}, "Отклонение от ожидаемой, %", blue),
          text(6, (16, 662, 1248, 50), SOURCE + " Ожидаемая цена = медиана других регионов + обычная разница за полгода.", "11pt")]
    p3 = [text(0, (16, 6, 800, 64), "Почему этому можно доверять: данные, тест, запечатанный прогноз", "18pt"),
          slicer(1, (850, 6, 200, 64), REGION, "Регион", top[0]), slicer(2, (1060, 6, 204, 64), PRODUCT, "Товар", top[1]),
          visual(3, "card", (16, 76, 240, 90), {"Values": [Me("data_checks", "Проверок пройдено")]}, "Проверки данных"),
          visual(4, "tableEx", (264, 76, 1000, 150), {"Values": [C("data_checks", c) for c in ["check_name", "value", "limit_rule", "passed"]]}, "Контроль данных перед публикацией"),
          visual(5, "tableEx", (16, 234, 620, 170), {"Values": [C("detector_test", c) for c in ["method", "found_sharp_10pct", "found_slow_10pct", "weekly_alarm_pct", "common_rise_alarm_pct"]]},
                 "Тест: доля найденных искусственных ростов +10%, % (обычные товары)"),
          visual(6, "tableEx", (644, 234, 620, 170), {"Values": [C("forecast_test", c) for c in ["horizon", "naive_wape", "model_wape", "interval_coverage"]]},
                 "Прогноз 2026: ошибка WAPE %, охват интервала 90%"),
          visual(7, "lineChart", (16, 412, 1248, 240), {"Category": [DATE], "Y": [Me("sealed", "Прогноз"), Me("sealed", "Нижняя граница 90%"), Me("sealed", "Верхняя граница 90%")]},
                 "Запечатанный прогноз (выберите товар и регион)"),
          text(8, (16, 660, 1248, 54), "Найденные искусственные росты — это не точность в реальной жизни. Сезонные овощи обнаруживаются слабее. "
               "Прогноз записан до новой недели NarxStat и не меняется.", "11pt")]
    return [("Карта", p1), ("Очередь и доказательства", p2), ("Доверие", p3)]


def build_report(top: tuple[str, str]) -> dict:
    return {"config": json.dumps({"version": "5.43", "themeCollection": {}, "activeSectionIndex": 0}), "layoutOptimization": 0,
            "resourcePackages": [{"resourcePackage": {"name": "RegisteredResources", "type": 1, "disabled": False,
                                  "items": [{"name": TOPO, "path": TOPO, "type": 200}]}}],
            "sections": [{"name": f"ReportSection{i}", "displayName": n, "displayOption": 1, "width": 1280, "height": 720,
                          "ordinal": i, "config": "{}", "filters": "[]", "visualContainers": v} for i, (n, v) in enumerate(pages(top))]}


def dump(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    data = export()
    newest = data["signals"].sort_values(["last_week", "strength"], ascending=False).iloc[0]  # rule, not a hand-picked example
    top = (newest["region"], newest["product_name"])
    dump(PBI / "NarxAI_Signals.pbip", {"version": "1.0", "artifacts": [{"report": {"path": "NarxAI_Signals.Report"}}], "settings": {"enableAutoRecovery": True}})
    dump(PBI / "NarxAI_Signals.SemanticModel/definition.pbism", {"version": "1.0", "settings": {}})
    model = build_model(data)
    dump(PBI / "NarxAI_Signals.SemanticModel/model.bim", model)
    dump(PBI / "NarxAI_Signals.Report/definition.pbir", {"version": "1.0", "datasetReference": {"byPath": {"path": "../NarxAI_Signals.SemanticModel"}, "byConnection": None}})
    dump(PBI / "NarxAI_Signals.Report/report.json", build_report(top))
    res = PBI / "NarxAI_Signals.Report/StaticResources/RegisteredResources"
    res.mkdir(parents=True, exist_ok=True)
    (res / TOPO).write_bytes((HERE / TOPO).read_bytes())
    known = {(t["name"], f["name"]) for t in model["model"]["tables"] for f in t["columns"] + t.get("measures", [])}
    used, count = set(), 0
    for _, vs in pages(top):
        for v in vs:
            count += 1
            x, y, w, h = v["x"], v["y"], v["width"], v["height"]
            assert x >= 0 and y >= 0 and x + w <= 1280 and y + h <= 720, "visual outside the page"
            for s in (json.loads(v["config"])["singleVisual"].get("prototypeQuery") or {}).get("Select", []):
                used.add(tuple(s["Name"].split(".", 1)))
        for i, a in enumerate(vs):
            for b in vs[i + 1:]:
                assert (a["x"] + a["width"] <= b["x"] or b["x"] + b["width"] <= a["x"] or a["y"] + a["height"] <= b["y"]
                        or b["y"] + b["height"] <= a["y"]), "visuals overlap"
    assert not used - known, f"fields missing from the model: {used - known}"
    for t, key in (("dim_region", "region"), ("dim_product", "canonical_id"), ("dim_date", "date")):
        assert data[t][key].is_unique, t
    assert set(data["signals"]["region"]) <= set(data["dim_region"]["region"])
    print(f"{PBI / 'NarxAI_Signals.pbip'}: 3 pages, {count} visuals, {len(used)} fields checked")
    print({n: len(df) for n, df in data.items()})
    print(data["signals"].sort_values("strength", ascending=False).head(5)[["last_week", "region", "product_name", "excess_pct", "strength"]].to_string(index=False))


if __name__ == "__main__":
    main()
