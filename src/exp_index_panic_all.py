# -*- coding: utf-8 -*-
"""中证1000 / 沪深300 / 上证50 急跌博反弹对比：22 年指数统计 + 期权实测

结论速览：
  MO（中证1000）：20 日急跌 ≥12% 为最佳击球区（22 年 37 次独立事件，收涨 65%，涨超 5% 达 70%）；
                  期权 2022-07 起次日直接买 Call 5 战 4 胜（+11.1%）。
  IO（沪深300）  ：指数在 20 日急跌 8~10% 收涨 64%，但反弹幅度不足以覆盖 3% 虚值 Call 成本，
                  期权 2019-12 起 11 战胜率 45%，期末 −1.6%。
  HO（上证50）   ：22 年各档急跌均无显著超额胜率；2022-12 期权上市以来 20 日最大跌幅仅 −7.98%，0 次触发。
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV  # noqa: E402
from exp_extreme_index_options import load_underlying  # noqa: E402
from exp_lottery_barbell import pick_otm_call, EQ0, HOLD_DAYS, MIN_DTE_EXIT  # noqa: E402

SPECS = [
    ("MO", "中证1000", "OP000852.SH", "2022-07-22", [-0.12, -0.08, -0.05]),
    ("IO", "沪深300", "OP000300.SH", "2019-12-23", [-0.12, -0.10, -0.08, -0.05]),
    ("HO", "上证50", "OP000016.SH", "2022-12-19", [-0.12, -0.08, -0.05]),
]


def index_events(S, thr, cooldown=20):
    r20 = S / S.shift(20) - 1.0
    ret20 = S.shift(-20) / S - 1.0
    max_up20 = pd.concat([(S.shift(-k) / S - 1.0) for k in range(1, 21)], axis=1).max(axis=1)
    max_dn20 = pd.concat([(S.shift(-k) / S - 1.0) for k in range(1, 21)], axis=1).min(axis=1)
    df = pd.DataFrame({"r20": r20, "ret20": ret20, "max_up20": max_up20, "max_dn20": max_dn20}).loc["2005-01-01":].dropna()
    ev_idx, last = [], -10_000
    for i, hit in enumerate(df.r20 <= thr):
        if hit and i - last > cooldown:
            ev_idx.append(df.index[i])
            last = i
    return df.loc[ev_idx]


def option_bt(S, opt_code, list_date, thr, mode):
    ch = load_underlying(opt_code)
    by_day = {dt: day for dt, day in ch.groupby("dt")}
    feat = pd.DataFrame(index=S.index)
    feat["r20"] = S / S.shift(20) - 1.0
    feat["ma10"] = S.rolling(10).mean()
    cal = [d for d in feat.index if d in by_day and d >= pd.Timestamp(list_date)]
    eq = cash = EQ0
    pos = pend = None
    trades = []
    for i, d in enumerate(cal):
        day = by_day[d]
        S1 = float(S.asof(d))
        f = feat.loc[d]
        if pos is not None:
            sub = day[(day.call_put == "C") & (day.mat == pos["mat"]) & (day.K == pos["K"])]
            if len(sub):
                pos["last_px"] = float(sub.px.iloc[0])
            pos["held"] += 1
            if pos["held"] >= HOLD_DAYS or (pos["mat"] - d).days <= MIN_DTE_EXIT or i == len(cal) - 1:
                proceeds = pos["lots"] * pos["mult"] * pos["last_px"] - pos["lots"] * (2.0 + 0.0002 * pos["entry_px"] * pos["mult"])
                pnl = proceeds - pos["cost"]
                cash += proceeds
                eq = cash
                trades.append(dict(open=pos["open_d"].strftime("%Y-%m-%d"), lots=pos["lots"],
                                   pnl=round(pnl), mult=round(pos["last_px"] / pos["entry_px"], 2)))
                pos = None
        if pos is None and pend is not None:
            pend["wait"] += 1
            if mode == "next_day" or S1 > float(f.ma10):
                leg = pick_otm_call(day, S1, 60, 100)
                if leg:
                    lots = int(np.floor(0.05 * eq / (leg["px"] * leg["mult"] + 2.0 + 0.0002 * leg["px"] * leg["mult"])))
                    if 1 <= lots <= 50:
                        cost = lots * (leg["px"] * leg["mult"] + 2.0 + 0.0002 * leg["px"] * leg["mult"])
                        cash -= cost
                        pos = dict(open_d=d, mat=leg["mat"], K=leg["K"], lots=lots, mult=leg["mult"],
                                   entry_px=leg["px"], last_px=leg["px"], cost=cost, held=0)
                pend = None
            elif pend["wait"] >= 5:
                pend = None
        if pos is None and pend is None and i + 1 < len(cal) and f.r20 <= thr:
            pend = dict(wait=0)
    return eq, pd.DataFrame(trades)


def main():
    idx = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    for code, col, oc, list_date, thrs in SPECS:
        S = idx[col].dropna()
        S = S[S > 0]
        print(f"\n================ {col}（{code}，期权 {list_date} 起）================")
        for thr in thrs:
            ev = index_events(S, thr)
            if len(ev) < 3:
                print(f"  指数急跌≤{thr*100:.0f}%：独立事件不足（{len(ev)} 次）")
                continue
            print(f"  指数急跌≤{thr*100:>3.0f}%：22年独立事件 {len(ev):2d} 次｜收涨 {(ev.ret20>0).mean()*100:3.0f}%｜"
                  f"涨超5% {(ev.max_up20>=0.05).mean()*100:3.0f}%｜涨超8% {(ev.max_up20>=0.08).mean()*100:3.0f}%｜"
                  f"中位 {ev.ret20.median()*100:+5.2f}%｜盈亏比 {ev.max_up20.mean()/abs(ev.max_dn20.mean()):.2f}")
            for mode in ("next_day", "ma10"):
                eq, tr = option_bt(S, oc, list_date, thr, mode)
                win = f"{(tr.pnl>0).mean()*100:.0f}%" if len(tr) else "-"
                print(f"      期权[{mode:8s}]：成交 {len(tr):2d} 笔｜胜率 {win:>4s}｜期末 {eq:,.0f}（{(eq/EQ0-1)*100:+.1f}%）")


if __name__ == "__main__":
    main()
