# -*- coding: utf-8 -*-
"""彩票策略定稿回测：仅中证1000（MO）+ 上证50（HO）极低位买 Call

规则：
  触发：250 日价格分位 ≤5% 且近 20 日跌幅 ≥5%
  确认：A. 次日收阳即买；B. 5 个交易日内收盘站上 10 日均线再买（右侧确认）
  合约：60–100 天期、3% 虚值 Call；固定持有 20 个交易日收盘平仓（DTE≤15 天提前平仓）
  仓位：本金 50 万，每笔权利金 = 权益 5%；不设止损、不持有到期、不做买 Put
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV  # noqa: E402
from exp_extreme_index_options import load_underlying, daily_features  # noqa: E402
from exp_index_reversal_v3 import pick_otm_long  # noqa: E402

TARGETS = [("中证1000(MO)", "中证1000", "OP000852.SH"), ("上证50(HO)", "上证50", "OP000016.SH")]


def run(confirm_mode="ma10", eq0=500_000.0):
    idx = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    eq = eq0
    trades = []
    for name, col, oc in TARGETS:
        S = idx[col].dropna()
        ch = load_underlying(oc)
        feat = daily_features(S, ch)
        feat["r20"] = (S / S.shift(20) - 1).reindex(feat.index)
        ma10 = S.rolling(10).mean()
        by_day = {dt: day for dt, day in ch.groupby("dt")}
        start_d = max(pd.Timestamp("2022-07-01"), feat.dropna(subset=["iv_pct"]).index.min())
        cal = [d for d in feat.index if d >= start_d and d in by_day]
        pos, pend = None, None
        for i, d in enumerate(cal):
            day = by_day[d]
            S1 = float(S.asof(d))
            S_prev = float(S.asof(cal[i - 1])) if i > 0 else S1
            if pos is not None:
                sub = day[(day.call_put == "C") & (day.mat == pos["mat"]) & (day.K == pos["K"])]
                if len(sub):
                    pos["last_px"] = float(sub.px.iloc[0])
                pos["held"] += 1
                if pos["held"] >= 20 or (pos["mat"] - d).days <= 15 or i == len(cal) - 1:
                    proceeds = pos["lots"] * pos["mult"] * pos["last_px"] - pos["lots"] * (2.0 + 0.0002 * pos["entry_px"] * pos["mult"])
                    pnl = proceeds - pos["cost"]
                    eq += pnl
                    trades.append(dict(target=name, open=pos["open_d"].strftime("%Y-%m-%d"),
                                       close=d.strftime("%Y-%m-%d"), held=pos["held"], lots=pos["lots"],
                                       cost=round(pos["cost"], 0), pnl=round(pnl, 0),
                                       mult_ret=round(pos["last_px"] / pos["entry_px"], 2)))
                    pos = None
            if pos is None and pend is not None:
                pend["wait"] += 1
                ok = (S1 > S_prev) if confirm_mode == "next_day" else (S1 > float(ma10.asof(d)))
                if ok:
                    leg = pick_otm_long(day, S1, "C")
                    if leg:
                        lots = int(np.floor(0.05 * eq / (leg["px"] * leg["mult"])))
                        if 1 <= lots <= 50:
                            cost = lots * (leg["px"] * leg["mult"] + 2.0 + 0.0002 * leg["px"] * leg["mult"])
                            pos = dict(mat=leg["mat"], K=leg["K"], lots=lots, mult=leg["mult"],
                                       entry_px=leg["px"], last_px=leg["px"], cost=cost, open_d=d, held=0)
                    pend = None
                elif pend["wait"] >= 5:
                    pend = None
            if pos is None and pend is None and d in feat.index and i + 1 < len(cal):
                f = feat.loc[d]
                if f.pct_1y <= 0.05 and f.r20 <= -0.05:
                    pend = dict(wait=0)
    return eq, pd.DataFrame(trades)


def main():
    for mode, lbl in [("next_day", "次日收阳确认"), ("ma10", "5 日内站上 10 日线右侧确认")]:
        eq, tr = run(mode)
        ex = tr[~tr.open.str.startswith(("2024-08", "2024-09"))]
        print("\n== 彩票策略：MO + HO 仅买 Call（50 万本金，每笔 5%%，20 日持有）· %s ==" % lbl)
        print("  期末 %.0f 元（%+.2f%%），交易 %d 笔，剔除 2024-08/09 行情后盈亏 %+.0f 元"
              % (eq, (eq / 500000 - 1) * 100, len(tr), ex.pnl.sum()))
        print(tr.groupby("target").agg(
            次数=("pnl", "count"), 胜率=("pnl", lambda x: round((x > 0).mean() * 100, 1)),
            总盈亏=("pnl", "sum"), 平均单笔=("pnl", "mean"), 最大倍数=("mult_ret", "max")).round(2).to_string())
        print(tr.to_string(index=False))


if __name__ == "__main__":
    main()
