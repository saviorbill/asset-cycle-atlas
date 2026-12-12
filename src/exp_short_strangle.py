# -*- coding: utf-8 -*-
"""短线宽跨式博波动（低隐波埋伏，持有 ≤5 个交易日或隐波冲高离场）

入场（收盘信号，次日结算价成交）：
  ATM 隐波历史分位 < 20% 且 20 日已实现波动 < 60 日已实现波动（波动率收敛、期权便宜）
  → 买入 2% 虚值 Call + 2% 虚值 Put（同到期月，DTE 30–60 天）
出场（满足其一即平仓）：
  ① ATM 隐波较入场上升 ≥ 25%（Vega 兑现）
  ② 宽跨式价值 ≥ 1.5 × 入场权利金（止盈 50%）
  ③ 宽跨式价值 ≤ 0.65 × 入场权利金（止损 35%）
  ④ 持有满 5 个交易日，或 DTE ≤ 10 天
风控：单笔权利金 ≤ 0.5% 权益；每标的最多 1 笔；成本 4 元/组 + 每腿 0.0002 滑点。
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


def pick_strangle(day, S):
    g = day.assign(dte=(day.mat - day.dt).dt.days)
    near = g[(g.dte >= 30) & (g.dte <= 60)]
    if not len(near):
        return None
    mat = near.sort_values("dte").mat.iloc[0]
    sub = near[near.mat == mat]
    rc = min(sub[sub.call_put == "C"].itertuples(), key=lambda r: abs(r.K - S * 1.02), default=None)
    rp = min(sub[sub.call_put == "P"].itertuples(), key=lambda r: abs(r.K - S * 0.98), default=None)
    if rc is None or rp is None or rc.px <= 0 or rp.px <= 0:
        return None
    return dict(mat=mat, kc=rc.K, kp=rp.K, mult=float(rc.mult))


def strangle_val(day, sp):
    sub = day[day.mat == sp["mat"]]
    c = sub[(sub.call_put == "C") & (sub.K == sp["kc"])].px
    p = sub[(sub.call_put == "P") & (sub.K == sp["kp"])].px
    if c.empty or p.empty:
        return None
    return float(c.iloc[0] + p.iloc[0])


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
        rv60 = S_ser.pct_change(fill_method=None).rolling(60).std() * np.sqrt(252)
        feat["rv60"] = rv60.reindex(feat.index)
        by_day = {dt: day for dt, day in ch.groupby("dt")}
        eq = eq0 / 3.0
        prev_eq = eq
        pos = None
        start_d = max(pd.Timestamp("2016-12-01"), feat.dropna(subset=["iv_pct"]).index.min())
        cal = [d for d in feat.index if d >= start_d and d in by_day]
        for i, d in enumerate(cal):
            day = by_day[d]
            if pos is not None:
                v = strangle_val(day, pos["sp"])
                if v is not None:
                    eq += pos["lots"] * pos["sp"]["mult"] * (v - pos["prev_v"])
                    pos["prev_v"] = v
                    pos["last_v"] = v
                    pos["days"] += 1
                iv_now = float(feat.loc[d, "iv"]) if d in feat.index else np.nan
                dte = (pos["sp"]["mat"] - d).days
                r_iv = (iv_now / pos["iv0"] - 1) if np.isfinite(iv_now) and pos["iv0"] > 0 else 0.0
                tp = pos["last_v"] >= pos["entry_v"] * 1.5 or r_iv >= 0.25
                sl = pos["last_v"] <= pos["entry_v"] * 0.65
                if tp or sl or pos["days"] >= 5 or dte <= 10 or i == len(cal) - 1:
                    eq -= pos["lots"] * 4.0
                    trades.append(dict(target=name, open=pos["open_d"].strftime("%Y-%m-%d"),
                                       close=d.strftime("%Y-%m-%d"), days=pos["days"], lots=pos["lots"],
                                       pnl=round(eq - pos["eq_start"], 0),
                                       reason="隐波冲高" if r_iv >= 0.25 else ("止盈" if pos["last_v"] >= pos["entry_v"] * 1.5 else ("止损" if sl else "到期离场"))))
                    pos = None
            daily_pnl[d] = daily_pnl.get(d, 0.0) + (eq - prev_eq)
            prev_eq = eq
            if pos is None and d in feat.index:
                f = feat.loc[d]
                if np.isfinite(f.iv_pct) and f.iv_pct < 0.20 and np.isfinite(f.rv60) and f.rv20 < f.rv60:
                    sp = pick_strangle(day, float(S_ser.asof(d)))
                    if sp:
                        v0 = strangle_val(day, sp)
                        if v0 and v0 > 0:
                            lots = int(np.floor(0.005 * eq / (v0 * sp["mult"])))
                            if 1 <= lots <= 30:
                                pos = dict(sp=sp, lots=lots, entry_v=v0, prev_v=v0, last_v=v0,
                                           iv0=float(f.iv), open_d=d, days=0, eq_start=eq)
                                eq -= lots * 4.0
    pnl_s = pd.Series(daily_pnl).sort_index()
    nav = (1 + pnl_s / eq0).cumprod()
    yrs = len(pnl_s) / 244.0
    tr = pd.DataFrame(trades)
    print("== 短线宽跨式博波动（低隐波埋伏，≤5 日离场，100 万本金）==")
    print("  年化 %+.2f%% ｜ 夏普 %.2f ｜ 最大回撤 %.2f%% ｜ 期末 %.0f 元" % (
        (nav.iloc[-1] ** (1 / yrs) - 1) * 100, pnl_s.mean() * 244 / (pnl_s.std() * np.sqrt(244)) if pnl_s.std() > 0 else np.nan,
        (nav / nav.cummax() - 1).min() * 100, eq0 * nav.iloc[-1]))
    if len(tr):
        print("\n分标的统计：")
        print(tr.groupby("target").agg(次数=("pnl", "count"), 胜率=("pnl", lambda x: round((x > 0).mean() * 100, 1)),
              总盈亏=("pnl", "sum"), 平均单笔=("pnl", "mean"), 平均天数=("days", "mean")).round(1).to_string())
        print("\n出场原因：")
        print(tr.groupby("reason").agg(次数=("pnl", "count"), 胜率=("pnl", lambda x: round((x > 0).mean() * 100, 1)),
              总盈亏=("pnl", "sum")).round(1).to_string())
        tr["year"] = tr.close.str[:4]
        print("\n分年度盈亏:", tr.groupby("year")["pnl"].sum().to_dict())
        print("\n明细：")
        print(tr.to_string(index=False))


if __name__ == "__main__":
    main()
