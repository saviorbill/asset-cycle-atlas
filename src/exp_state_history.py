# -*- coding: utf-8 -*-
"""诊断：状态自适应权重的"历史库"到底有多深（2026-12-06）
回答三个问题：
1. 每个指标列在各市场状态下的 IC 可用样本数（最近时点）
2. 若把全 A 情绪类因子（成交额/市值）用 pre2016 数据拼到 2005，样本增加多少
3. 状态权重"回退等权"历史上发生的频率（分年份）
只读诊断，不改任何线上文件。
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, CACHE_DIR, APP_DATA  # noqa: E402

STATES = ["上涨", "下跌", "震荡", "高波动"]


def main():
    m16 = pd.read_parquet(os.path.join(CACHE_DIR, "market_daily.parquet"),
                          columns=["date", "total_mv", "amount"])
    m05 = pd.read_parquet(os.path.join(CACHE_DIR, "market_daily_pre2016.parquet"),
                          columns=["date", "total_mv", "amount"])
    mall = pd.concat([m05, m16]).drop_duplicates("date").sort_values("date")
    mall["date"] = pd.to_datetime(mall["date"])
    wd = pd.Series(1, index=mall["date"]).resample("W-FRI").last().index
    wd = wd[wd >= "2005-01-01"]

    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    s = px["沪深300"].replace(0, np.nan).resample("W-FRI").last().reindex(wd).ffill()
    ret = s.pct_change()

    def to_w(x):
        x = x.copy()
        x.index = pd.to_datetime(x.index)
        return x[~x.index.duplicated()].sort_index() \
            .reindex(x.index.union(wd)).ffill().reindex(wd)

    # 因子列：价格类（2005 起）+ 全A换手（拼接 2005 起）+ 两融（2016 起，代表现状新因子）
    mw_all = to_w(mall.set_index("date")["amount"] / mall.set_index("date")["total_mv"])
    mg = pd.read_csv(os.path.join(CACHE_DIR, "margin_full.csv"), parse_dates=["trade_date"])
    rzye = to_w(mg.groupby("trade_date")["rzye"].sum())
    cols = {
        "mom13（价格类）": s / s.shift(13) - 1,
        "dd156（价格类）": s / s.rolling(156).max() - 1,
        "mkt_amount_chg 拼接2005": to_w(mall.set_index("date")["amount"]
                                        / mall.set_index("date")["total_mv"]).pipe(lambda x: x / x.shift(4) - 1),
        "两融余额（2016 起）": rzye,
    }
    zcols = {k: (v.rolling(156, min_periods=52).rank(pct=True) - 0.5) * 2 for k, v in cols.items()}

    # 状态（与线上一致）
    r13 = s / s.shift(13) - 1
    vol = ret.rolling(13).std() * np.sqrt(52)
    volp = vol.rolling(156, min_periods=52).rank(pct=True)
    state = pd.Series("震荡", index=wd)
    state[volp > 0.8] = "高波动"
    state[(volp <= 0.8) & (r13 > 0.03)] = "上涨"
    state[(volp <= 0.8) & (r13 < -0.03)] = "下跌"

    print("状态总周数（2005-2026）：", {k: int((state == k).sum()) for k in STATES})
    s16 = state[state.index >= "2016-01-01"]
    print("状态总周数（2016 起）  ：", {k: int((s16 == k).sum()) for k in STATES})

    fwd = s.shift(-13) / s - 1
    print("\n=== 各列 × 各状态 IC 可用样本数（全历史 2005 起 vs 仅 2016 起）===")
    for name, z in zcols.items():
        line = "%-26s" % name
        for st in STATES:
            m = state == st
            n_all = pd.concat([z[m], fwd[m]], axis=1).dropna().shape[0]
            m16_ = m & (state.index >= "2016-01-01")
            n16 = pd.concat([z[m16_], fwd[m16_]], axis=1).dropna().shape[0]
            line += "  %s %d/%d" % (st, n_all, n16)
        print(line + "   （全历史/仅2016起）")

    # 回退率模拟：每个重估点，样本<30 的列占比
    print("\n=== 状态权重回退率（每 4 周重估点，样本<30 视为该列回退）===")
    ks = list(range(156, len(wd), 4))
    for name, z in zcols.items():
        fb, tot = {}, {}
        for k in ks:
            st = state.iloc[k]
            m = (state.iloc[:k] == st)
            n = pd.concat([z.iloc[:k][m], fwd.iloc[:k][m]], axis=1).dropna().shape[0]
            y = wd[k].year
            tot[y] = tot.get(y, 0) + 1
            if n < 30:
                fb[y] = fb.get(y, 0) + 1
        years = sorted(tot)
        line = "%-26s" % name
        for y in years:
            if y in (2008, 2012, 2016, 2019, 2022, 2026):
                line += "  %d:%d%%" % (y, round(fb.get(y, 0) / tot[y] * 100))
        print(line)


if __name__ == "__main__":
    main()
