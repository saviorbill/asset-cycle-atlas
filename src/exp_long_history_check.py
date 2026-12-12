# -*- coding: utf-8 -*-
"""用合成期权（BS + ML 隐波模型，已校准偏保守）将加密网格胜出的规则拉长至 22 年检验（2006–2026）

待检验规则（全部次日直接买，固定 50 万本金下注，同一时刻最多 1 笔持仓）：
  A_steady   稳健短线王：5 日跌 ≥6% → 20–35 天期 3% 虚值 Call，持 3 天，每次 5 万
  B_lottery  超短高赔率：距 250 日高点回撤 ≥25% 且分位 ≤10% 且 20 日跌 ≥5% → 10–25 天期 8% 虚值 Call，持 2 天，每次 3 万
  C_orig     原短线规则：5 日跌 ≥6% → 15–45 天期 3% 虚值 Call，持 3 天，每次 2.5 万
  B_mid      B 变体（10–25 天期 8% 虚值持 2 天，每次 1.5 万，控制连续亏损风险）
"""
import os
import sys
from math import sqrt

import lightgbm as lgb
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, APP_DATA  # noqa: E402
from exp_synthetic_options import bs_call, build_iv_training, synthetic_chain_days, IV_FEATURES  # noqa: E402

EQ0 = 500_000.0
MIN_DTE_EXIT = 15


def run_synth(s, f, iv_hat, rf, rule, q_div=0.015):
    mats = synthetic_chain_days(s, pd.Timestamp("2005-01-01"), 0, 0)
    cal = [d for d in s.index if d >= pd.Timestamp("2006-01-01") and np.isfinite(iv_hat.asof(d))]
    if rule == "A_steady":
        fire = f.r5 <= -0.06
        dte_lo, dte_hi, otm, hold, budget = 20, 35, 0.03, 3, 50_000.0
    elif rule == "B_lottery":
        fire = (f.dd250 <= -0.25) & (f.pct250 <= 0.10) & (f.r20 <= -0.05)
        dte_lo, dte_hi, otm, hold, budget = 10, 25, 0.08, 2, 30_000.0
    elif rule == "B_mid":
        fire = (f.dd250 <= -0.25) & (f.pct250 <= 0.10) & (f.r20 <= -0.05)
        dte_lo, dte_hi, otm, hold, budget = 10, 25, 0.08, 2, 15_000.0
    else:
        fire = f.r5 <= -0.06
        dte_lo, dte_hi, otm, hold, budget = 15, 45, 0.03, 3, 25_000.0

    cash = EQ0
    pos = pend = None
    trades = []
    curve = []
    for i, d in enumerate(cal):
        S1 = float(s.asof(d))
        rf_v = float(rf.asof(d)) / 100.0 if d >= rf.index.min() else 0.025
        sig = float(iv_hat.asof(d))
        if pos is not None:
            T_rem = max(0.0, (pos["mat"] - d).days / 365.0)
            px = bs_call(S1, pos["K"], T_rem, rf_v, q_div, sig) if T_rem > 0 else max(0.0, S1 - pos["K"])
            pos["last_px"] = px
            pos["held"] += 1
            if pos["held"] >= hold or (pos["mat"] - d).days <= MIN_DTE_EXIT or i == len(cal) - 1:
                slip = 0.03 if otm >= 0.08 else 0.02
                proceeds = pos["lots"] * 100.0 * px * (1.0 - slip) - pos["lots"] * 2.0
                pnl = proceeds - pos["cost"]
                cash += proceeds
                pos["pnl"] = pnl
                pos["mult_ret"] = px / pos["entry_px"]
                pos["close_d"] = d
                trades.append(pos)
                pos = None
        if pos is None and pend is not None:
            cands = [m for m in mats if dte_lo <= (m - d).days <= dte_hi]
            if cands:
                mat = min(cands)
                K = round(S1 * (1.0 + otm) / 100.0) * 100.0
                px = bs_call(S1, K, (mat - d).days / 365.0, rf_v, q_div, sig)
                unit = px * 100.0 + 2.0 + 0.0002 * px * 100.0
                lots = int(np.floor(budget / max(unit, 1.0)))
                if 1 <= lots <= 150 and px > 0.3:
                    cost = lots * unit
                    cash -= cost
                    pos = dict(open_d=d, mat=mat, K=K, lots=lots, entry_px=px, last_px=px, cost=cost, held=0)
            pend = None
        if pos is None and pend is None and i + 1 < len(cal) and bool(fire.loc[d]):
            pend = dict()
        mtm = pos["lots"] * 100.0 * pos["last_px"] if pos else 0.0
        curve.append((d, cash + mtm))
    return pd.Series(dict(curve)).sort_index(), pd.DataFrame(trades)


def summarize(col, rule, eq, tr):
    ex = tr[~tr.open_d.dt.strftime("%Y-%m-%d").str.startswith(("2024-08", "2024-09"))] if len(tr) else tr
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    cagr = ((eq.iloc[-1] / EQ0) ** (1 / yrs) - 1) * 100
    mdd = (eq / eq.cummax() - 1).min() * 100
    ret_d = eq.pct_change(fill_method=None).dropna()
    sh = ret_d.mean() * 244 / (ret_d.std() * np.sqrt(244)) if ret_d.std() > 0 else 0.0
    pf = tr.loc[tr.pnl > 0, "pnl"].sum() / max(1.0, abs(tr.loc[tr.pnl <= 0, "pnl"].sum())) if len(tr) else 0.0
    tr2 = tr.copy()
    tr2["era"] = pd.cut(tr2.open_d.dt.year, [2005, 2010, 2015, 2020, 2027], labels=["06-10", "11-15", "16-20", "21-26"])
    eras = tr2.groupby("era", observed=True).pnl.sum().round(0).to_dict()
    print(f"  {col:5s} {rule:9s} | {len(tr):3d}笔(年均{len(tr)/yrs:.1f}次) 胜率{(tr.pnl>0).mean()*100:3.0f}%｜累计 {(eq.iloc[-1]/EQ0-1)*100:+6.1f}%(年化{cagr:+5.1f}%)｜剔924 {ex.pnl.sum():+8,.0f}｜PF {pf:5.2f}｜回撤 {mdd:6.1f}%｜夏普 {sh:4.2f}｜{eras}")


def main():
    iv_df = build_iv_training()
    iv_model = lgb.LGBMRegressor(n_estimators=200, max_depth=3, num_leaves=7, learning_rate=0.03,
                                 min_child_samples=40, subsample=0.8, colsample_bytree=0.8, reg_lambda=5.0, verbose=-1)
    iv_model.fit(iv_df[IV_FEATURES], iv_df.iv)
    rf = pd.read_csv(os.path.join(APP_DATA, "cgb_1y_daily.csv"), parse_dates=["date"]).set_index("date")["y1"]
    idx = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")

    for col in ("中证1000", "沪深300", "上证50"):
        print(f"\n================ {col} 合成期权 22 年检验（2006–2026）================")
        s = idx[col].dropna()
        s = s[s > 0]
        r = s.pct_change(fill_method=None)
        f = pd.DataFrame(index=s.index)
        f["rv5"] = r.rolling(5).std() * sqrt(252)
        f["rv20"] = r.rolling(20).std() * sqrt(252)
        f["rv60"] = r.rolling(60).std() * sqrt(252)
        f["dd250"] = s / s.rolling(250, min_periods=120).max() - 1.0
        f["pct250"] = s.rolling(250, min_periods=120).rank(pct=True)
        for n in (5, 10, 20):
            f[f"r{n}"] = s / s.shift(n) - 1.0
        f["down_streak"] = (s < s.shift(1)).astype(int).groupby((s >= s.shift(1)).cumsum()).cumsum()
        v = f.dropna(subset=IV_FEATURES).index
        iv_hat = pd.Series(np.clip(iv_model.predict(f.loc[v, IV_FEATURES]), 0.08, 0.80), index=v)
        for rule in ("A_steady", "B_lottery", "B_mid", "C_orig"):
            eq, tr = run_synth(s, f, iv_hat, rf, rule, q_div=0.010 if col == "中证1000" else 0.020)
            summarize(col, rule, eq, tr)


if __name__ == "__main__":
    main()
