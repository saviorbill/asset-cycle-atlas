# -*- coding: utf-8 -*-
"""三大指数期权极端位置短期反转博弈（纯买方，不设止损，不持有到期）

标的：上证50（HO, OP000016.SH）、沪深300（IO, OP000300.SH）、中证1000（MO, OP000852.SH）
入场（收盘信号，次日结算价成交）：
  极高位：250 日价格分位 ≥ 95% 且近 20 日涨幅 ≥ 5% → 买 3% 虚值 Put（DTE 30–60 天）
  极低位：250 日价格分位 ≤ 5% 且近 20 日跌幅 ≥ 5% → 买 3% 虚值 Call（DTE 30–60 天）
退出：固定持有 5 或 10 个交易日收盘平仓（不设止损、不考虑回撤、绝不持有至到期）
仓位：每次投入权利金 = 账户权益 1%（不加仓，同指数最多 1 笔）；成本 2 元/张 + 0.02% 滑点
"""
import glob
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR, INDEX_CSV  # noqa: E402
from exp_extreme_index_options import load_underlying, daily_features  # noqa: E402

INDICES = [
    ("上证50(HO)", "上证50", "OP000016.SH"),
    ("沪深300(IO)", "沪深300", "OP000300.SH"),
    ("中证1000(MO)", "中证1000", "OP000852.SH"),
]


def pick_otm(day, S, cp):
    g = day.assign(dte=(day.mat - day.dt).dt.days)
    near = g[(g.dte >= 30) & (g.dte <= 60) & (g.call_put == cp)]
    if not len(near):
        return None
    mat = near.sort_values("dte").mat.iloc[0]
    tgt = S * 0.97 if cp == "P" else S * 1.03
    row = min(near[near.mat == mat].itertuples(), key=lambda r: abs(r.K - tgt))
    if row.px <= 0:
        return None
    return dict(mat=mat, K=row.K, cp=cp, px=row.px, mult=float(row.mult))


def run(hold_days=5):
    idx = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    eq0 = 1_000_000.0
    eq = eq0
    trades = []
    for name, col, oc in INDICES:
        S_ser = idx[col].dropna()
        ch = load_underlying(oc)
        feat = daily_features(S_ser, ch)
        feat["r20"] = (S_ser / S_ser.shift(20) - 1).reindex(feat.index)
        by_day = {dt: day for dt, day in ch.groupby("dt")}
        start_d = max(pd.Timestamp("2019-12-01"), feat.dropna(subset=["iv_pct"]).index.min())
        cal = [d for d in feat.index if d >= start_d and d in by_day]
        pos = None
        for i, d in enumerate(cal):
            day = by_day[d]
            if pos is not None:
                sub = day[(day.call_put == pos["cp"]) & (day.mat == pos["mat"]) & (day.K == pos["K"])]
                if len(sub):
                    pos["last_px"] = float(sub.px.iloc[0])
                pos["held"] += 1
                if pos["held"] >= hold_days or i == len(cal) - 1:
                    proceeds = pos["lots"] * pos["mult"] * pos["last_px"] - pos["lots"] * (2.0 + 0.0002 * pos["entry_px"] * pos["mult"])
                    pnl = proceeds - pos["cost"]
                    eq += pnl
                    trades.append(dict(target=name, kind=pos["kind"], open=pos["open_d"].strftime("%Y-%m-%d"),
                                       close=d.strftime("%Y-%m-%d"), held=pos["held"], lots=pos["lots"],
                                       pnl=round(pnl, 0), mult_ret=round(pos["last_px"] / pos["entry_px"], 2)))
                    pos = None
            if pos is None and d in feat.index and i + 1 < len(cal):
                f = feat.loc[d]
                kind = cp = None
                if f.pct_1y >= 0.95 and f.r20 >= 0.05:
                    kind, cp = "top_buy_put", "P"
                elif f.pct_1y <= 0.05 and f.r20 <= -0.05:
                    kind, cp = "bottom_buy_call", "C"
                if cp:
                    nxt_d = cal[i + 1]
                    nxt_day = by_day[nxt_d]
                    S0 = float(S_ser.asof(d))
                    # 次日按次日标的价选行权价、次日结算价成交
                    S1 = float(S_ser.asof(nxt_d))
                    leg = pick_otm(nxt_day, S1, cp)
                    if leg:
                        budget = 10000.0  # 每笔固定 1 万元权利金
                        lots = int(np.floor(budget / (leg["px"] * leg["mult"])))
                        if 1 <= lots <= 50:
                            cost = lots * (leg["px"] * leg["mult"] + 2.0 + 0.0002 * leg["px"] * leg["mult"])
                            pos = dict(kind=kind, cp=cp, mat=leg["mat"], K=leg["K"], lots=lots, mult=leg["mult"],
                                       entry_px=leg["px"], last_px=leg["px"], cost=cost, open_d=nxt_d, held=0)
    tr = pd.DataFrame(trades)
    return eq, tr


def main():
    for hd in (5, 10):
        eq, tr = run(hd)
        print("\n== 三大指数极端位置买虚值期权（固定持有 %d 日，不设止损，本金 100 万）==" % hd)
        print("  期末权益 %.0f 元（累计 %+.2f%%），总交易 %d 笔" % (eq, (eq / 1e6 - 1) * 100, len(tr)))
        if len(tr):
            g = tr.groupby(["target", "kind"]).agg(
                次数=("pnl", "count"), 胜率=("pnl", lambda x: round((x > 0).mean() * 100, 1)),
                总盈亏=("pnl", "sum"), 平均单笔=("pnl", "mean"),
                平均倍数=("mult_ret", "mean"), 最大倍数=("mult_ret", "max")).round(2)
            print(g.to_string())
            print("  全部明细：")
            print(tr.to_string(index=False))


if __name__ == "__main__":
    main()
