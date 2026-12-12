# -*- coding: utf-8 -*-
"""双场景股指期权回测：极端位置高虚值彩票 vs 连续大跌低虚值反弹

账户：50 万本金，每笔权利金目标 5%（2.5 万；若单手超 5% 但 ≤8% 允许买 1 手，否则跳过）
合约：60–100 天期 Call，标的为中证1000（MO，2022-07 起）与沪深300（IO，2019-12 起）
退出：持有满 N 个交易日或剩余期限 ≤15 天，结算价平仓；不设止损、不持有到期
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV  # noqa: E402
from exp_extreme_index_options import load_underlying  # noqa: E402

EQ0 = 500_000.0
BUDGET_PCT = 0.05
MAX_SINGLE_PCT = 0.08
MIN_DTE_EXIT = 15

TARGETS = [
    ("MO", "中证1000", "OP000852.SH", "2022-07-22"),
    ("IO", "沪深300", "OP000300.SH", "2019-12-23"),
]


def pick_call(day, S, otm_pct, dte_lo=60, dte_hi=100):
    g = day[day.call_put == "C"].assign(dte=(day.mat - day.dt).dt.days)
    near = g[(g.dte >= dte_lo) & (g.dte <= dte_hi)]
    if near.empty:
        return None
    mat = near.sort_values("dte").mat.iloc[0]
    sub = near[near.mat == mat]
    row = min(sub.itertuples(), key=lambda r: abs(r.K - S * (1.0 + otm_pct)))
    if row.px <= 0:
        return None
    return dict(mat=mat, K=float(row.K), px=float(row.px), mult=float(row.mult))


def build_ctx(code, col, oc, start):
    idx = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    S = idx[col].dropna()
    S = S[S > 0]
    ch = load_underlying(oc)
    by_day = {dt: day for dt, day in ch.groupby("dt")}
    f = pd.DataFrame(index=S.index)
    f["pct250"] = S.rolling(250, min_periods=120).rank(pct=True)
    f["dd250"] = S / S.rolling(250, min_periods=120).max() - 1.0
    f["r3"] = S / S.shift(3) - 1.0
    f["r5"] = S / S.shift(5) - 1.0
    f["r20"] = S / S.shift(20) - 1.0
    f["ma10"] = S.rolling(10).mean()
    f["down_streak"] = (S < S.shift(1)).astype(int).groupby((S >= S.shift(1)).cumsum()).cumsum()
    return dict(code=code, S=S, by_day=by_day, feat=f, start=pd.Timestamp(start))


def trigger_mask(f, trig):
    if trig == "orig_low":       # 原规则：250日分位≤5% 且 20日跌≥5%
        return (f.pct250 <= 0.05) & (f.r20 <= -0.05)
    if trig == "low_dd15":       # 极低位 + 较高点回撤≥15%
        return (f.pct250 <= 0.05) & (f.dd250 <= -0.15) & (f.r20 <= -0.03)
    if trig == "deep_dd25":      # 深度回撤≥25% 且近20日仍跌≥3%
        return (f.dd250 <= -0.25) & (f.r20 <= -0.03)
    if trig == "panic_low":      # 低位 + 20日急跌≥12%
        return (f.pct250 <= 0.20) & (f.r20 <= -0.12)
    if trig == "streak3":        # 连跌≥3天且3日跌≥4%
        return (f.down_streak >= 3) & (f.r3 <= -0.04)
    if trig == "drop5_6":        # 5日急跌≥6%
        return f.r5 <= -0.06
    if trig == "panic8":         # 20日急跌≥8%
        return f.r20 <= -0.08
    if trig == "panic12":        # 20日急跌≥12%
        return f.r20 <= -0.12
    raise ValueError(trig)


def run_one(ctx, trig, otm_pct, hold_days, mode="next_day"):
    S, by_day, feat = ctx["S"], ctx["by_day"], ctx["feat"]
    fire_s = trigger_mask(feat, trig)
    cal = [d for d in feat.index if d in by_day and d >= ctx["start"]]
    eq = cash = EQ0
    pos = pend = None
    trades = []
    skipped_budget = 0
    for i, d in enumerate(cal):
        day = by_day[d]
        S1 = float(S.asof(d))
        f = feat.loc[d]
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
            pend["wait"] += 1
            if mode == "next_day" or S1 > float(f.ma10):
                leg = pick_call(day, S1, otm_pct)
                if leg:
                    unit = leg["px"] * leg["mult"] + 2.0 + 0.0002 * leg["px"] * leg["mult"]
                    lots = int(np.floor(BUDGET_PCT * eq / unit))
                    if lots < 1 and unit <= MAX_SINGLE_PCT * eq:
                        lots = 1
                    if 1 <= lots <= 80 and unit * lots <= MAX_SINGLE_PCT * eq:
                        cost = lots * unit
                        cash -= cost
                        pos = dict(open_d=d, sig_d=pend["sig_d"], mat=leg["mat"], K=leg["K"], lots=lots,
                                   mult=leg["mult"], entry_px=leg["px"], last_px=leg["px"], cost=cost,
                                   held=0, S_entry=S1)
                    else:
                        skipped_budget += 1
                pend = None
            elif pend["wait"] >= 5:
                pend = None
        if pos is None and pend is None and i + 1 < len(cal) and bool(fire_s.loc[d]):
            pend = dict(wait=0, sig_d=d)
    tr = pd.DataFrame(trades)
    return eq, tr, skipped_budget


def report_rows(ctx, scen, combos, mode="next_day"):
    rows = []
    for trig, otm, hd in combos:
        eq, tr, skip = run_one(ctx, trig, otm, hd, mode)
        if tr.empty:
            rows.append(dict(场景=scen, 触发=trig, 虚值=f"{otm*100:.0f}%", 持有=hd, 笔数=0, 跳过=skip))
            continue
        ex = tr[~tr.open_d.dt.strftime("%Y-%m-%d").str.startswith(("2024-08", "2024-09"))]
        win_amt = tr.loc[tr.pnl > 0, "pnl"].sum()
        loss_amt = abs(tr.loc[tr.pnl <= 0, "pnl"].sum())
        rows.append(dict(
            场景=scen, 触发=trig, 虚值=f"{otm*100:.0f}%", 持有=hd, 笔数=len(tr), 跳过=skip,
            胜率=f"{(tr.pnl > 0).mean()*100:.0f}%",
            总盈亏=f"{tr.pnl.sum():+,.0f}",
            剔24_08_09=f"{ex.pnl.sum():+,.0f}",
            盈亏比=f"{win_amt/loss_amt:.2f}" if loss_amt > 0 else "∞",
            最大倍数=f"{tr.mult_ret.max():.1f}x",
            期末=f"{eq:,.0f}",
        ))
    return rows


def main():
    ctxs = {c[0]: build_ctx(*c) for c in TARGETS}
    for code in ("MO", "IO"):
        ctx = ctxs[code]
        print(f"\n==================== 标的：{code}（{ctx['S'].index[0].date()} 起，期权 {ctx['start'].date()} 起）====================")
        c1 = [(t, o, h) for t in ("orig_low", "low_dd15", "deep_dd25", "panic_low") for o in (0.03, 0.05, 0.08, 0.10, 0.15) for h in (20, 40)]
        df1 = pd.DataFrame(report_rows(ctx, "高虚值彩票", c1, "next_day"))
        print("\n【场景一：极端深跌/低位 → 高虚值 Call（次日直接买）】")
        print(df1.to_string(index=False))

        c2 = [(t, o, h) for t in ("streak3", "drop5_6", "panic8", "panic12") for o in (0.0, 0.01, 0.02, 0.03) for h in (10, 20)]
        df2 = pd.DataFrame(report_rows(ctx, "低虚值反弹", c2, "next_day"))
        print("\n【场景二：连续大跌/急跌 → 低虚值 Call（次日直接买）】")
        print(df2.to_string(index=False))

        c2b = [("panic8", 0.0, 20), ("panic8", 0.02, 20), ("panic12", 0.0, 20), ("panic12", 0.02, 20), ("streak3", 0.01, 10)]
        df2b = pd.DataFrame(report_rows(ctx, "低虚值-10日线", c2b, "ma10"))
        print("\n【场景二补充：10 日线右侧确认】")
        print(df2b.to_string(index=False))


if __name__ == "__main__":
    main()
