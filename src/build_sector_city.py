# -*- coding: utf-8 -*-
"""A 股板块 3D 城市数据构建 → web/sectors_city.js

数据源：Tushare 申万一级行业（SW2021，31 个）日线 sw_daily（含收盘、成交额、总市值、PE/PB），
缓存于 应用数据/cache/sw_l1_daily.parquet（增量更新，接口失败时沿用缓存）。
指标：
  wk       本周涨跌幅（最近周五收盘 vs 前一周五收盘）
  rps52    52 周相对强度（近 52 周收益在 31 个行业中的百分位 0~100）
  pct52    近 52 周自身价格分位（0~100）
  mv_share 行业总市值占比（%）
  score    多因子综合评分（读自 recommendations.js，若有）
"""
import json
import os
import sys
import time

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import APP_DATA  # noqa: E402

OUT = os.path.join(ROOT, "web", "sectors_city.js")
CACHE = os.path.join(APP_DATA, "cache", "sw_l1_daily.parquet")
CLS_CACHE = os.path.join(APP_DATA, "cache", "sw_l1_classify.csv")


def load_js(name):
    fp = os.path.join(ROOT, "web", name)
    if not os.path.exists(fp):
        return {}
    import re
    m = re.search(r"window\.WAW\.\w+=(\{.*\});", open(fp, encoding="utf-8").read(), re.S)
    return json.loads(m.group(1)) if m else {}


def update_data():
    import update_tushare as ut
    pro = ut.get_pro()
    if os.path.exists(CLS_CACHE):
        cls = pd.read_csv(CLS_CACHE)
    else:
        cls = ut.call(pro, "index_classify", level="L1", src="SW2021")
        cls.to_csv(CLS_CACHE, index=False)
    old = pd.read_parquet(CACHE) if os.path.exists(CACHE) else pd.DataFrame()
    last_d = str(old["trade_date"].max()) if len(old) else "20200101"
    start_d = (pd.Timestamp(last_d) - pd.Timedelta(days=10)).strftime("%Y%m%d")
    end_d = pd.Timestamp.now().strftime("%Y%m%d")
    frames = []
    for code in cls["index_code"]:
        d = ut.call(pro, "sw_daily", ts_code=code, start_date=start_d, end_date=end_d)
        if d is not None and len(d):
            frames.append(d)
        time.sleep(0.08)
    if frames:
        inc = pd.concat(frames, ignore_index=True)
        out = pd.concat([old, inc], ignore_index=True).drop_duplicates(["ts_code", "trade_date"], keep="last")
        out.to_parquet(CACHE, index=False)
        print("申万一级行业更新 %d 行 → 最新 %s" % (len(inc), out["trade_date"].max()))
    return cls, pd.read_parquet(CACHE)


def main():
    try:
        cls, df = update_data()
    except Exception as e:  # noqa: BLE001
        print("[warn] 行业行情更新失败，沿用缓存：%s" % str(e)[:80])
        cls = pd.read_csv(CLS_CACHE)
        df = pd.read_parquet(CACHE)

    rec = {x["name"]: x.get("score") for x in load_js("recommendations.js").get("sectors", [])}
    name_map = dict(zip(cls["index_code"], cls["industry_name"]))
    df["dt"] = pd.to_datetime(df["trade_date"].astype(str))
    df = df.sort_values(["ts_code", "dt"])

    rows = []
    for code, g in df.groupby("ts_code"):
        g = g.drop_duplicates("dt").sort_values("dt")
        w = g.set_index("dt")["close"].resample("W-FRI").last().dropna()
        if len(w) < 60:
            continue
        r_wk = w.pct_change().iloc[-52:]
        wk = float(r_wk.iloc[-1]) * 100
        r52 = float(w.iloc[-1] / w.iloc[-53] - 1) * 100
        px52 = g["close"].iloc[-260:]
        pct52 = float((px52 <= px52.iloc[-1]).mean() * 100)
        last = g.iloc[-1]
        nm = name_map.get(code, str(last.get("name", code)))
        rows.append(dict(
            code=code, name=nm, wk=round(wk, 2), r52=round(r52, 1), pct52=round(pct52, 1),
            mv=float(last.get("total_mv") or last.get("float_mv") or 0),
            amount=float(last.get("amount") or 0),
            pe=round(float(last["pe"]), 1) if pd.notna(last.get("pe")) else None,
            pb=round(float(last["pb"]), 2) if pd.notna(last.get("pb")) else None,
            score=rec.get(nm),
            asof=str(g["dt"].iloc[-1].date()),
        ))

    r52s = pd.Series([r["r52"] for r in rows])
    rps = r52s.rank(pct=True) * 100
    tot_mv = sum(r["mv"] for r in rows) or 1.0
    for i, r in enumerate(rows):
        r["rps52"] = round(float(rps.iloc[i]), 1)
        r["mv_share"] = round(r["mv"] / tot_mv * 100, 2)
        del r["mv"]

    # 固定网格位置：按行业代码排序，6 列错列布局，保证每周楼栋位置稳定
    rows.sort(key=lambda x: x["code"])
    for i, r in enumerate(rows):
        gx, gz = i % 6, i // 6
        r["gx"] = gx + (0.5 if gz % 2 else 0.0)
        r["gz"] = gz

    asof = max(r["asof"] for r in rows)
    payload = dict(asof=asof, count=len(rows), sectors=rows)
    js = "window.WAW = window.WAW || {};\nwindow.WAW.sectors_city=%s;\n" % json.dumps(
        payload, ensure_ascii=False, separators=(",", ":"))
    open(OUT, "w", encoding="utf-8").write(js)
    print("板块 3D 城市数据 → %s（%d 个行业，截至 %s）" % (OUT, len(rows), asof))
    top = sorted(rows, key=lambda x: -x["wk"])[:3]
    bot = sorted(rows, key=lambda x: x["wk"])[:3]
    print("  本周领涨:", [(r["name"], r["wk"]) for r in top], "｜ 领跌:", [(r["name"], r["wk"]) for r in bot])


if __name__ == "__main__":
    main()
