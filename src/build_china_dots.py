# -*- coding: utf-8 -*-
"""把中国省界 GeoJSON 栅格化成「爆炸拼图」点阵 → web/china-dots.json

- Albers 等积圆锥投影（105°E / 25°N / 47°N）
- 各省按质心相对全国中心向外平移（dist * 0.13 + 1.1 单位），省份间留出白色缝隙，呈拼图拆解效果
- dots: [col, row, border]，border=1 为靠近本省边界的点
- outlines: 拆解后各省外环折线（前端画细线强化拼图片感）
- prov_offsets: 各省平移量，前端锚定行业建筑时叠加同一偏移，保证建筑仍落在对应省份上
"""
import json
import math
import os
import urllib.request

import numpy as np
from matplotlib.path import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_DATA = "/Users/kunrongcai/Desktop/资产数据/A股数据/应用数据"
SRC = os.path.join(APP_DATA, "china_provinces.json")
OUT = os.path.join(ROOT, "web", "china-dots.json")
GEO_URL = "https://geo.datav.aliyun.com/areas_v3/bound/100000_full.json"

STEP = 0.42
LON0, LAT1, LAT2 = 105.0, 25.0, 47.0
N = 0.5 * (math.sin(math.radians(LAT1)) + math.sin(math.radians(LAT2)))
C = math.cos(math.radians(LAT1)) ** 2 + 2 * N * math.sin(math.radians(LAT1))
RHO0 = math.sqrt(C) / N
CENTER = (103.2, 35.2)


def project(lon, lat):
    lam = np.radians(np.asarray(lon, dtype=float) - LON0)
    phi = np.radians(np.asarray(lat, dtype=float))
    rho = np.sqrt(np.maximum(0.0, C - 2 * N * np.sin(phi))) / N
    x = rho * np.sin(N * lam) * 57.29578
    y = (RHO0 - rho * np.cos(N * lam)) * 57.29578
    return np.column_stack([x.ravel(), y.ravel()])


def main():
    if not os.path.exists(SRC):
        req = urllib.request.Request(GEO_URL, headers={"User-Agent": "Mozilla/5.0"})
        open(SRC, "wb").write(urllib.request.urlopen(req, timeout=20).read())
    geo = json.load(open(SRC, encoding="utf-8"))
    c_xy = project([CENTER[0]], [CENTER[1]])[0]

    provinces, jd_segs = [], []
    for f in geo["features"]:
        pr = f.get("properties") or {}
        adcode = str(pr.get("adcode", ""))
        name = pr.get("name") or ""
        g = f.get("geometry") or {}
        polys = [g["coordinates"]] if g.get("type") == "Polygon" else (g.get("coordinates") or [])
        rings = []
        for poly in polys:
            if not poly or not poly[0]:
                continue
            ring = np.asarray(poly[0], dtype=float)
            if ring.ndim == 2 and len(ring) >= 4:
                rings.append(ring)
        if adcode == "100000_JD":
            for ring in rings:
                pts = project(ring[:, 0], ring[:, 1])
                for k in range(len(pts) - 1):
                    if np.linalg.norm(pts[k + 1] - pts[k]) > 0.15:
                        jd_segs.append([[round(float(pts[k][0]), 2), round(float(pts[k][1]), 2)],
                                        [round(float(pts[k + 1][0]), 2), round(float(pts[k + 1][1]), 2)]])
            continue
        if not rings:
            continue
        main_ring = max(rings, key=len)
        proj_main = project(main_ring[:, 0], main_ring[:, 1])
        centroid = proj_main[:-1].mean(axis=0)
        v = centroid - c_xy
        dist = float(np.linalg.norm(v))
        push = np.zeros(2)
        proj_rings = [project(r[:, 0], r[:, 1]) + push for r in rings if len(r) >= 4]
        provinces.append(dict(name=name, rings=proj_rings, offset=push,
                              outline=proj_rings[0], proj_main=proj_main))

    all_xy = np.vstack([xy for p in provinces for xy in p["rings"]])
    xmin, ymin = np.floor(all_xy.min(axis=0) / STEP) * STEP - STEP * 2
    xmax, ymax = np.ceil(all_xy.max(axis=0) / STEP) * STEP + STEP * 2
    lons = np.arange(xmin, xmax + 1e-6, STEP)
    lats = np.arange(ymin, ymax + 1e-6, STEP)
    xx, yy = np.meshgrid(lons, lats)
    pts = np.column_stack([xx.ravel(), yy.ravel()])
    cols, rows = len(lons), len(lats)

    mask = np.zeros(len(pts), dtype=bool)
    border_mask = np.zeros(len(pts), dtype=bool)
    dist_b = np.full(len(pts), 99.0)
    rad2 = (STEP * 0.95) ** 2
    outlines, prov_centers = [], []
    for p in provinces:
        for rxy in p["rings"]:
            if (rxy[:, 0].max() - rxy[:, 0].min()) < 0.8 and (rxy[:, 1].max() - rxy[:, 1].min()) < 0.8:
                continue
            lo, hi = rxy.min(axis=0) - STEP, rxy.max(axis=0) + STEP
            cand = ((pts[:, 0] >= lo[0]) & (pts[:, 0] <= hi[0]) &
                    (pts[:, 1] >= lo[1]) & (pts[:, 1] <= hi[1]))
            if not cand.any():
                continue
            idx = np.where(cand)[0]
            try:
                inside = Path(rxy).contains_points(pts[idx], radius=0.0)
            except Exception:
                continue
            in_idx = idx[inside]
            mask[in_idx] = True
            for b in rxy[::2]:
                d2 = (pts[in_idx, 0] - b[0]) ** 2 + (pts[in_idx, 1] - b[1]) ** 2
                near = d2 <= rad2
                border_mask[in_idx[near]] = True
                dist_b[in_idx] = np.minimum(dist_b[in_idx], np.sqrt(d2))
        # 省份标注：取主多边形内部离边界最远的格点（保证落在省域内）
        pm = p["proj_main"]
        cand_m = np.where(mask)[0]
        if len(cand_m):
            in_pm = cand_m[Path(pm).contains_points(pts[cand_m], radius=0.0)]
            if len(in_pm):
                best = in_pm[np.argmax(dist_b[in_pm])]
                prov_centers.append([round(float(pts[best][0]), 2), round(float(pts[best][1]), 2), p["name"]])
        ol = p["outline"]
        dec = ol[::3]
        if len(dec) >= 2:
            outlines.append([[round(float(x), 2), round(float(y), 2)] for x, y in dec])

    # 地势高度 0~3：省界为 0，腹地叠加平滑起伏场形成自然高低差
    wave = 0.5 + 0.5 * np.sin(pts[:, 0] * 0.21 + pts[:, 1] * 0.16) * np.cos(pts[:, 1] * 0.24 - 0.6)
    inland = np.clip((dist_b - 0.5) / 2.0, 0.0, 1.0)
    elev = np.where(border_mask, 0, np.clip(np.round(0.6 + inland * 1.3 + wave * 1.1), 1, 3)).astype(int)

    keep = np.where(mask)[0]
    dots = [[int(k % cols), int(k // cols), int(elev[k])] for k in keep]
    payload = dict(
        step=STEP, x0=round(float(xmin), 3), y0=round(float(ymin), 3),
        cols=cols, rows=rows, dots=dots, jd=jd_segs, outlines=outlines,
        prov_centers=prov_centers,
        prov_offsets={p["name"]: [0, 0] for p in provinces},
        proj="albers:105/25/47",
    )
    js = json.dumps(payload, separators=(",", ":"))
    open(OUT, "w", encoding="utf-8").write(js)
    print("拼图点阵：%d 格点（省界 %d）· %d 省 · 轮廓 %d 条 → %s（%.0f KB）" % (
        len(dots), sum(d[2] for d in dots), len(provinces), len(outlines), OUT, len(js) / 1024))


if __name__ == "__main__":
    main()
