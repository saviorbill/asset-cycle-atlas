# -*- coding: utf-8 -*-
"""22 年三大指数黑天鹅事件全景识别与反弹博弈价值评估

黑天鹅定义（满足任一，10 个交易日冷却去重）：
  1. 单日暴跌：日跌幅 ≤−4.5%
  2. 短期闪崩：3 日跌幅 ≤−7% 或 5 日跌幅 ≤−9%
  3. 中期崩盘：20 日跌幅 ≤−13%
  4. 波动率脉冲：20 日年化波动率 ≥45% 且当日收阴（≤−1.5%）
对每次事件评估：类型、当时位置（250 日分位/回撤/全 A 宽度）、未来 5/10/20/40 日最大反弹幅度、
继续下探风险（未来 10 日最大跌幅）、以及是否被现有三条规则（短线5日≤−6% / 彩票分位≤5% / 错杀20日≤−12%）覆盖。
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV  # noqa: E402
from exp_regime_option import load_market_state  # noqa: E402


def load_events(col, mkt):
    idx = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    s = idx[col].dropna()
    s = s[s > 0].loc["2005-01-01":]
    f = pd.DataFrame(index=s.index)
    f["close"] = s
    f["d1"] = s / s.shift(1) - 1.0
    f["r3"] = s / s.shift(3) - 1.0
    f["r5"] = s / s.shift(5) - 1.0
    f["r10"] = s / s.shift(10) - 1.0
    f["r20"] = s / s.shift(20) - 1.0
    f["r60"] = s / s.shift(60) - 1.0
    f["pct250"] = s.rolling(250, min_periods=120).rank(pct=True)
    f["dd250"] = s / s.rolling(250, min_periods=120).max() - 1.0
    f["vol20"] = s.pct_change(fill_method=None).rolling(20).std() * np.sqrt(252)
    for h in (5, 10, 20, 40):
        f[f"up{h}"] = pd.concat([(s.shift(-k) / s - 1.0) for k in range(1, h + 1)], axis=1).max(axis=1)
    f["dn10"] = pd.concat([(s.shift(-k) / s - 1.0) for k in range(1, 11)], axis=1).min(axis=1)
    f = f.join(mkt[["above200"]], how="left").ffill()

    cond = (f.d1 <= -0.045) | (f.r3 <= -0.07) | (f.r5 <= -0.09) | (f.r20 <= -0.13) | ((f.vol20 >= 0.45) & (f.d1 <= -0.015))
    pos = {d: i for i, d in enumerate(f.index)}
    ev, last = [], -10_000
    for d in f[cond.fillna(False)].index:
        if pos[d] - last > 10:
            ev.append(d)
            last = pos[d]
    return f.loc[ev].loc["2006-01-01":], f


def classify(r):
    if r.r5 <= -0.09 and r.pct250 <= 0.15:
        return "B_熊市末端流动性危机"
    if r.pct250 > 0.30 and r.r20 <= -0.12:
        return "A_高位/平台期突发错杀"
    if r.pct250 <= 0.15:
        return "B_熊市主跌/二次探底"
    return "C_上涨途中急跌"


def covered(r):
    tags = []
    if r.r5 <= -0.06:
        tags.append("短线")
    if r.pct250 <= 0.05 and r.r20 <= -0.05:
        tags.append("彩票")
    if r.r20 <= -0.12 and r.pct250 <= 0.50:
        tags.append("错杀")
    return "+".join(tags) if tags else "漏抓"


def main():
    for col in ("中证1000", "沪深300", "上证50"):
        ev, full = load_events(col, load_market_state())
        ev = ev.copy()
        ev["type"] = ev.apply(classify, axis=1)
        ev["cov"] = ev.apply(covered, axis=1)
        yrs = len(full) / 244.0
        print(f"\n================ {col}（{yrs:.1f} 年，共 {len(ev)} 次黑天鹅，年均 {len(ev)/yrs:.1f} 次）================")
        g = ev.groupby("type").agg(
            n=("close", "count"),
            up10_8=("up10", lambda x: f"{(x >= 0.08).mean()*100:.0f}%"),
            up20_12=("up20", lambda x: f"{(x >= 0.12).mean()*100:.0f}%"),
            up40_15=("up40", lambda x: f"{(x >= 0.15).mean()*100:.0f}%"),
            up20_med=("up20", lambda x: f"{x.median()*100:+.1f}%"),
            dn10_med=("dn10", lambda x: f"{x.median()*100:+.1f}%"),
        )
        print(g.to_string())
        cov_g = ev.groupby("cov").agg(n=("close", "count"), up20_med=("up20", lambda x: f"{x.median()*100:+.1f}%"),
                                      up20_12=("up20", lambda x: f"{(x >= 0.12).mean()*100:.0f}%"))
        print("策略覆盖情况：")
        print(cov_g.to_string())
        print("全部事件明细：")
        for d, r in ev.iterrows():
            print(f"  {d.strftime('%Y-%m-%d')} | {r['type']:18s} | 收盘{r.close:7.1f} | 5日{r.r5*100:+5.1f}% 20日{r.r20*100:+5.1f}% 60日{r.r60*100:+5.1f}% | "
                  f"分位{r.pct250*100:4.0f}% 宽度{r.above200*100:3.0f}% 波{r.vol20*100:3.0f}% | "
                  f"up10={r.up10*100:+5.1f}% up20={r.up20*100:+5.1f}% up40={r.up40*100:+5.1f}% dn10={r.dn10*100:+5.1f}% | {r['cov']}")


if __name__ == "__main__":
    main()
