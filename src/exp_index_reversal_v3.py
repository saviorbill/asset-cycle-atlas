# -*- coding: utf-8 -*-
"""指数极端反转博弈 V3：主做中证1000（MO）+ 上证50（HO），2–3 月期权，权利金 5%

规则：
  极低位：250 日分位 ≤5% 且 20 日跌幅 ≥5% → 次日收阳确认，买 3% 虚值 Call（DTE 60–100 天）
  极高位：250 日分位 ≥95% 且 20 日涨幅 ≥5% → 次日收阴确认，买 3% 虚值 Put（DTE 60–100 天）
退出：固定持有 20 或 30 个交易日收盘平仓（不设止损、不持有到期，DTE≤15 天提前平仓）
仓位：每笔权利金 = 账户权益 5%（100 万 = 5 万/笔；10 万 = 5 千/笔）
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV  # noqa: E402
from exp_extreme_index_options import load_underlying, daily_features  # noqa: E402
from exp_index_reversal_otm import pick_otm  # noqa: E402

INDICES = [("中证1000(MO)", "中证1000", "OP000852.SH"),
           ("上证50(HO)", "上证50", "OP000016.SH")]


def pick_otm_long(day, S, cp):
    g = day.assign(dte=(day.mat - day.dt).dt.days)
    near = g[(g.dte >= 60) & (g.dte <= 100) & (g.call_put == cp)]
    if not len(near):
        return None
    mat = near.sort_values("dte").mat.iloc[0]
    tgt = S * 0.97 if cp == "P" else S * 1.03
    row = min(near[near.mat == mat].itertuples(), key=lambda r: abs(r.K - tgt))
    return dict(mat=mat, K=row.K, cp=cp, px=row.px, mult=float(row.mult)) if row.px > 0 else None


def run(hold_days=20, eq0=1_000_000.0):
    idx = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    eq = eq0
    trades = []
    for name, col, oc in INDICES:
        S_ser = idx[col].dropna()
        ch = load_underlying(oc)
        feat = daily_features(S_ser, ch)
        feat["r20"] = (S_ser / S_ser.shift(20) - 1).reindex(feat.index)
        by_day = {dt: day for dt, day in ch.groupby("dt")}
        start_d = max(pd.Timestamp("2022-07-01"), feat.dropna(subset=["iv_pct"]).index.min())
        cal = [d for d in feat.index if d >= start_d and d in by_day]
        pos, pending = None, None
        for i, d in enumerate(cal):
            day = by_day[d]
            S1 = float(S_ser.asof(d))
            S_prev = float(S_ser.asof(cal[i - 1])) if i > 0 else S1
            if pos is not None:
                sub = day[(day.call_put == pos["cp"]) & (day.mat == pos["mat"]) & (day.K == pos["K"])]
                if len(sub):
                    pos["last_px"] = float(sub.px.iloc[0])
                pos["held"] += 1
                dte = (pos["mat"] - d).days
                if pos["held"] >= hold_days or dte <= 15 or i == len(cal) - 1:
                    proceeds = pos["lots"] * pos["mult"] * pos["last_px"] - pos["lots"] * (2.0 + 0.0002 * pos["entry_px"] * pos["mult"])
                    pnl = proceeds - pos["cost"]
                    eq += pnl
                    trades.append(dict(target=name, kind=pos["kind"], open=pos["open_d"].strftime("%Y-%m-%d"),
                                       close=d.strftime("%Y-%m-%d"), held=pos["held"], lots=pos["lots"],
                                       pnl=round(pnl, 0), mult_ret=round(pos["last_px"] / pos["entry_px"], 2)))
                    pos = None
            if pos is None and pending is not None:
                ok = (S1 > S_prev) if pending["kind"] == "bottom_call" else (S1 < S_prev)
                if ok:
                    leg = pick_otm_long(day, S1, pending["cp"])
                    if leg:
                        lots = int(np.floor(0.05 * eq / (leg["px"] * leg["mult"])))
                        if 1 <= lots <= 100:
                            cost = lots * (leg["px"] * leg["mult"] + 2.0 + 0.0002 * leg["px"] * leg["mult"])
                            pos = dict(kind=pending["kind"], cp=pending["cp"], mat=leg["mat"], K=leg["K"], lots=lots,
                                       mult=leg["mult"], entry_px=leg["px"], last_px=leg["px"], cost=cost, open_d=d, held=0)
                pending = None
            if pos is None and pending is None and d in feat.index and i + 1 < len(cal):
                f = feat.loc[d]
                if f.pct_1y >= 0.95 and f.r20 >= 0.05:
                    pending = dict(kind="top_put", cp="P")
                elif f.pct_1y <= 0.05 and f.r20 <= -0.05:
                    pending = dict(kind="bottom_call", cp="C")
    return eq, pd.DataFrame(trades)


def main():
    for hd in (20, 30):
        for cap in (1_000_000.0, 100_000.0):
            eq, tr = run(hd, cap)
            print("\n== 持有 %d 日 · 本金 %.0f 万（每笔权利金 5%%）==" % (hd, cap / 10000))
            print("  期末 %.0f 元（%+.2f%%），交易 %d 笔" % (eq, (eq / cap - 1) * 100, len(tr)))
            if len(tr):
                ex924 = tr[~tr.open.str.startswith("2024-09")]
                print("  剔除 2024-09 行情后盈亏：%+.0f 元" % ex924.pnl.sum())
                print(tr.groupby(["target", "kind"]).agg(
                    次数=("pnl", "count"), 胜率=("pnl", lambda x: round((x > 0).mean() * 100, 1)),
                    总盈亏=("pnl", "sum"), 平均单笔=("pnl", "mean"), 最大倍数=("mult_ret", "max")).round(2).to_string())
                if cap == 1_000_000.0:
                    print("  明细：")
                    print(tr.to_string(index=False))


if __name__ == "__main__":
    main()
