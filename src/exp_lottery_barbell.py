# -*- coding: utf-8 -*-
"""极低位/连续大跌后买 Call 博反弹：期限组合与连续下跌触发对比

统一口径：
  标的：中证1000（MO）、上证50（HO），仅买 3% 虚值 Call，不做 Put，不做沪深300
  账户：本金 50 万，逐日合并记账；每次信号总权利金 = 当时权益 5%
  确认：触发后 5 个交易日内收盘站上 10 日均线买入，未确认则作废
  退出：持有满 20 个交易日或剩余期限 ≤15 天，收盘结算价平仓；不设止损、不持有到期
  期限组合：
    - long   ：全部 5% 配置 60–100 天期
    - short  ：全部 5% 配置 15–45 天期
    - barbell：2.5% 配置 60–100 天期 + 2.5% 配置 15–45 天期
  触发规则：
    - bottom      ：250 日价格分位 ≤5% 且 20 日跌幅 ≥5%（原规则）
    - streak3     ：连续 ≥3 日下跌且 3 日累计跌幅 ≤−4%（连续大跌博反弹）
    - streak3_low ：连续 ≥3 日下跌且 3 日累计跌幅 ≤−4% 且 250 日分位 ≤20%
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV  # noqa: E402
from exp_extreme_index_options import load_underlying  # noqa: E402

TARGETS = [("MO", "中证1000", "OP000852.SH"), ("HO", "上证50", "OP000016.SH")]
DTE_PLANS = {
    "long_60_100": [(60, 100, 1.0)],
    "short_15_45": [(15, 45, 1.0)],
    "barbell_60_100_15_45": [(60, 100, 0.5), (15, 45, 0.5)],
}
EQ0 = 500_000.0
HOLD_DAYS = 20
MIN_DTE_EXIT = 15


def pick_otm_call(day, S, dte_lo, dte_hi):
    g = day[(day.call_put == "C")].assign(dte=(day.mat - day.dt).dt.days)
    near = g[(g.dte >= dte_lo) & (g.dte <= dte_hi)]
    if near.empty:
        return None
    mat = near.sort_values("dte").mat.iloc[0]
    sub = near[near.mat == mat]
    row = min(sub.itertuples(), key=lambda r: abs(r.K - S * 1.03))
    if row.px <= 0:
        return None
    return dict(mat=mat, K=float(row.K), px=float(row.px), mult=float(row.mult), dte=int((mat - day.dt.iloc[0]).days))


def build_contexts():
    idx = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    ctxs = []
    for code, col, opt_code in TARGETS:
        S = idx[col].dropna()
        ch = load_underlying(opt_code)
        by_day = {dt: day for dt, day in ch.groupby("dt")}
        feat = pd.DataFrame(index=S.index)
        feat["pct_1y"] = S.rolling(250, min_periods=120).rank(pct=True)
        feat["r20"] = S / S.shift(20) - 1.0
        feat["r3"] = S / S.shift(3) - 1.0
        feat["ma10"] = S.rolling(10).mean()
        feat["down_streak"] = (S < S.shift(1)).astype(int).groupby((S >= S.shift(1)).cumsum()).cumsum()
        ctxs.append(dict(code=code, S=S, by_day=by_day, feat=feat))
    return ctxs


def run(ctxs, dte_plan, trigger, min_dte_exit=MIN_DTE_EXIT, fixed_budget=False):
    all_days = sorted(set().union(*[set(c["by_day"].keys()) for c in ctxs]))
    all_days = [d for d in all_days if d >= pd.Timestamp("2022-07-22")]
    eq = EQ0
    cash = EQ0
    positions = []
    pendings = {}
    trades = []
    eq_curve = []

    def close_pos(p, d, px):
        nonlocal cash
        proceeds = p["lots"] * p["mult"] * px - p["lots"] * (2.0 + 0.0002 * p["entry_px"] * p["mult"])
        cash += proceeds
        pnl = proceeds - p["cost"]
        p["pnl"] = pnl
        p["mult_ret"] = px / p["entry_px"]
        p["close"] = d
        trades.append(p)

    for i, d in enumerate(all_days):
        for p in list(positions):
            ctx = next(c for c in ctxs if c["code"] == p["target"])
            day = ctx["by_day"].get(d)
            if day is not None:
                sub = day[(day.call_put == "C") & (day.mat == p["mat"]) & (day.K == p["K"])]
                if len(sub):
                    p["last_px"] = float(sub.px.iloc[0])
                    p["last_qd"] = d
            p["held"] += 1
            if p["held"] >= HOLD_DAYS or (p["mat"] - d).days <= min_dte_exit or i == len(all_days) - 1:
                close_pos(p, p["last_qd"], p["last_px"])
                positions.remove(p)

        for ctx in ctxs:
            day = ctx["by_day"].get(d)
            if day is None or d not in ctx["feat"].index:
                continue
            S1 = float(ctx["S"].asof(d))
            f = ctx["feat"].loc[d]
            code = ctx["code"]
            key = (code,)
            has_open = any(p["target"] == code for p in positions)
            pend = pendings.get(key)
            if has_open:
                pendings.pop(key, None)
                continue
            if pend is not None:
                pend["wait"] += 1
                if S1 > float(f.ma10):
                    legs = []
                    for dte_lo, dte_hi, share in DTE_PLANS[dte_plan]:
                        leg = pick_otm_call(day, S1, dte_lo, dte_hi)
                        if leg is None:
                            continue
                        budget = 0.05 * share * (EQ0 if fixed_budget else eq)
                        lots = int(np.floor(budget / (leg["px"] * leg["mult"] + 2.0 + 0.0002 * leg["px"] * leg["mult"])))
                        if 1 <= lots <= 50:
                            cost = lots * (leg["px"] * leg["mult"] + 2.0 + 0.0002 * leg["px"] * leg["mult"])
                            if cash >= cost:
                                legs.append((leg, lots, cost))
                    for leg, lots, cost in legs:
                        cash -= cost
                        positions.append(dict(
                            target=code, trigger=trigger, bucket=f"{leg['dte']}d",
                            open=d, open_d=d.strftime("%Y-%m-%d"), mat=leg["mat"], K=leg["K"],
                            lots=lots, mult=leg["mult"], entry_px=leg["px"], last_px=leg["px"], last_qd=d,
                            cost=cost, held=0, S_entry=S1, pct_1y=f.pct_1y, r20=f.r20, r3=f.r3,
                        ))
                    pendings.pop(key, None)
                elif pend["wait"] >= 5:
                    pendings.pop(key, None)
                continue
            if i + 1 >= len(all_days):
                continue
            if trigger == "bottom":
                fire = f.pct_1y <= 0.05 and f.r20 <= -0.05
            elif trigger == "streak3":
                fire = f.down_streak >= 3 and f.r3 <= -0.04
            elif trigger == "streak3_low":
                fire = f.down_streak >= 3 and f.r3 <= -0.04 and f.pct_1y <= 0.20
            else:
                raise ValueError(trigger)
            if fire:
                pendings[key] = dict(wait=0, sig_d=d)

        mtm = 0.0
        for p in positions:
            mtm += p["lots"] * p["mult"] * p["last_px"] - p["lots"] * 2.0
        eq = cash + mtm
        eq_curve.append((d, eq))

    tr = pd.DataFrame(trades)
    curve = pd.Series(dict(eq_curve)).sort_index()
    return curve.iloc[-1], tr, curve


def summarize(label, eq, tr, curve):
    ex924 = tr[~tr.open_d.str.startswith(("2024-08", "2024-09"))] if len(tr) else tr
    win = (tr.pnl > 0).mean() * 100 if len(tr) else 0.0
    mdd = (curve / curve.cummax() - 1.0).min() * 100
    print(f"\n== {label} ==")
    print(f"  期末 {eq:,.0f} 元（{(eq/EQ0-1)*100:+.2f}%）｜ 成交 {len(tr)} 笔（{len(set(tr.open_d))} 次信号）｜ 胜率 {win:.1f}% ｜ 最大回撤 {mdd:.1f}%")
    print(f"  剔除 2024-08/09 开仓后盈亏 {ex924.pnl.sum():+,.0f} 元 ｜ 2024-08/09 开仓盈亏 {tr.loc[~tr.index.isin(ex924.index), 'pnl'].sum():+,.0f} 元")
    if len(tr):
        print(tr.groupby("target").agg(
            笔数=("pnl", "count"), 胜率=("pnl", lambda x: f"{(x > 0).mean()*100:.1f}%"),
            总盈亏=("pnl", "sum"), 平均盈亏=("pnl", "mean"), 最大倍数=("mult_ret", "max")).round(2).to_string())
        print("  分年度盈亏：", tr.groupby(tr.open_d.str[:4]).pnl.sum().to_dict())
        print(tr[["target", "open_d", "close", "held", "lots", "entry_px", "K", "cost", "pnl", "mult_ret"]].to_string(index=False))


def main():
    ctxs = build_contexts()
    for trig in ("bottom", "streak3", "streak3_low"):
        for plan in ("long_60_100", "barbell_60_100_15_45", "short_15_45"):
            eq, tr, curve = run(ctxs, plan, trig)
            summarize(f"触发={trig} · 期限={plan}（DTE≤15 退出）", eq, tr, curve)
    for plan in ("long_60_100", "barbell_60_100_15_45", "short_15_45"):
        for min_dte in (15, 3):
            eq, tr, curve = run(ctxs, plan, "bottom", min_dte_exit=min_dte, fixed_budget=True)
            summarize(f"触发=bottom · 期限={plan}（固定 50 万本金不复利，DTE≤{min_dte} 退出）", eq, tr, curve)


if __name__ == "__main__":
    main()
