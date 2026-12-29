#!/usr/bin/env python3
"""
Build lightweight Japan archipelago snow-belt vector cartography (data/japan-map.json).
Simplifies prefecture outer rings from dataofjapan/land GeoJSON using Ramer-Douglas-Peucker
so the entire map dataset stays under ~65 KB with zero external runtime dependencies.
"""

from __future__ import annotations

import json
import math
import pathlib
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT_PATH = ROOT / "data" / "japan-map.json"
GEOJSON_URL = "https://raw.githubusercontent.com/dataofjapan/land/master/japan.geojson"


def ring_area(ring: list[list[float]]) -> float:
    if len(ring) < 3:
        return 0.0
    s = 0.0
    for i in range(len(ring)):
        x1, y1 = ring[i][0], ring[i][1]
        x2, y2 = ring[(i + 1) % len(ring)][0], ring[(i + 1) % len(ring)][1]
        s += x1 * y2 - x2 * y1
    return abs(s) * 0.5


def point_line_dist(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx = x2 - x1
    dy = y2 - y1
    if dx == 0 and dy == 0:
        return math.hypot(px - x1, py - y1)
    t = ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    proj_x = x1 + t * dx
    proj_y = y1 + t * dy
    return math.hypot(px - proj_x, py - proj_y)


def rdp(points: list[tuple[float, float]], eps: float) -> list[tuple[float, float]]:
    if len(points) <= 2:
        return points
    x1, y1 = points[0]
    x2, y2 = points[-1]
    max_d = -1.0
    idx = 0
    for i in range(1, len(points) - 1):
        d = point_line_dist(points[i][0], points[i][1], x1, y1, x2, y2)
        if d > max_d:
            max_d = d
            idx = i
    if max_d > eps:
        left = rdp(points[: idx + 1], eps)
        right = rdp(points[idx:], eps)
        return left[:-1] + right
    return [points[0], points[-1]]


def simplify_ring(ring: list[list[float]], eps: float) -> list[list[float]]:
    pts = [(float(p[0]), float(p[1])) for p in ring]
    if pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) < 4:
        return []
    # Split closed ring at farthest pair so RDP handles closure cleanly
    p0 = pts[0]
    far_i = max(range(1, len(pts)), key=lambda i: (pts[i][0] - p0[0]) ** 2 + (pts[i][1] - p0[1]) ** 2)
    half1 = rdp(pts[: far_i + 1], eps)
    half2 = rdp(pts[far_i:] + [p0], eps)
    merged = half1[:-1] + half2
    rounded = [[round(x, 3), round(y, 3)] for x, y in merged]
    if len(rounded) < 4:
        return []
    return rounded


def in_main_archipelago(ring: list[list[float]]) -> bool:
    avg_lng = sum(p[0] for p in ring) / len(ring)
    avg_lat = sum(p[1] for p in ring) / len(ring)
    return 129.0 <= avg_lng <= 146.2 and 30.8 <= avg_lat <= 45.8


def main() -> None:
    req = urllib.request.Request(GEOJSON_URL, headers={"User-Agent": "YukiguniAtlasBot/1.0"})
    raw = urllib.request.urlopen(req, timeout=25).read()
    gj = json.loads(raw.decode("utf-8"))

    # Collect outer rings; keep smaller eps only if total stays compact
    features_out = []
    for eps in (0.028, 0.036, 0.044):
        features_out = []
        for feat in gj.get("features", []):
            props = feat.get("properties", {})
            pref_ja = props.get("nam_ja") or props.get("name") or ""
            geom = feat.get("geometry", {})
            gtype = geom.get("type")
            coords = geom.get("coordinates", [])
            polys_raw = [coords] if gtype == "Polygon" else coords if gtype == "MultiPolygon" else []
            rings = []
            for poly in polys_raw:
                if not poly:
                    continue
                outer = poly[0]
                if not in_main_archipelago(outer):
                    continue
                if ring_area(outer) < 0.008:
                    continue
                simp = simplify_ring(outer, eps)
                if simp:
                    rings.append(simp)
            if rings:
                features_out.append({"p": pref_ja, "r": rings})

        corridors = [
            {
                "id": "kansai",
                "index": "壱",
                "no": "第一廊",
                "title": "古都淡雪",
                "subtitle": "京都北郊・湖西",
                "rail_label": "JR湖西線・北陸本線・叡山電鉄",
                "bbox": [135.15, 34.80, 136.55, 35.78],
                "railway_lines": [
                    [[135.758, 34.985], [135.862, 35.012], [135.925, 35.145], [136.020, 35.340], [136.058, 35.462], [136.035, 35.480], [136.125, 35.535], [136.198, 35.524]],
                    [[135.758, 34.985], [135.718, 35.035], [135.635, 35.125], [135.475, 35.165], [135.539, 35.338]],
                    [[135.772, 35.030], [135.796, 35.044], [135.822, 35.085], [135.836, 35.120]],
                ],
            },
            {
                "id": "shinetsu",
                "index": "弐",
                "no": "第二廊",
                "title": "穿隧越後・信州",
                "subtitle": "新潟・長野",
                "rail_label": "上越新幹線・北陸新幹線・飯山線・大糸線",
                "bbox": [137.50, 35.98, 139.20, 37.42],
                "railway_lines": [
                    [[138.635, 36.342], [138.587, 36.359], [138.285, 36.445], [138.188, 36.643], [138.317, 36.695], [138.388, 36.891], [138.611, 37.127], [138.755, 37.048], [138.809, 36.936]],
                    [[137.969, 36.239], [137.908, 36.340], [137.848, 36.502]],
                    [[138.188, 36.643], [138.075, 36.492], [137.969, 36.239]],
                ],
            },
            {
                "id": "hokuriku",
                "index": "参",
                "no": "第三廊",
                "title": "北陸雪吊・合掌",
                "subtitle": "金沢・富山・飛騨",
                "rail_label": "北陸新幹線・氷見線・高山線・世界遺産バス",
                "bbox": [136.32, 35.98, 137.90, 37.06],
                "railway_lines": [
                    [[136.650, 36.564], [136.663, 36.559], [136.815, 36.635], [137.018, 36.742], [137.042, 36.816]],
                    [[137.018, 36.742], [136.996, 36.568], [136.936, 36.426], [136.905, 36.256]],
                    [[137.255, 36.142], [137.187, 36.237], [137.382, 36.228], [137.536, 36.220], [137.575, 36.287]],
                ],
            },
            {
                "id": "tohoku",
                "index": "四",
                "no": "第四廊",
                "title": "奥羽渓流・秘湯鉄道",
                "subtitle": "会津・山形・岩手・秋田・青森",
                "rail_label": "只見線・秋田新幹線・津軽鉄道・JR五能線",
                "bbox": [139.42, 37.00, 141.68, 41.30],
                "railway_lines": [
                    [[139.895, 37.304], [139.928, 37.498], [140.095, 37.652], [140.328, 37.915], [140.364, 38.248], [140.436, 38.149]],
                    [[141.132, 39.388], [141.008, 39.423], [141.136, 39.702], [140.793, 39.805], [140.561, 39.600]],
                    [[140.561, 39.600], [140.492, 40.015], [140.453, 40.914], [140.735, 40.828], [140.976, 40.579]],
                    [[140.062, 40.758], [140.215, 40.785], [140.453, 40.914]],
                ],
            },
            {
                "id": "hokkaido",
                "index": "伍",
                "no": "第五廊",
                "title": "蝦夷粉雪・流氷海",
                "subtitle": "道央・道東",
                "rail_label": "函館本線・千歳線・釧網本線",
                "bbox": [140.55, 42.38, 145.05, 44.45],
                "railway_lines": [
                    [[141.406, 42.770], [141.651, 42.823], [141.318, 43.054], [141.161, 43.141], [141.005, 43.197]],
                    [[141.318, 43.054], [141.160, 42.969]],
                    [[141.318, 43.054], [141.885, 43.310], [142.362, 43.762], [142.548, 43.671]],
                    [[144.364, 43.635], [144.462, 43.768], [144.353, 43.958], [144.274, 44.020]],
                ],
            },
        ]

        # Sea of Japan heavy-snow spine corridors (soft ink/ice shading)
        snow_belt_polygons = [
            [
                [135.22, 35.15], [135.55, 35.62], [136.15, 35.85], [136.55, 36.68],
                [137.05, 36.90], [137.65, 36.75], [138.25, 37.18], [139.05, 37.65],
                [139.32, 37.10], [138.75, 36.65], [137.85, 36.12], [137.05, 36.05],
                [136.35, 35.58], [135.72, 35.28], [135.22, 35.15],
            ],
            [
                [139.35, 37.18], [139.85, 37.95], [140.02, 39.25], [140.05, 40.92],
                [140.82, 41.05], [141.15, 40.42], [140.95, 39.42], [140.55, 38.22],
                [140.15, 37.18], [139.35, 37.18],
            ],
            [
                [140.72, 42.68], [141.08, 43.38], [141.95, 44.25], [143.12, 44.32],
                [144.65, 44.08], [144.52, 43.52], [142.85, 43.35], [141.92, 42.75],
                [140.72, 42.68],
            ],
        ]

        payload = {
            "all_bbox": [134.80, 34.50, 145.40, 45.60],
            "corridors": corridors,
            "snow_belt_polygons": snow_belt_polygons,
            "prefectures": features_out,
        }
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        if len(encoded.encode("utf-8")) < 64000 or eps >= 0.044:
            OUT_PATH.write_text(encoded + "\n", encoding="utf-8")
            print(
                f"[japan-map] eps={eps} prefs={len(features_out)} "
                f"bytes={len(encoded.encode('utf-8'))} -> {OUT_PATH}"
            )
            break


if __name__ == "__main__":
    main()
