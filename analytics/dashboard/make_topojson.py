"""Region boundaries for the Power BI shape map: geoBoundaries GeoJSON -> TopoJSON keyed by our region names.

    python analytics/dashboard/make_topojson.py path/to/geoBoundaries-UZB-ADM1_simplified.geojson

Source: geoBoundaries gbOpen UZB ADM1 (OpenStreetMap, Wambacher), Open Database License 1.0, attribution required.
"""
import json
import sys
from pathlib import Path

REGIONS = {"UZ-AN": "Андижанская область", "UZ-NG": "Наманганская область", "UZ-FA": "Ферганская область",
           "UZ-QR": "Республика Каракалпакстан", "UZ-XO": "Хорезмская область", "UZ-NW": "Навоийская область",
           "UZ-SU": "Сурхандарьинская область", "UZ-SA": "Самаркандская область", "UZ-TO": "Ташкентская область",
           "UZ-SI": "Сырдарьинская область", "UZ-JI": "Джизакская область", "UZ-BU": "Бухарская область",
           "UZ-QA": "Кашкадарьинская область", "UZ-TK": "г. Ташкент"}
OUT = Path(__file__).resolve().parent / "uzbekistan_regions.topo.json"


def area(ring) -> float:
    return sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:])) / 2


def main(src: str) -> None:
    geo = json.loads(Path(src).read_text(encoding="utf-8"))
    arcs, geometries = [], []
    for f in geo["features"]:
        g = f["geometry"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        shape = []
        for poly in polys:
            rings = []
            for i, ring in enumerate(poly):
                ring = [[round(x, 4), round(y, 4)] for x, y in ring]
                if (area(ring) > 0) == (i == 0):  # outer rings clockwise, holes counter-clockwise (spherical renderers)
                    ring.reverse()
                rings.append([len(arcs)])
                arcs.append(ring)
            shape.append(rings)
        name = REGIONS[f["properties"]["shapeISO"]]
        geometries.append({"type": "MultiPolygon", "arcs": shape, "id": name, "properties": {"region": name}})
    assert len(geometries) == 14 and {g["id"] for g in geometries} == set(REGIONS.values())
    topo = {"type": "Topology", "objects": {"regions": {"type": "GeometryCollection", "geometries": geometries}}, "arcs": arcs}
    OUT.write_text(json.dumps(topo, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(OUT.name, OUT.stat().st_size, "bytes,", len(geometries), "regions,", len(arcs), "arcs")


if __name__ == "__main__":
    main(sys.argv[1])
