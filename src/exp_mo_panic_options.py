# -*- coding: utf-8 -*-
"""基于中证1000历史下跌统计的期权下注验证（MO，2022-07 起）

信号来自 2005 年以来指数统计（exp_mo_rebound_stats.py）：
  panic12     ：20 日跌幅 ≤−12%（22 年独立事件 37 次，20 日收涨 65%，20 日内涨超 5% 达 70%）
  deep_recover：距 250 日高点回撤 ≥25% 且 20 日收益回到 0~3%（深跌后企稳回升，收涨 64%）
对比入场：信号次日直接买（左侧） vs 5 日内收盘站上 10 日线再买（右侧）
口径：50 万本金，每笔权利金 5%，3% 虚值 Call（60–100 天期），持有 20 个交易日或 DTE≤15 平仓
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from exp_lottery_barbell import build_contexts, pick_otm_call, EQ0, HOLD_DAYS, MIN_DTE_EXIT  # noqa: E402


def run_mo(ctx, signal, entry_mode, dte_lo=60, dte_hi=100, eq0=EQ0):
    S, by_day, feat = ctx["S"], ctx["by_day"], ctx["feat"]
    feat = feat.copy()
    feat["dd250"] = S / S.rolling(250, min_periods=120).max() - 1.0
    cal = [d for d in feat.index if d in by_day and d >= pd.Timestamp("2022-07-22")]
    eq, cash = eq0, eq0
    pos, pend = None, None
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
                trades.append(dict(sig_d=pos["sig_d"].strftime("%Y-%m-%d"), open=pos["open_d"].strftime("%Y-%m-%d"),
                                   close=d.strftime("%Y-%m-%d"), held=pos["held"], lots=pos["lots"], K=pos["K"],
                                   cost=round(pos["cost"], 0), pnl=round(pnl, 0), mult=round(pos["last_px"] / pos["entry_px"], 2)))
                pos = None
        if pos is None and pend is not None:
            pend["wait"] += 1
            ok = True if entry_mode == "next_day" else (S1 > float(f.ma10))
            if ok:
                leg = pick_otm_call(day, S1, dte_lo, dte_hi)
                if leg:
                    lots = int(np.floor(0.05 * eq / (leg["px"] * leg["mult"] + 2.0 + 0.0002 * leg["px"] * leg["mult"])))
                    if 1 <= lots <= 50:
                        cost = lots * (leg["px"] * leg["mult"] + 2.0 + 0.0002 * leg["px"] * leg["mult"])
                        cash -= cost
                        pos = dict(sig_d=pend["sig_d"], open_d=d, mat=leg["mat"], K=leg["K"], lots=lots,
                                   mult=leg["mult"], entry_px=leg["px"], last_px=leg["px"], cost=cost, held=0)
                pend = None
            elif pend["wait"] >= 5:
                pend = None
        if pos is None and pend is None and i + 1 < len(cal):
            fire = (f.r20 <= -0.12) if signal == "panic12" else (f.dd250 <= -0.25 and 0 < f.r20 <= 0.03)
            if fire:
                pend = dict(wait=0, sig_d=d)
    return eq, pd.DataFrame(trades)


def main():
    ctx = next(c for c in build_contexts() if c["code"] == "MO")
    for sig in ("panic12", "deep_recover"):
        for mode in ("next_day", "ma10"):
            eq, tr = run_mo(ctx, sig, mode)
            win = f"{(tr.pnl > 0).mean()*100:.0f}%" if len(tr) else "-"
            print(f"\n== MO · {sig} · {'次日直接买' if mode == 'next_day' else '10日线右侧确认'} ==")
            print(f"  期末 {eq:,.0f} 元（{(eq/EQ0-1)*100:+.1f}%）｜ 成交 {len(tr)} 笔 ｜ 胜率 {win}")
            if len(tr):
                print(tr.to_string(index=False))


if __name__ == "__main__":
    main()
