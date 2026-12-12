# -*- coding: utf-8 -*-
"""分类持有回测：①指数底部埋伏（长线持有） vs ②大跌博弈反弹（持有 1–3 天）

统一口径：本金 50 万，每次信号次日直接买（不追涨不等确认），权利金 = 当时权益 5%（单手 ≤8% 可买 1 手）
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


def make_signal(f, S, trig):
    d1 = S / S.shift(1) - 1.0
    r10 = S / S.shift(10) - 1.0
    if trig == "orig_low":
        return (f.pct250 <= 0.05) & (f.r20 <= -0.05)
    if trig == "deep_panic":
        return (f.dd250 <= -0.25) & (f.r20 <= -0.08)
    if trig == "drop5_6":
        return f.r5 <= -0.06
    if trig == "capitulation":
        return (f.pct250 <= 0.10) & (d1 <= -0.035)
    if trig == "panic12":
        return f.r20 <= -0.12
    if trig == "streak3":
        return (f.down_streak >= 3) & (f.r3 <= -0.04)
    raise ValueError(trig)


def run_bt(ctx, trig, otm, dte_lo, dte_hi, hold_days=None, trail=None):
    """hold_days 为整数时固定持有 N 天；trail=(倍数门槛, 回撤比例) 时翻 N 倍后回撤止盈并拿到期前"""
    S, by_day = ctx["S"], ctx["by_day"]
    fire = make_signal(ctx["feat"], S, trig)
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
                pos["peak"] = max(pos["peak"], pos["last_px"])
            pos["held"] += 1
            hit = trail is not None and pos["peak"] >= pos["entry_px"] * trail[0] and \
                  pos["last_px"] <= pos["peak"] * (1.0 - trail[1])
            time_up = hold_days is not None and pos["held"] >= hold_days
            if time_up or (pos["mat"] - d).days <= MIN_DTE_EXIT or hit or i == len(cal) - 1:
                proceeds = pos["lots"] * pos["mult"] * pos["last_px"] - pos["lots"] * (2.0 + 0.0002 * pos["entry_px"] * pos["mult"])
                pnl = proceeds - pos["cost"]
                cash += proceeds
                eq = cash
                pos["pnl"] = pnl
                pos["mult_ret"] = pos["last_px"] / pos["entry_px"]
                trades.append(pos)
                pos = None
        if pos is None and pend is not None:
            leg = pick_call(day, S1, otm, dte_lo, dte_hi)
            if leg:
                unit = leg["px"] * leg["mult"] + 2.0 + 0.0002 * leg["px"] * leg["mult"]
                lots = int(np.floor(BUDGET_PCT * eq / unit))
                if lots < 1 and unit <= MAX_SINGLE_PCT * eq:
                    lots = 1
                if 1 <= lots <= 60:
                    cost = lots * unit
                    cash -= cost
                    pos = dict(open_d=d, mat=leg["mat"], K=leg["K"], lots=lots, mult=leg["mult"],
                               entry_px=leg["px"], last_px=leg["px"], peak=leg["px"], cost=cost, held=0)
            pend = None
        if pos is None and pend is None and i + 1 < len(cal) and bool(fire.loc[d]):
            pend = dict()
    return eq, pd.DataFrame(trades)


def fmt_row(trig, otm, mode, eq, tr):
    if tr.empty:
        return dict(触发=trig, 虚值=f"{otm*100:.0f}%", 退出=mode, 笔数=0)
    ex = tr[~tr.open_d.dt.strftime("%Y-%m-%d").str.startswith(("2024-08", "2024-09"))]
    return dict(触发=trig, 虚值=f"{otm*100:.0f}%", 退出=mode, 笔数=len(tr),
                胜率=f"{(tr.pnl > 0).mean()*100:.0f}%", 总盈亏=f"{tr.pnl.sum():+,.0f}",
                剔24_08_09=f"{ex.pnl.sum():+,.0f}", 平均持有=f"{tr.held.mean():.0f}天",
                最大亏损=f"{tr.pnl.min():+,.0f}", 最大倍数=f"{tr.mult_ret.max():.1f}x", 期末=f"{eq:,.0f}")


def main():
    for code, col, oc, start in TARGETS:
        ctx = build_ctx(code, col, oc, start)
        print(f"\n================ {code}（数据至 2026-12-11）================")
        print("\n【一】指数底部埋伏：60–100 天期，每次 5% 权利金，长线持有")
        rows = []
        for trig in ("orig_low", "deep_panic"):
            for otm in (0.03, 0.05, 0.08, 0.10):
                for lbl, kw in [("拿到期前15天", dict(hold_days=None)), ("翻2倍回落30%止盈", dict(hold_days=None, trail=(2.0, 0.30)))]:
                    eq, tr = run_bt(ctx, trig, otm, 60, 100, **kw)
                    rows.append(fmt_row(trig, otm, lbl, eq, tr))
        print(pd.DataFrame(rows).drop(columns=["退出"]).assign(退出=[r["退出"] for r in rows]).to_string(index=False))

        print("\n【二】大跌博弈反弹：持有 1–3 天，每次 5% 权利金")
        rows = []
        for trig in ("drop5_6", "capitulation", "panic12", "streak3"):
            for dte_lo, dte_hi in ((60, 100), (15, 45)):
                for otm in (0.0, 0.03, 0.05, 0.08):
                    for hd in (1, 2, 3):
                        eq, tr = run_bt(ctx, trig, otm, dte_lo, dte_hi, hold_days=hd)
                        r = fmt_row(trig, otm, f"{hd}天", eq, tr)
                        r["合约天数"] = f"{dte_lo}-{dte_hi}天"
                        rows.append(r)
        df = pd.DataFrame(rows)
        cols = ["触发", "合约天数", "虚值", "退出", "笔数", "胜率", "总盈亏", "剔24_08_09", "最大亏损", "最大倍数", "期末"]
        print(df[cols].to_string(index=False))


if __name__ == "__main__":
    main()
