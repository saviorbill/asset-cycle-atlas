# -*- coding: utf-8 -*-
"""对网格搜索选出的头部组合做精确逐日复核，并检验隐波分位过滤是否提升赔率"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from exp_extreme_index_options import load_underlying, daily_features  # noqa: E402
from exp_two_regimes import build_ctx, pick_call, EQ0  # noqa: E402
from exp_option_grid import build_signals  # noqa: E402


def exact_run(ctx, sig_name, dte_lo, dte_hi, otm, hold_days, bet, iv_max=None, fixed_bet=True):
    S, by_day = ctx["S"], ctx["by_day"]
    fire = build_signals(ctx["feat"], S)[sig_name].reindex(ctx["feat"].index).fillna(False)
    ch = pd.concat([day for day in by_day.values()], ignore_index=True)
    ivf = daily_features(S, ch)[["iv_pct"]]
    cal = [d for d in ctx["feat"].index if d in by_day and d >= ctx["start"]]
    cash = EQ0
    pos = pend = None
    trades = []
    for i, d in enumerate(cal):
        day = by_day[d]
        S1 = float(S.asof(d))
        if pos is not None:
            sub = day[(day.call_put == "C") & (day.mat == pos["mat"]) & (day.K == pos["K"])]
            if len(sub):
                pos["last_px"] = float(sub.px.iloc[0])
            pos["held"] += 1
            if pos["held"] >= hold_days or (pos["mat"] - d).days <= 15 or i == len(cal) - 1:
                proceeds = pos["lots"] * pos["mult"] * pos["last_px"] - pos["lots"] * (2.0 + 0.0002 * pos["entry_px"] * pos["mult"])
                pnl = proceeds - pos["cost"]
                cash += proceeds
                pos["pnl"] = pnl
                pos["mult_ret"] = pos["last_px"] / pos["entry_px"]
                trades.append(pos)
                pos = None
        if pos is None and pend is not None:
            ivp = float(ivf["iv_pct"].asof(d)) if d in ivf.index else np.nan
            if iv_max is None or (np.isfinite(ivp) and ivp <= iv_max):
                leg = pick_call(day, S1, otm, dte_lo, dte_hi)
                if leg:
                    unit = leg["px"] * leg["mult"] + 2.0 + 0.0002 * leg["px"] * leg["mult"]
                    eq_base = EQ0 if fixed_bet else cash
                    lots = int(np.floor(bet * eq_base / unit))
                    if lots < 1 and unit <= 0.08 * eq_base:
                        lots = 1
                    if 1 <= lots <= 100 and cash >= lots * unit:
                        cost = lots * unit
                        cash -= cost
                        pos = dict(open_d=d, mat=leg["mat"], K=leg["K"], lots=lots, mult=leg["mult"],
                                   entry_px=leg["px"], last_px=leg["px"], cost=cost, held=0, iv_pct=ivp)
            pend = None
        if pos is None and pend is None and i + 1 < len(cal) and bool(fire.loc[d]):
            pend = dict()
    tr = pd.DataFrame(trades)
    if tr.empty:
        return cash, tr
    ex = tr[~tr.open_d.dt.strftime("%Y-%m-%d").str.startswith(("2024-08", "2024-09"))]
    pf = tr.loc[tr.pnl > 0, "pnl"].sum() / max(1.0, abs(tr.loc[tr.pnl <= 0, "pnl"].sum()))
    print(f"  [{sig_name} | {dte_lo}-{dte_hi}天 | 虚值{otm*100:.0f}% | {hold_days}天 | 仓{bet*100:.0f}% | IV≤{iv_max}] "
          f"期末 {cash:,.0f}（{(cash/EQ0-1)*100:+.1f}%）｜{len(tr)} 笔｜胜率 {(tr.pnl>0).mean()*100:.0f}%｜"
          f"PF {pf:.2f}｜剔24-08/09 {ex.pnl.sum():+,.0f}｜最大 {tr.mult_ret.max():.1f}x")
    return cash, tr


def main():
    ctx = build_ctx("MO", "中证1000", "OP000852.SH", "2022-07-22")
    print("=== MO 精确复核示例 ===")
    for bet in (0.01, 0.03, 0.05):
        exact_run(ctx, "B1_低位5_20跌5", 60, 100, 0.15, 9, bet)
    exact_run(ctx, "R1_5日跌6", 15, 45, 0.05, 2, 0.05)


if __name__ == "__main__":
    main()
