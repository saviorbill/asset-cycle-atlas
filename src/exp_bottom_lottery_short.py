# -*- coding: utf-8 -*-
"""底部彩票短持有回测：60–100 天期 Call，持有 5–9 天（<10 天），左侧埋伏、每次 5% 权利金

触发（次日直接买，不追涨不等确认）：
  orig_low  ：250 日分位 ≤5% 且 20 日跌 ≥5%
  deep_panic：回撤 ≥25% 且 20 日跌 ≥8%
  deep_low  ：回撤 ≥30% 且 250 日分位 ≤5%（深度底部彩票）
  drop5_low ：250 日分位 ≤15% 且 5 日跌 ≥6%（低位急跌博 V 型）
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from exp_two_regimes import build_ctx, pick_call, EQ0, BUDGET_PCT, MAX_SINGLE_PCT, MIN_DTE_EXIT  # noqa: E402

TARGETS = [
    ("MO", "中证1000", "OP000852.SH", "2022-07-22"),
    ("IO", "沪深300", "OP000300.SH", "2019-12-23"),
]


def signal_mask(f, S, trig):
    if trig == "orig_low":
        return (f.pct250 <= 0.05) & (f.r20 <= -0.05)
    if trig == "deep_panic":
        return (f.dd250 <= -0.25) & (f.r20 <= -0.08)
    if trig == "deep_low":
        return (f.dd250 <= -0.30) & (f.pct250 <= 0.05)
    if trig == "drop5_low":
        return (f.pct250 <= 0.15) & (f.r5 <= -0.06)
    raise ValueError(trig)


def run_short(ctx, trig, otm, hold_days, bud=BUDGET_PCT):
    S, by_day = ctx["S"], ctx["by_day"]
    fire = signal_mask(ctx["feat"], S, trig)
    cal = [d for d in ctx["feat"].index if d in by_day and d >= ctx["start"]]
    eq = cash = EQ0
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
            if pos["held"] >= hold_days or (pos["mat"] - d).days <= MIN_DTE_EXIT or i == len(cal) - 1:
                proceeds = pos["lots"] * pos["mult"] * pos["last_px"] - pos["lots"] * (2.0 + 0.0002 * pos["entry_px"] * pos["mult"])
                pnl = proceeds - pos["cost"]
                cash += proceeds
                eq = cash
                pos["pnl"] = pnl
                pos["mult_ret"] = pos["last_px"] / pos["entry_px"]
                trades.append(pos)
                pos = None
        if pos is None and pend is not None:
            leg = pick_call(day, S1, otm, 60, 100)
            if leg:
                unit = leg["px"] * leg["mult"] + 2.0 + 0.0002 * leg["px"] * leg["mult"]
                lots = int(np.floor(bud * eq / unit))
                if lots < 1 and unit <= MAX_SINGLE_PCT * eq:
                    lots = 1
                if 1 <= lots <= 100:
                    cost = lots * unit
                    cash -= cost
                    pos = dict(open_d=d, mat=leg["mat"], K=leg["K"], lots=lots, mult=leg["mult"],
                               entry_px=leg["px"], last_px=leg["px"], cost=cost, held=0)
            pend = None
        if pos is None and pend is None and i + 1 < len(cal) and bool(fire.loc[d]):
            pend = dict()
    return eq, pd.DataFrame(trades)


def main():
    for code, col, oc, start in TARGETS:
        ctx = build_ctx(code, col, oc, start)
        print(f"\n================ {code} · 60–100 天期 · 短持有（5–9 天）================")
        rows = []
        for bud in (0.05, 0.01):
            for trig in ("orig_low", "deep_panic", "deep_low", "drop5_low"):
                for otm in (0.03, 0.05, 0.08, 0.10, 0.15, 0.20, 0.25):
                    for hd in (5, 7, 9):
                        eq, tr = run_short(ctx, trig, otm, hd, bud)
                        if tr.empty:
                            continue
                        ex = tr[~tr.open_d.dt.strftime("%Y-%m-%d").str.startswith(("2024-08", "2024-09"))]
                        rows.append(dict(
                            仓位=f"{bud*100:.0f}%", 触发=trig, 虚值=f"{otm*100:.0f}%", 持有=f"{hd}天",
                            笔数=len(tr), 胜率=f"{(tr.pnl > 0).mean()*100:.0f}%",
                            总盈亏=f"{tr.pnl.sum():+,.0f}", 剔24_08_09=f"{ex.pnl.sum():+,.0f}",
                            盈亏比=f"{tr.loc[tr.pnl>0,'pnl'].sum()/max(1,abs(tr.loc[tr.pnl<=0,'pnl'].sum())):.2f}",
                            最大亏损=f"{tr.pnl.min():+,.0f}", 最大倍数=f"{tr.mult_ret.max():.1f}x",
                            期末=f"{eq:,.0f}",
                        ))
        df = pd.DataFrame(rows)
        for bud in ("5%", "1%"):
            sub = df[df.仓位 == bud].drop(columns=["仓位"])
            print(f"\n--- 每次权利金 {bud}（仅列有成交组合）---")
            print(sub.to_string(index=False))


if __name__ == "__main__":
    main()
