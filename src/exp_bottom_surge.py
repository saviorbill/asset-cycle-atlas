# -*- coding: utf-8 -*-
"""股指底部大涨与超跌反弹研究：从历史指数走势出发，为深度虚值 Call 找高赔率窗口

研究对象：中证1000（2005-07 起）、沪深300（2005-07 起）
一、底部大涨事件：收盘创 60 日新低后，20 个交易日内最大涨幅 ≥15%（独立事件，60 日冷却）
   统计起点的事前特征（回撤、分位、20/60 日跌幅、波动率、前 5 日是否企稳）与后续涨幅/耗时
二、超跌条件 → 未来 20/40/60 日出现 ≥10% / ≥15% / ≥20% 反弹的概率、等待天数与继续下探风险
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV  # noqa: E402


def load_feat(col):
    idx = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    s = idx[col].dropna()
    s = s[s > 0]
    f = pd.DataFrame(index=s.index)
    f["close"] = s
    f["pct250"] = s.rolling(250, min_periods=120).rank(pct=True)
    f["dd250"] = s / s.rolling(250, min_periods=120).max() - 1.0
    for n in (5, 10, 20, 60):
        f[f"r{n}"] = s / s.shift(n) - 1.0
    f["vol20"] = s.pct_change(fill_method=None).rolling(20).std() * np.sqrt(252)
    f["low60"] = s == s.rolling(60).min()
    for h in (20, 40, 60):
        f[f"up{h}"] = pd.concat([(s.shift(-k) / s - 1.0) for k in range(1, h + 1)], axis=1).max(axis=1)
        f[f"dn{h}"] = pd.concat([(s.shift(-k) / s - 1.0) for k in range(1, h + 1)], axis=1).min(axis=1)
        hit = pd.concat([(s.shift(-k) / s - 1.0 >= 0.15) for k in range(1, h + 1)], axis=1)
        arr = np.full(len(s), np.nan)
        vals = hit.values
        for i in range(len(s)):
            js = np.where(vals[i])[0]
            if len(js):
                arr[i] = js[0] + 1
        f[f"tdays15_{h}"] = arr
    return f.dropna(subset=["pct250", "dd250", "r20", "up60"])


def bottom_surges(f, min_gain=0.15, cooldown=60):
    surges = f[f.low60 & (f.up20 >= min_gain)].copy()
    keep, last = [], -10_000
    pos = {d: i for i, d in enumerate(f.index)}
    for d in surges.index:
        i = pos[d]
        if i - last > cooldown:
            keep.append(d)
            last = i
    return surges.loc[keep]


def cond_stats(f, name, mask, cooldown=20):
    sub = f[mask]
    pos = {d: i for i, d in enumerate(f.index)}
    keep, last = [], -10_000
    for d in sub.index:
        i = pos[d]
        if i - last > cooldown:
            keep.append(d)
            last = i
    ev = f.loc[keep]
    if len(ev) < 3:
        return None
    return dict(
        超跌条件=name, 独立事件=len(ev),
        涨超10_20日=f"{(ev.up20 >= 0.10).mean()*100:.0f}%",
        涨超15_20日=f"{(ev.up20 >= 0.15).mean()*100:.0f}%",
        涨超15_40日=f"{(ev.up40 >= 0.15).mean()*100:.0f}%",
        涨超15_60日=f"{(ev.up60 >= 0.15).mean()*100:.0f}%",
        涨超20_60日=f"{(ev.up60 >= 0.20).mean()*100:.0f}%",
        达15所需日中位=f"{ev.tdays15_60.median():.0f}",
        达15所需日P75=f"{ev.tdays15_60.quantile(0.75):.0f}",
        未来20日最大跌幅中位=f"{ev.dn20.median()*100:.1f}%",
    )


def main():
    for col in ("中证1000", "沪深300"):
        f = load_feat(col)
        print(f"\n================ {col}（{f.index.min().date()} ~ {f.index.max().date()}）================")
        bs = bottom_surges(f, 0.15)
        print(f"\n【1】底部大涨事件（创60日新低后20日内涨≥15%）：共 {len(bs)} 次")
        desc = pd.DataFrame({
            "中位数": bs[["dd250", "pct250", "r5", "r20", "r60", "vol20", "up20", "up40", "tdays15_40"]].median(),
            "P25": bs[["dd250", "pct250", "r5", "r20", "r60", "vol20", "up20", "up40", "tdays15_40"]].quantile(0.25),
            "P75": bs[["dd250", "pct250", "r5", "r20", "r60", "vol20", "up20", "up40", "tdays15_40"]].quantile(0.75),
        }).T
        print((desc * pd.Series({"dd250": 100, "pct250": 100, "r5": 100, "r20": 100, "r60": 100,
                                 "vol20": 100, "up20": 100, "up40": 100, "tdays15_40": 1})).round(1).to_string())
        print("底部大涨起点分位分布：≤5% 占 {:.0f}%｜≤15% 占 {:.0f}%｜≤30% 占 {:.0f}%".format(
            (bs.pct250 <= 0.05).mean()*100, (bs.pct250 <= 0.15).mean()*100, (bs.pct250 <= 0.30).mean()*100))
        print("底部大涨起点回撤分布：≥25% 占 {:.0f}%｜≥30% 占 {:.0f}%".format(
            (bs.dd250 <= -0.25).mean()*100, (bs.dd250 <= -0.30).mean()*100))
        print("明细（日期 | 回撤 | 分位 | 20日跌幅 | 20日最大涨幅 | 40日最大涨幅）:")
        for d, r in bs.iterrows():
            print(f"  {d.strftime('%Y-%m-%d')} | dd={r.dd250*100:5.1f}% | pct={r.pct250*100:4.1f}% | "
                  f"r20={r.r20*100:5.1f}% | up20={r.up20*100:5.1f}% | up40={r.up40*100:5.1f}%")

        print(f"\n【2】不同超跌条件 → 后续大涨概率与等待时间")
        conds = [
            ("回撤≥20%（未急跌）", (f.dd250 <= -0.20) & (f.r20 > -0.08)),
            ("回撤≥30%（不限跌幅）", f.dd250 <= -0.30),
            ("20日急跌≥12%（不限回撤）", f.r20 <= -0.12),
            ("回撤≥25% 且 20日跌≥8%", (f.dd250 <= -0.25) & (f.r20 <= -0.08)),
            ("回撤≥30% 且 20日跌≥10%", (f.dd250 <= -0.30) & (f.r20 <= -0.10)),
            ("回撤≥25% 且 5日跌≥6%", (f.dd250 <= -0.25) & (f.r5 <= -0.06)),
        ]
        rows = [cond_stats(f, n, m) for n, m in conds]
        print(pd.DataFrame([r for r in rows if r]).to_string(index=False))

    print("\n【3】2026-11-26 中证1000 对照")
    f = load_feat("中证1000")
    d = pd.Timestamp("2026-11-26")
    r = f.loc[d]
    print(f"  回撤 {r.dd250*100:.1f}%（历史底部大涨起点中位 {bottom_surges(f).dd250.median()*100:.1f}%）｜"
          f"分位 {r.pct250*100:.1f}%｜20日跌 {r.r20*100:.1f}%｜60日跌 {r.r60*100:.1f}%")
    print("  11-26 之后实际：", f.loc["2026-11-26":, ["close"]].T.round(1).to_string())


if __name__ == "__main__":
    main()
