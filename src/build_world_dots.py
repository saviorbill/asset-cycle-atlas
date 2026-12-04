# -*- coding: utf-8 -*-
"""把世界地图栅格化成点阵 → web/world-dots.json

只输出陆地格点（整数网格索引），前端用极小的圆点绘制，
形成参考图那种「技术感点阵世界地图」。
"""
import json
import os

import numpy as np
from matplotlib.path import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "web", "world.json")
OUT = os.path.join(ROOT, "web", "world-dots.json")

STEP = 1.6            # 经纬步长（度）
LON0, LON1 = -180, 180
LAT0, LAT1 = -58, 80


HOT_COUNTRIES = {"United States", "China", "Japan", "Korea",
                 "India", "Germany", "France", "United Kingdom",
                 "Canada", "Brazil", "Australia", "Singapore"}


def polygons_of(geo, only=None):
    """返回外环列表（每个环 = [[lon,lat], ...]）。"""
    out = []
    for f in geo["features"]:
        name = (f.get("properties") or {}).get("name")
        if only is not None and name not in only:
            continue
        g = f.get("geometry") or {}
        type_ = g.get("type")
        rings = []
        if type_ == "Polygon":
            rings = g["coordinates"][:1]
        elif type_ == "MultiPolygon":
            rings = [poly[0] for poly in g["coordinates"] if poly]
        for ring in rings:
            try:
                arr = np.asarray(ring, dtype=float)
            except Exception:
                continue
            if arr.ndim != 2 or arr.shape[1] != 2 or len(arr) < 4:
                continue
            # 法国只取本土，避免法属圭亚那等海外领地被点亮
            if name == "France" and (arr[:, 0].min() < -20 or arr[:, 1].min() < 35):
                continue
            out.append(ring)
    return out


def main():
    geo = json.load(open(SRC, encoding="utf-8"))
    polys = polygons_of(geo)
    hot_polys = polygons_of(geo, only=HOT_COUNTRIES)
    print("多边形 %d 个（有数据国家 %d 个）" % (len(polys), len(hot_polys)))

    lons = np.arange(LON0, LON1, STEP)
    lats = np.arange(LAT0, LAT1, STEP)
    xx, yy = np.meshgrid(lons, lats)
    pts = np.column_stack([xx.ravel(), yy.ravel()])

    mask = np.zeros(len(pts), dtype=bool)
    hot_mask = np.zeros(len(pts), dtype=bool)
    for ring in hot_polys:
        try:
            arr = np.asarray(ring, dtype=float)
        except Exception:
            continue
        if arr.ndim != 2 or arr.shape[1] != 2 or len(arr) < 4:
            continue
        lo, hi = arr.min(axis=0), arr.max(axis=0)
        cand = ((pts[:, 0] >= lo[0]) & (pts[:, 0] <= hi[0]) &
                (pts[:, 1] >= lo[1]) & (pts[:, 1] <= hi[1]))
        if not cand.any():
            continue
        try:
            inside = Path(arr).contains_points(pts[cand], radius=0.0)
        except Exception:
            continue
        hot_mask[np.where(cand)[0][inside]] = True
    for ring in polys:
        try:
            arr = np.asarray(ring, dtype=float)
        except Exception:
            continue
        if arr.ndim != 2 or arr.shape[1] != 2 or len(arr) < 4:
            continue
        lo, hi = arr.min(axis=0), arr.max(axis=0)
        cand = ((pts[:, 0] >= lo[0]) & (pts[:, 0] <= hi[0]) &
                (pts[:, 1] >= lo[1]) & (pts[:, 1] <= hi[1]))
        if not cand.any():
            continue
        try:
            inside = Path(arr).contains_points(pts[cand], radius=0.0)
        except Exception:
            continue
        idx = np.where(cand)[0][inside]
        mask[idx] = True

    cols, rows = len(lons), len(lats)
    keep = np.where(mask)[0]
    dots = []
    for k in keep:
        i, j = int(k % cols), int(k // cols)
        dots.append([i, j, 1 if hot_mask[k] else 0])

    payload = dict(step=STEP, lon0=LON0, lat0=LAT0, cols=cols, rows=rows, dots=dots)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(payload, f, separators=(",", ":"))
    hot_n = sum(d[2] for d in dots)
    print("落盘 %d 个陆地点（重点 %d 个）→ %s（%.0f KB）" %
          (len(dots), hot_n, OUT, os.path.getsize(OUT) / 1024))


if __name__ == "__main__":
    main()
