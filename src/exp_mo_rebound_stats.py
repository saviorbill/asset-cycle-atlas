# -*- coding: utf-8 -*-
"""中证1000历史下跌与后续反弹统计：为极低位买 Call 寻找高胜率下注区间

统计口径：
  特征（t 日收盘可见）：20 日跌幅 r20、60 日跌幅 r60、距 250 日高点回撤 dd250、250 日价格分位 pct250、连跌天数
  后续表现：未来 10/20/40 日收盘收益、未来 20 日内最大涨幅 max_up20（衡量买 Call 有无获利空间）
  样本：全部交易日（重叠）与独立事件（同档触发后冷却 20 个交易日）
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV  # noqa: E402


def load_series(start="2005-01-01"):
    idx = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    s = idx["中证1000"].dropna()
    s = s[s > 0]
    df = pd.DataFrame(index=s.index)
    df["close"] = s
    df["r5"] = s / s.shift(5) - 1.0
    df["r10"] = s / s.shift(10) - 1.0
    df["r20"] = s / s.shift(20) - 1.0
    df["r60"] = s / s.shift(60) - 1.0
    df["dd250"] = s / s.rolling(250, min_periods=120).max() - 1.0
    df["pct250"] = s.rolling(250, min_periods=120).rank(pct=True)
    df["ma10"] = s.rolling(10).mean()
    df["down_streak"] = (s < s.shift(1)).astype(int).groupby((s >= s.shift(1)).cumsum()).cumsum()
    for h in (10, 20, 40):
        df[f"ret{h}"] = s.shift(-h) / s - 1.0
        df[f"max_up{h}"] = pd.concat([(s.shift(-k) / s - 1.0) for k in range(1, h + 1)], axis=1).max(axis=1)
        df[f"max_dn{h}"] = pd.concat([(s.shift(-k) / s - 1.0) for k in range(1, h + 1)], axis=1).min(axis=1)
    df = df[df.index >= pd.Timestamp(start)]
    return df.dropna(subset=["r20", "dd250", "pct250", "ret40"])


def stats_table(df, col, bins, labels, min_n=5, cooldown=20):
    work = df.copy()
    work["bucket"] = pd.cut(work[col], bins=bins, labels=labels, right=False)
    rows = []
    for b in labels:
        sub = work[work.bucket == b]
        if sub.empty:
            continue
        ev_idx = []
        last = -10_000
        pos_map = {d: i for i, d in enumerate(work.index)}
        for d in sub.index:
            i = pos_map[d]
            if i - last > cooldown:
                ev_idx.append(d)
                last = i
        ev = sub.loc[ev_idx]
        row = dict(
            区间=b, 交易日数=len(sub), 独立事件=len(ev),
            独立_20日收涨=f"{(ev.ret20 > 0).mean()*100:.0f}%",
            独立_20日内涨超5=f"{(ev.max_up20 >= 0.05).mean()*100:.0f}%",
            独立_20日内涨超8=f"{(ev.max_up20 >= 0.08).mean()*100:.0f}%",
            独立_20日收益中位=f"{ev.ret20.median()*100:+.2f}%",
            独立_20日最大涨幅均值=f"{ev.max_up20.mean()*100:.2f}%",
            独立_20日最大跌幅均值=f"{ev.max_dn20.mean()*100:.2f}%",
        )
        if len(ev) >= min_n:
            rows.append(row)
    return pd.DataFrame(rows)


def main():
    df = load_series("2011-01-01")
    print(f"中证1000样本：{df.index.min().date()} ~ {df.index.max().date()}，共 {len(df)} 个交易日")

    print("\n【1】按过去 20 日跌幅分档（2011 起，独立事件冷却 20 日）")
    print(stats_table(df, "r20",
                     [-1, -0.12, -0.08, -0.05, -0.03, 0.03, 1],
                     ["跌≥12%", "跌8~12%", "跌5~8%", "跌3~5%", "跌0~3%", "上涨"]).to_string(index=False))

    print("\n【2】按距 250 日高点回撤分档（2011 起）")
    print(stats_table(df, "dd250",
                     [-1, -0.30, -0.20, -0.15, -0.10, -0.05, 0.01],
                     ["回撤≥30%", "回撤20~30%", "回撤15~20%", "回撤10~15%", "回撤5~10%", "回撤<5%"]).to_string(index=False))

    print("\n【3】按 250 日价格分位分档（2011 起）")
    print(stats_table(df, "pct250",
                     [-0.01, 0.05, 0.10, 0.20, 0.40, 0.70, 1.01],
                     ["0~5%", "5~10%", "10~20%", "20~40%", "40~70%", "70~100%"]).to_string(index=False))

    print("\n【4】交叉：距 250 日高点回撤 × 过去 20 日跌幅")
    dd_bins = [-1, -0.20, -0.15, -0.10, -0.05, 0.01]
    dd_lbl = ["回撤≥20%", "回撤15~20%", "回撤10~15%", "回撤5~10%", "回撤<5%"]
    r_bins = [-1, -0.08, -0.05, -0.03, 0.03, 1]
    r_lbl = ["20日跌≥8%", "20日跌5~8%", "20日跌3~5%", "20日跌0~3%", "20日上涨"]
    work = df.copy()
    work["dd_b"] = pd.cut(work.dd250, bins=dd_bins, labels=dd_lbl, right=False)
    work["r_b"] = pd.cut(work.r20, bins=r_bins, labels=r_lbl, right=False)
    pos_map = {d: i for i, d in enumerate(work.index)}
    cross = []
    for db in dd_lbl:
        for rb in r_lbl:
            sub = work[(work.dd_b == db) & (work.r_b == rb)]
            if len(sub) < 5:
                continue
            ev_idx, last = [], -10_000
            for d in sub.index:
                i = pos_map[d]
                if i - last > 20:
                    ev_idx.append(d)
                    last = i
            ev = sub.loc[ev_idx]
            if len(ev) < 3:
                continue
            cross.append(dict(
                回撤档位=db, 跌幅档位=rb, 交易日=len(sub), 独立事件=len(ev),
                收涨概率=f"{(ev.ret20 > 0).mean()*100:.0f}%",
                涨超5概率=f"{(ev.max_up20 >= 0.05).mean()*100:.0f}%",
                涨超8概率=f"{(ev.max_up20 >= 0.08).mean()*100:.0f}%",
                收益中位=f"{ev.ret20.median()*100:+.2f}%",
                盈亏比=f"{ev.max_up20.mean()/abs(ev.max_dn20.mean()):.2f}",
            ))
    print(pd.DataFrame(cross).to_string(index=False))

    print("\n【5】连续下跌天数（要求 3 日跌幅 ≤-3%，2011 起）")
    work = df.copy()
    work["r3"] = work.close / work.close.shift(3) - 1.0
    work = work.dropna(subset=["r3"])
    work["st_b"] = pd.cut(work.down_streak, bins=[2, 3, 4, 5, 30], labels=["连跌3天", "连跌4天", "连跌5天", "连跌≥6天"], right=True)
    pos_map = {d: i for i, d in enumerate(work.index)}
    rows = []
    for b in ["连跌3天", "连跌4天", "连跌5天", "连跌≥6天"]:
        sub = work[(work.st_b == b) & (work.r3 <= -0.03)]
        ev_idx, last = [], -10_000
        for d in sub.index:
            i = pos_map[d]
            if i - last > 20:
                ev_idx.append(d)
                last = i
        ev = sub.loc[ev_idx]
        if len(ev) >= 3:
            rows.append(dict(区间=b, 交易日=len(sub), 独立事件=len(ev),
                             收涨概率=f"{(ev.ret20 > 0).mean()*100:.0f}%",
                             涨超5概率=f"{(ev.max_up20 >= 0.05).mean()*100:.0f}%",
                             收益中位=f"{ev.ret20.median()*100:+.2f}%",
                             最大反弹均值=f"{ev.max_up20.mean()*100:.2f}%"))
    print(pd.DataFrame(rows).to_string(index=False))


if __name__ == "__main__":
    main()
