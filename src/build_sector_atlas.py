# -*- coding: utf-8 -*-
"""重点产业拆解图（微浮雕点阵爆炸模块）数据生成 → web/sector-atlas.js

复用首页中国产业地图的点阵美学：白底、elev 0~3 微浮雕圆点、高地微阴影、细轮廓线。
首个打样主题：汽车（车身座舱 / 动力电池 / 电驱底盘 / 智驾零部件 四大悬浮模块）。
"""
import json
import math
import os
import sys

import numpy as np
from matplotlib.path import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "web", "sector-atlas.js")


def circle_poly(cx, cy, r, n=48):
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def rounded_rect(x0, y0, x1, y1, r=1.2, n=6):
    pts = []
    for cx, cy, a0 in [(x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)]:
        for i in range(n + 1):
            a = math.radians(a0 + 90 * i / n)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def car_modules():
    """返回四个爆炸模块的多边形轮廓（x, y 单位，y 向上）。"""
    # 1. 车身与智能座舱：流线型轿跑上半车身（长车头、低风阻溜背）
    body = [
        (-33, 2.6), (-30.5, 5.0), (-22, 6.8), (-13, 7.4), (-5, 13.6), (2.5, 15.2),
        (10.5, 14.6), (19, 9.2), (27, 7.2), (31, 4.8), (30.5, 2.6), (22, 2.6),
        (21, 0.4), (16.5, 0.4), (15.5, 2.6), (-16.5, 2.6), (-17.5, 0.4), (-22, 0.4), (-23, 2.6),
    ]
    # 车窗高地（前风挡 + 天幕 + 后窗）
    cabin = [(-10.5, 7.9), (-4, 12.7), (2.8, 13.7), (9.2, 13.0), (15.8, 8.4), (5, 7.9)]
    # 2. 动力电池包：扁平长条 + 电芯分区
    battery = rounded_rect(-22, -8.2, 22, -3.2, r=1.3)
    # 3. 电驱与底盘：前后车轮 + 底盘纵梁 + 电机
    # 3. 电驱与底盘：前后车轮 + 底盘纵梁 + 电机
    wheel_l = circle_poly(-19, -16.8, 5.8)
    wheel_r = circle_poly(19, -16.8, 5.8)
    chassis = rounded_rect(-19, -18.4, 19, -14.4, r=1.0)
    motor_f = circle_poly(-9, -16.4, 2.6)
    motor_r = circle_poly(9, -16.4, 2.6)
    # 4. 智驾与核心零部件：右侧独立芯片/雷达岛
    chip = [(32, 11.5), (38, 15.5), (45, 13.5), (47, 7.5), (43, 2.5), (36, 2.5), (31, 6.5)]
    radar = circle_poly(39, 9.0, 2.5)
    return [
        dict(key="body", name="车身与智能座舱", polys=[body], hi=[cabin], anchors=[(-22, 6.0), (22, 6.0)]),
        dict(key="battery", name="动力电池系统", polys=[battery], hi=[rounded_rect(-19, -7.2, 19, -4.2, r=0.8)], anchors=[(0, -5.7)]),
        dict(key="chassis", name="电驱与底盘", polys=[chassis, wheel_l, wheel_r, motor_f, motor_r],
             hi=[circle_poly(-19, -16.8, 3.0), circle_poly(19, -16.8, 3.0)], anchors=[(-19, -16.8), (19, -16.8)]),
        dict(key="chip", name="智驾与核心零部件", polys=[chip], hi=[radar], anchors=[(39, 9.0)]),
    ]


def rasterize(modules, step=0.42):
    """把模块多边形栅格化为微浮雕点阵（border / elev 0~3 / hiShadow / outlines）。"""
    all_pts = np.array([p for m in modules for poly in m["polys"] for p in poly])
    x0, x1 = all_pts[:, 0].min() - 2, all_pts[:, 0].max() + 2
    y0, y1 = all_pts[:, 1].min() - 2, all_pts[:, 1].max() + 2
    xs = np.arange(math.floor(x0), math.ceil(x1), step)
    ys = np.arange(math.floor(y0), math.ceil(y1), step)
    gx, gy = np.meshgrid(xs, ys)
    grid = np.column_stack([gx.ravel(), gy.ravel()])

    paths = [(m["key"], [Path(np.array(p)) for p in m["polys"]]) for m in modules]
    hi_paths = [(m["key"], [Path(np.array(p)) for p in m["hi"]]) for m in modules]
    tiers = {m["key"]: [[], [], [], []] for m in modules}
    hi_shadow = {m["key"]: [] for m in modules}
    outlines = []

    for key, plist in paths:
        inside = np.zeros(len(grid), dtype=bool)
        border = np.zeros(len(grid), dtype=bool)
        for p in plist:
            inside |= p.contains_points(grid)
            border |= p.contains_points(grid, radius=-0.55)
        edge = inside & (~border)
        hi_m = np.zeros(len(grid), dtype=bool)
        for hk, hpl in hi_paths:
            if hk == key:
                for hp in hpl:
                    hi_m |= hp.contains_points(grid)
        idxs = np.flatnonzero(inside)
        for i in idxs:
            x, y = grid[i]
            if edge[i]:
                lv = 1
            elif hi_m[i]:
                lv = 3
            else:
                # 平缓的内部微地势起伏（与首页点阵一致的柔和波浪）
                w = 0.5 + 0.5 * math.sin(x * 0.32 + y * 0.21) * math.cos(y * 0.28 - 0.3)
                lv = 2 if w > 0.62 else 0
            tiers[key][lv].append([round(float(x), 2), round(float(y), 2)])
            if lv >= 2 and (i % 3 == 0):
                hi_shadow[key].append([round(float(x + 0.20), 2), round(float(y - 0.24), 2)])
        for poly in plist:
            outlines.append([[round(float(x), 2), round(float(y), 2)] for x, y in poly.vertices])

    return dict(x0=float(xs[0]), y0=float(ys[0]), step=step,
                tiers=tiers, hiShadow=hi_shadow, outlines=outlines)


def main():
    modules = car_modules()
    geo = rasterize(modules)
    js = "window.WAW = window.WAW || {};\nwindow.WAW.sector_atlas="
    payload = dict(
        modules=[{k: m[k] for k in ("key", "name", "anchors")} for m in modules],
        x0=geo["x0"], y0=geo["y0"], step=geo["step"],
        tiers=geo["tiers"], hiShadow=geo["hiShadow"], outlines=geo["outlines"],
    )
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(js + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";\n")
    total = sum(len(v) for lv in geo["tiers"].values() for v in lv)
    print("产业拆解点阵 → %s（%d 点，%.1f KB）" % (OUT, total, os.path.getsize(OUT) / 1024))


if __name__ == "__main__":
    main()
