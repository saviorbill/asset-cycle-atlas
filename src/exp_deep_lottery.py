# -*- coding: utf-8 -*-
"""深度虚值彩票策略：每次极小权利金（0.5%~2%），博单次 50~100 倍爆发

结构：
  合约：90–240 天期（3~8 个月），5%~30% 虚值 Call，单价便宜、可买几十手
  仓位：每次权利金 = 当时权益的 0.5% / 1% / 2%（50 万即 2,500 / 5,000 / 10,000 元）
  退出：① to_expiry —— 一直拿到剩余期限 ≤15 天（或数据结束），不止盈；
        ② trail30   —— 持仓期间自最高结算价回落 30% 止盈，或剩余期限 ≤15 天平仓
  入场：次日直接买，同一时刻最多 1 笔；对照组 monthly 为每 20 个交易日固定买一次
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from exp_two_regimes import build_ctx, EQ0  # noqa: E402

TARGETS = [
    ("MO", "中证1000", "OP000852.SH", "2022-07-22"),
    ("IO", "沪深300", "OP000300.SH", "2019-12-23"),
]


def trigger_mask(f, trig):
    if trig == "orig_low":
        return (f.pct250 <= 0.05) & (f.r20 <= -0.05)
    if trig == "deep_dd":
        return (f.dd250 <= -0.25) & (f.r20 <= -0.05)
    if trig == "panic10":
        return f.r20 <= -0.10
    raise ValueError(trig)


def pick_deep_call(day, S, otm_pct, dte_lo=90, dte_hi=240):
    g = day[day.call_put == "C"].assign(dte=(day.mat - day.dt).dt.days)
    near = g[(g.dte >= dte_lo) & (g.dte <= dte_hi)]
    if near.empty:
        return None
    mat = near.sort_values("dte").mat.iloc[0]
    sub = near[near.mat == mat]
    row = min(sub.itertuples(), key=lambda r: abs(r.K - S * (1.0 + otm_pct)))
    if row.px <= 0 or row.K / S - 1.0 < 0.01:
        return None
    return dict(mat=mat, K=float(row.K), px=float(row.px), mult=float(row.mult),
                dte=int((mat - day.dt.iloc[0]).days), actual_otm=float(row.K / S - 1.0))


def max_losing_streak(pnls):
    mx = cur = 0
    for x in pnls:
        cur = cur + 1 if x <= 0 else 0
        mx = max(mx, cur)
    return mx


def run_lottery(ctx, trig, otm_pct, budget_pct, exit_mode):
    S, by_day, feat = ctx["S"], ctx["by_day"], ctx["feat"]
    fire_s = trigger_mask(feat, trig) if trig != "monthly" else None
    cal = [d for d in feat.index if d in by_day and d >= ctx["start"]]
    eq = cash = EQ0
    pos = pend = None
    trades = []
    total_premium = 0.0
    since_last = 0
    for i, d in enumerate(cal):
        day = by_day[d]
        S1 = float(S.asof(d))
        if pos is not None:
            sub = day[(day.call_put == "C") & (day.mat == pos["mat"]) & (day.K == pos["K"])]
            if len(sub):
                pos["last_px"] = float(sub.px.iloc[0])
                pos["peak_px"] = max(pos["peak_px"], pos["last_px"])
            pos["held"] += 1
            dte = (pos["mat"] - d).days
            trail_hit = exit_mode == "trail30" and pos["peak_px"] >= pos["entry_px"] * 3.0 and \
                        pos["last_px"] <= pos["peak_px"] * 0.70
            if dte <= 15 or trail_hit or i == len(cal) - 1:
                proceeds = pos["lots"] * pos["mult"] * pos["last_px"] - pos["lots"] * (2.0 + 0.0002 * pos["entry_px"] * pos["mult"])
                pnl = proceeds - pos["cost"]
                cash += proceeds
                eq = cash
                pos["pnl"] = pnl
                pos["mult_ret"] = pos["last_px"] / pos["entry_px"]
                pos["reason"] = "trail" if trail_hit else "exp"
                trades.append(pos)
                pos = None
        if pos is None and pend is not None:
            leg = pick_deep_call(day, S1, otm_pct)
            if leg:
                unit = leg["px"] * leg["mult"] + 2.0 + 0.0002 * leg["px"] * leg["mult"]
                lots = int(np.floor(budget_pct * eq / unit))
                if 1 <= lots <= 300:
                    cost = lots * unit
                    cash -= cost
                    total_premium += cost
                    pos = dict(open_d=d, mat=leg["mat"], K=leg["K"], actual_otm=leg["actual_otm"],
                               lots=lots, mult=leg["mult"], entry_px=leg["px"], last_px=leg["px"],
                               peak_px=leg["px"], cost=cost, held=0, S_entry=S1)
            pend = None
        if pos is None and pend is None and i + 1 < len(cal):
            if trig == "monthly":
                since_last += 1
                if since_last >= 20:
                    pend = dict(sig_d=d)
                    since_last = 0
            elif bool(fire_s.loc[d]):
                pend = dict(sig_d=d)
    tr = pd.DataFrame(trades)
    return eq, tr, total_premium


def summarize(ctx, trig, otm, bud, mode):
    eq, tr, prem = run_lottery(ctx, trig, otm, bud, mode)
    if tr.empty:
        return dict(触发=trig, 虚值=f"{otm*100:.0f}%", 仓位=f"{bud*100:.1f}%", 退出=mode, 笔数=0)
    ex = tr[~tr.open_d.dt.strftime("%Y-%m-%d").str.startswith(("2024-08", "2024-09"))]
    top1 = tr.pnl.max()
    top3 = tr.nlargest(min(3, len(tr)), "pnl").pnl.sum()
    return dict(
        触发=trig, 虚值=f"{otm*100:.0f}%", 仓位=f"{bud*100:.1f}%", 退出=mode,
        笔数=len(tr), 胜率=f"{(tr.pnl > 0).mean()*100:.0f}%",
        总投入=f"{prem:,.0f}", 净盈亏=f"{tr.pnl.sum():+,.0f}",
        剔24_08_09=f"{ex.pnl.sum():+,.0f}",
        最大倍数=f"{tr.mult_ret.max():.0f}x",
        头3笔盈利占比=f"{top3/tr.loc[tr.pnl>0,'pnl'].sum()*100:.0f}%" if (tr.pnl > 0).any() else "-",
        最大连亏=max_losing_streak(tr.pnl.tolist()),
        期末=f"{eq:,.0f}",
    )


def main():
    for code, col, oc, start in TARGETS:
        ctx = build_ctx(code, col, oc, start)
        print(f"\n================ {code} 深度虚值彩票（本金 50 万）================")
        rows = []
        for bud in (0.005, 0.01):
            for trig in ("orig_low", "deep_dd", "panic10", "monthly"):
                for otm in (0.05, 0.10, 0.15, 0.20, 0.25, 0.30):
                    for mode in ("trail30", "to_expiry"):
                        rows.append(summarize(ctx, trig, otm, bud, mode))
        df = pd.DataFrame(rows)
        for bud in ("0.5%", "1.0%"):
            print(f"\n--- 每次权利金 {bud} ---")
            print(df[df.仓位 == bud].drop(columns=["仓位"]).to_string(index=False))


if __name__ == "__main__":
    main()
