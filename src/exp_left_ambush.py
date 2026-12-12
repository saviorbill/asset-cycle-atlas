# -*- coding: utf-8 -*-
"""左侧埋伏买 Call：不追涨、不等右侧确认，60–100 天期、10% 以内虚值，每次 5% 权利金

统一口径：
  本金 50 万，每次信号次日直接买，权利金 = 当时权益 5%（单手超 5% 但 ≤8% 允许买 1 手）
  合约：60–100 天期 Call，虚值 3% / 5% / 8% / 10%
  退出：A. fixed20 —— 固定持有 20 个交易日或 DTE≤15 平仓；
        B. trail25 —— 期权翻 2 倍后自最高点回落 25% 止盈，最长持有 45 日或 DTE≤15 平仓
  标的：中证1000（MO，2022-07 起）、沪深300（IO，2019-12 起），同一时刻最多 1 笔持仓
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


def ambush_mask(f, trig):
    if trig == "orig_low":        # 原规则：250日分位≤5% 且 20日跌≥5%
        return (f.pct250 <= 0.05) & (f.r20 <= -0.05)
    if trig == "deep_panic":      # 深跌恐慌：回撤≥25% 且 20日跌≥8%
        return (f.dd250 <= -0.25) & (f.r20 <= -0.08)
    if trig == "slow_down":       # 深跌低位 + 近3日跌幅>-3%（跌势暂缓即埋伏）
        return (f.dd250 <= -0.25) & (f.pct250 <= 0.15) & (f.r3 > -0.03)
    if trig == "capitulation":    # 低位单日恐慌大跌≥3.5%（博V型反转）
        return (f.pct250 <= 0.10) & (f.d1 <= -0.035)
    if trig == "exhaustion":      # 深跌后10日跌速衰竭（-6%~+2%）
        return (f.dd250 <= -0.30) & (f.r10 >= -0.06) & (f.r10 <= 0.02) & (f.r20 <= -0.05)
    raise ValueError(trig)


def run_ambush(ctx, trig, otm, exit_mode="fixed20"):
    S, by_day = ctx["S"], ctx["by_day"]
    f = ctx["feat"].copy()
    f["d1"] = S / S.shift(1) - 1.0
    f["r10"] = S / S.shift(10) - 1.0
    fire = ambush_mask(f, trig)
    cal = [d for d in f.index if d in by_day and d >= ctx["start"]]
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
                pos["peak"] = max(pos["peak"], pos["last_px"])
            pos["held"] += 1
            hit = exit_mode == "trail25" and pos["peak"] >= pos["entry_px"] * 2.0 and pos["last_px"] <= pos["peak"] * 0.75
            max_hold = 45 if exit_mode == "trail25" else 20
            if pos["held"] >= max_hold or (pos["mat"] - d).days <= MIN_DTE_EXIT or hit or i == len(cal) - 1:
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
                lots = int(np.floor(BUDGET_PCT * eq / unit))
                if lots < 1 and unit <= MAX_SINGLE_PCT * eq:
                    lots = 1
                if 1 <= lots <= 60:
                    cost = lots * unit
                    cash -= cost
                    pos = dict(sig_d=pend["sig_d"], open_d=d, mat=leg["mat"], K=leg["K"], lots=lots,
                               mult=leg["mult"], entry_px=leg["px"], last_px=leg["px"], peak=leg["px"],
                               cost=cost, held=0, S_entry=S1)
            pend = None
        if pos is None and pend is None and i + 1 < len(cal) and bool(fire.loc[d]):
            pend = dict(sig_d=d)
    return eq, pd.DataFrame(trades)


def main():
    for code, col, oc, start in TARGETS:
        ctx = build_ctx(code, col, oc, start)
        print(f"\n================ {code}（期权 {start} 起，数据已补齐）· 左侧埋伏 ================")
        rows = []
        for trig in ("orig_low", "deep_panic", "slow_down", "capitulation", "exhaustion"):
            for otm in (0.03, 0.05, 0.08, 0.10):
                for mode in ("fixed20", "trail25"):
                    eq, tr = run_ambush(ctx, trig, otm, mode)
                    if tr.empty:
                        rows.append(dict(触发=trig, 虚值=f"{otm*100:.0f}%", 退出=mode, 笔数=0))
                        continue
                    ex = tr[~tr.open_d.dt.strftime("%Y-%m-%d").str.startswith(("2024-08", "2024-09"))]
                    rows.append(dict(
                        触发=trig, 虚值=f"{otm*100:.0f}%", 退出=mode, 笔数=len(tr),
                        胜率=f"{(tr.pnl > 0).mean()*100:.0f}%",
                        总盈亏=f"{tr.pnl.sum():+,.0f}",
                        剔24_08_09=f"{ex.pnl.sum():+,.0f}",
                        最大亏损=f"{tr.pnl.min():+,.0f}",
                        最大倍数=f"{tr.mult_ret.max():.1f}x",
                        期末=f"{eq:,.0f}",
                    ))
        df = pd.DataFrame(rows)
        for mode in ("fixed20", "trail25"):
            print(f"\n--- 退出方式：{mode} ---")
            print(df[df.退出 == mode].drop(columns=["退出"]).to_string(index=False))


if __name__ == "__main__":
    main()
