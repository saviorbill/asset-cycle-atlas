# -*- coding: utf-8 -*-
"""资产相关性矩阵（首页世界地图热力图）→ web/corr.js

- 资产池：世界地图 12 个可映射股指 + 黄金/白银/原油/比特币 = 16 资产
  （台湾加权、新加坡 STI 本地无数据源，跳过——热力图注脚说明）
- 口径：各资产周收益（W-FRI），按日历年分组，两两 pairwise-complete 皮尔逊相关；
  该年有效周数 < 30 的对记 null
- 输出：assets / years / mat{年: 16×16} / pairs（4 个关键配对逐年相关性，趋势图用）
已注册 run.py（build_home 之后）。
"""
import glob
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, DATA_DIR, APP_DATA  # noqa: E402

OUT = os.path.join(ROOT, "web", "corr.js")

IDX = {  # 名称: (来源, 代码/列)
    "沪深300": ("cn", "沪深300"),
    "恒生指数": ("gl", "HSI"), "日经225": ("gl", "N225"), "韩国综合": ("gl", "KS11"),
    "印度SENSEX": ("gl", "SENSEX"), "德国DAX": ("gl", "GDAXI"), "法国CAC40": ("gl", "FCHI"),
    "英国富时100": ("gl", "FTSE"), "加拿大TSX": ("gl", "SPTSX"),
    "巴西IBOV": ("gl", "IBOVESPA"), "澳洲ASX200": ("gl", "AS51"), "标普500": ("gl", "SPX"),
    "黄金": ("gold", None), "白银": ("silver", None), "布伦特原油": ("brent", None), "比特币": ("btc", None),
}
PAIRS = [("黄金", "白银"), ("黄金", "标普500"), ("沪深300", "标普500"), ("布伦特原油", "黄金")]
YEAR0 = 2009   # 海外指数本地数据 2009-03 起（tushare 历史深度限制）


def main():
    frames = []
    px_cn = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    for name, (src, code) in IDX.items():
        try:
            if src == "cn":
                s = px_cn[code].replace(0, np.nan)
            elif src == "gl":
                fs = sorted(glob.glob(os.path.join(DATA_DIR, "ml_data", "index_global", "*.parquet")))
                d = pd.concat(pd.read_parquet(f, columns=["ts_code", "trade_date", "close"]) for f in fs)
                d = d[d.ts_code == code]
                d["trade_date"] = pd.to_datetime(d["trade_date"].astype(str))
                s = d.drop_duplicates("trade_date").set_index("trade_date")["close"]
            elif src == "gold":
                s = pd.read_csv(os.path.join(APP_DATA, "gold_brent.csv"), parse_dates=["date"]).set_index("date")["gold"]
            elif src == "silver":
                s = pd.read_csv(os.path.join(APP_DATA, "silver_daily.csv"), parse_dates=["date"]).set_index("date")["close"]
            elif src == "brent":
                s = pd.read_csv(os.path.join(APP_DATA, "gold_brent.csv"), parse_dates=["date"]).set_index("date")["brent"]
            else:
                s = pd.read_csv(os.path.join(APP_DATA, "btc_daily.csv"), parse_dates=["date"]).set_index("date")["close"]
            s = pd.to_numeric(s, errors="coerce").dropna()
            if len(s) < 300:
                print("[warn] %s 数据不足 %d 行，跳过" % (name, len(s)))
                continue
            w = s.resample("W-FRI").last()
            frames.append(np.log(w).diff().rename(name))
        except Exception as e:  # noqa: BLE001
            print("[warn] %s 构建失败：%s" % (name, str(e)[:60]))
    ret = pd.concat(frames, axis=1)
    # 板块聚类排序：发达股指 → 新兴股指 → 商品 → 加密（让矩阵块结构可读，顶级机构制图惯例）
    ORDER = ["标普500", "德国DAX", "法国CAC40", "英国富时100", "加拿大TSX",
             "日经225", "澳洲ASX200", "韩国综合", "印度SENSEX", "恒生指数", "沪深300",
             "巴西IBOV",
             "黄金", "白银", "布伦特原油", "比特币"]
    assets = [a for a in ORDER if a in ret.columns] + [c for c in ret.columns if c not in ORDER]
    ret = ret[assets]
    years = list(range(YEAR0, int(ret.index[-1].year) + 1))
    mat, pairs_out = {}, []
    for y in years:
        sub = ret[ret.index.year == y]
        if len(sub) < 30:
            continue
        c = sub.corr(min_periods=30)
        mat[str(y)] = [[None if pd.isna(v) else round(float(v), 2) for v in row] for row in c.values]
    for a, b in PAIRS:
        if a in ret.columns and b in ret.columns:
            pairs_out.append(dict(label="%s × %s" % (a, b),
                                  vals={y: (None if str(y) not in mat else
                                            (mat[str(y)][assets.index(a)][assets.index(b)])) for y in years}))
    # 近十年窗口矩阵（约 520 周，单一全期相关）
    tail = ret.dropna(how="all").iloc[-520:]
    c10 = tail.corr(min_periods=200)
    mat10 = [[None if pd.isna(v) else round(float(v), 2) for v in row] for row in c10.values]
    out = dict(assets=assets, years=[y for y in years if str(y) in mat], mat=mat, mat10=mat10, pairs=pairs_out,
               note="世界地图资产池（台湾加权/新加坡无本地数据源，未纳入）；周收益对数差分，日历年分组，"
                    "pairwise-complete 皮尔逊相关，年有效周数<30 记空。比特币 2017 年起有数据。")
    js = "window.WAW = window.WAW || {};\nwindow.WAW.corr=%s;" % json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    open(OUT, "w", encoding="utf-8").write(js)
    print("相关性矩阵 → %s（%d 资产 × %d 年，%.0f KB）" % (OUT, len(assets), len(mat), len(js) / 1024))


if __name__ == "__main__":
    main()
