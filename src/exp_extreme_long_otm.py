# -*- coding: utf-8 -*-
"""极端位置单腿裸买虚值期权（对比垂直价差版）

底部：52周分位<25% & 13周跌>5% & 隐波溢价分位>85% & 偏度分位>75% → 买 3% 虚值 Call（DTE 25–60天）
高位：52周分位>80% & 隐波分位<30% & IV−RV<3% → 买 3% 虚值 Put（DTE 25–60天）
仓位：单笔权利金风险 ≤ 0.5% 权益；止盈 2 倍权利金，止损 0.4 倍权利金，DTE≤7 天平仓。
"""
import glob
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR  # noqa: E402
from exp_extreme_index_options import load_underlying, daily_features, TARGETS  # noqa: E402


def main():
    etf = pd.read_csv(os.path.join(DATA_DIR, "alt_etf_daily.csv"))
    etf["dt"] = pd.to_datetime(etf.trade_date.astype(str))
    eq0 = 1_000_000.0
    trades, daily_pnl = [], {}
    for name, etf_code, opt_code in TARGETS:
        g = etf[etf.ts_code == etf_code].drop_duplicates("dt").sort_values("dt")
        S_ser = pd.to_numeric(g.close, errors="coerce")
        S_ser.index = g.dt
        ch = load_underlying(opt_code)
        feat = daily_features(S_ser, ch)
        by_day = {dt: day for dt, day in ch.groupby("dt")}
        eq = eq0 / 3.0
        prev_eq = eq
        pos = None
        start_d = max(pd.Timestamp("2016-12-01"), feat.dropna(subset=["iv_pct"]).index.min())
        cal = [d for d in feat.index if d >= start_d and d in by_day]
        for i, d in enumerate(cal):
            day = by_day[d]
            S = float(S_ser.asof(d))
            if pos is not None:
                sub = day[(day.call_put == pos["cp"]) & (day.mat == pos["mat"]) & (day.K == pos["K"])]
                if len(sub):
                    px = float(sub.px.iloc[0])
                    eq += pos["lots"] * pos["mult"] * (px - pos["prev_px"])
                    pos["prev_px"] = px
                    pos["last_px"] = px
                dte = (pos["mat"] - d).days
                tp = pos["last_px"] >= pos["entry_px"] * 2.0
                sl = pos["last_px"] <= pos["entry_px"] * 0.4
                if dte <= 7 or tp or sl or i == len(cal) - 1:
                    eq -= pos["lots"] * 2.0
                    trades.append(dict(target=name, kind=pos["kind"], open=pos["open_d"].strftime("%Y-%m-%d"),
                                       close=d.strftime("%Y-%m-%d"), lots=pos["lots"],
                                       pnl=round(eq - pos["eq_start"], 0),
                                       ret=round((eq / pos["eq_start"] - 1) * 100, 2),
                                       reason="止盈" if tp else ("止损" if sl else "到期")))
                    pos = None
            daily_pnl[d] = daily_pnl.get(d, 0.0) + (eq - prev_eq)
            prev_eq = eq
            if pos is None and d in feat.index:
                f = feat.loc[d]
                if np.isfinite(f.iv_pct) and np.isfinite(f.vrp_pct):
                    cp = K = None
                    kind = None
                    if f.pct_1y < 0.25 and f.r13 < -0.05 and f.vrp_pct > 0.85 and f.skew_pct > 0.75:
                        cp, K, kind = "C", S * 1.03, "bottom_call"
                    elif f.pct_1y > 0.80 and f.iv_pct < 0.30 and f.vrp < 0.03:
                        cp, K, kind = "P", S * 0.97, "top_put"
                    if cp:
                        sub = day[(day.call_put == cp) & (day.dte if "dte" in day else (day.mat - d).dt.days >= 25)]
                        sub = day[(day.call_put == cp) & ((day.mat - d).dt.days >= 25) & ((day.mat - d).dt.days <= 60)]
                        if len(sub):
                            mat = sub.sort_values("mat").mat.iloc[0]
                            row = min(sub[sub.mat == mat].itertuples(), key=lambda r: abs(r.K - K))
                            if row.px > 0:
                                lots = int(np.floor(0.005 * eq / (row.px * row.mult)))
                                if 1 <= lots <= 30:
                                    pos = dict(kind=kind, cp=cp, K=row.K, mat=mat, lots=lots, mult=float(row.mult),
                                               entry_px=row.px, prev_px=row.px, last_px=row.px, open_d=d, eq_start=eq)
                                    eq -= lots * 2.0
    pnl_s = pd.Series(daily_pnl).sort_index()
    nav = (1 + pnl_s / eq0).cumprod()
    yrs = len(pnl_s) / 244.0
    tr = pd.DataFrame(trades)
    print("== 极端位置单腿裸买虚值期权（100 万本金）==")
    print("  年化 %+.2f%% ｜ 夏普 %.2f ｜ 最大回撤 %.2f%% ｜ 期末 %.0f 元" % (
        (nav.iloc[-1] ** (1 / yrs) - 1) * 100, pnl_s.mean() * 244 / (pnl_s.std() * np.sqrt(244)) if pnl_s.std() > 0 else np.nan,
        (nav / nav.cummax() - 1).min() * 100, eq0 * nav.iloc[-1]))
    if len(tr):
        print(tr.groupby(["target", "kind"]).agg(次数=("pnl", "count"), 胜率=("pnl", lambda x: round((x > 0).mean() * 100, 1)),
              总盈亏=("pnl", "sum"), 平均单笔=("pnl", "mean")).round(1).to_string())
        tr["year"] = tr.close.str[:4]
        print("  分年度盈亏:", tr.groupby("year")["pnl"].sum().to_dict())
        print("\n明细：")
        print(tr.to_string(index=False))


if __name__ == "__main__":
    main()
