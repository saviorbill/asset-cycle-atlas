# -*- coding: utf-8 -*-
"""22 年三大指数（2006–2026）加入买 Put 后的合成期权检验

定价：BS + LightGBM 平值隐波模型；Put 额外计入真实市场偏度溢价（5% 虚值 Put 实测 +1.4%~+3.7%）
规则（50 万本金，收盘信号、次日结算价成交，同账户同一时刻最多 1 笔）：
  纯 Call（基准）：
    A_steady   5日跌≥6% → 20–35天期 3%虚值Call 持3天 5万
    B_lottery  回撤≥25% & 分位≤10% & 20日跌≥5% → 10–25天期 8%虚值Call 持2天 3万
    C_orig     5日跌≥6% → 15–45天期 3%虚值Call 持3天 2.5万
  纯 Put：
    P_high     分位≥85% & 60日涨≥25% & 5日跌≥3%（高位过热破位）→ 15–45天期 3%虚值Put 持5天 2.5万
    P_crash    5日跌≥8% & 收盘价<60日线（下跌中继顺势）→ 15–45天期 3%虚值Put 持5天 2.5万
    P_swan     单日跌≥4.5% 或 20日跌≥12% & 收盘价<120日线（崩盘加速）→ 15–45天期 2%虚值Put 持5天 2.5万
    P_mirrorC  分位≥70% & 5日涨≥6%（镜像C：高位急涨博回调）→ 15–45天期 3%虚值Put 持3天 2.5万
    P_mirrorB  分位≥95% & 20日涨≥5%（镜像B：极高位彩票）→ 10–25天期 8%虚值Put 持2天 3万
    P_trend    收盘跌破120日新低 → 60–100天期 平值Put 持至突破20日新高或DTE≤15 2.5万
  Call + Put 组合：
    C+P_high / C+P_crash / C+P_mirrorC / B+P_mirrorB / C+P_swan
"""
import os
import sys
from math import log, sqrt

import lightgbm as lgb
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, APP_DATA  # noqa: E402
from exp_synthetic_options import bs_call, norm_cdf, build_iv_training, synthetic_chain_days, IV_FEATURES  # noqa: E402

EQ0 = 500_000.0
MIN_DTE_EXIT = 15

PUT_SKEW_5PCT = {"中证1000": 0.037, "沪深300": 0.022, "上证50": 0.014}


def bs_put(S, K, T, r, q, sig):
    S, K, T, sig = float(S), float(K), float(T), float(sig)
    if T <= 0:
        return max(0.0, K - S)
    sig = max(sig, 0.03)
    d1 = (log(S / K) + (r - q + 0.5 * sig * sig) * T) / (sig * sqrt(T))
    d2 = d1 - sig * sqrt(T)
    return float(K * np.exp(-r * T) * norm_cdf(-d2) - S * np.exp(-q * T) * norm_cdf(-d1))


def put_sig(sig_atm, K, S, skew5):
    otm = max(0.0, 1.0 - K / S)
    return min(0.80, sig_atm + skew5 * (otm / 0.05))


def make_swan_cd_fire(f, s, cooldown=10):
    raw = (((f.d1 <= -0.045) | (f.r20 <= -0.12)) & (s < f.ma120)).fillna(False).values
    out = pd.Series(False, index=f.index)
    last_i = -9999
    for i, val in enumerate(raw):
        if val and i - last_i > cooldown:
            out.iloc[i] = True
            last_i = i
    return out


def rule_specs(rule, swan_cd_fire=None):
    if rule == "A_steady":
        return [dict(name="A", side="C", fire=lambda f, s: f.r5 <= -0.06,
                     dte=(20, 35), otm=0.03, hold=3, budget=50_000.0)]
    if rule == "B_lottery":
        return [dict(name="B", side="C", fire=lambda f, s: (f.dd250 <= -0.25) & (f.pct250 <= 0.10) & (f.r20 <= -0.05),
                     dte=(10, 25), otm=0.08, hold=2, budget=30_000.0)]
    if rule == "C_orig":
        return [dict(name="C", side="C", fire=lambda f, s: f.r5 <= -0.06,
                     dte=(15, 45), otm=0.03, hold=3, budget=25_000.0)]
    specs = {
        "P_high": dict(name="P_high", side="P", fire=lambda f, s: (f.pct250 >= 0.85) & (f.r60 >= 0.25) & (f.r5 <= -0.03),
                       dte=(15, 45), otm=0.03, hold=5, budget=25_000.0),
        "P_crash": dict(name="P_crash", side="P", fire=lambda f, s: (f.r5 <= -0.08) & (s < f.ma60),
                        dte=(15, 45), otm=0.03, hold=5, budget=25_000.0),
        "P_swan": dict(name="P_swan", side="P", fire=lambda f, s: ((f.d1 <= -0.045) | (f.r20 <= -0.12)) & (s < f.ma120),
                       dte=(15, 45), otm=0.02, hold=5, budget=25_000.0),
        "P_mirrorC": dict(name="P_mirrorC", side="P", fire=lambda f, s: (f.pct250 >= 0.70) & (f.r5 >= 0.06),
                          dte=(15, 45), otm=0.03, hold=3, budget=25_000.0),
        "P_mirrorB": dict(name="P_mirrorB", side="P", fire=lambda f, s: (f.pct250 >= 0.95) & (f.r20 >= 0.05),
                          dte=(10, 25), otm=0.08, hold=2, budget=30_000.0),
        "P_topcrack": dict(name="P_topcrack", side="P", fire=lambda f, s: (f.pct250 >= 0.90) & (f.r20 >= 0.10) & (f.r5 <= -0.03),
                           dte=(15, 45), otm=0.03, hold=5, budget=25_000.0),
        "P_trend": dict(name="P_trend", side="P", fire=lambda f, s: s < f.lo120_prev,
                        dte=(60, 100), otm=0.0, hold=20, budget=25_000.0),
    }
    if rule in specs:
        return [specs[rule]]
    if rule == "C+P_high":
        return [rule_specs("C_orig")[0], specs["P_high"]]
    if rule == "C+P_crash":
        return [rule_specs("C_orig")[0], specs["P_crash"]]
    if rule == "C+P_mirrorC":
        return [rule_specs("C_orig")[0], specs["P_mirrorC"]]
    if rule == "C+P_swan":
        return [rule_specs("C_orig")[0], specs["P_swan"]]
    if rule == "B+P_mirrorB":
        return [rule_specs("B_lottery")[0], specs["P_mirrorB"]]
    if rule in ("P_swan_cd", "C+P_swan_cd", "C+SwanCD+High") and swan_cd_fire is not None:
        p_cd = dict(specs["P_swan"], fire=lambda ff, ss: bool(swan_cd_fire.loc[ff.name]))
        if rule == "P_swan_cd":
            return [p_cd]
        if rule == "C+P_swan_cd":
            return [rule_specs("C_orig")[0], p_cd]
        return [rule_specs("C_orig")[0], p_cd, specs["P_high"]]
    raise ValueError(rule)


def run_synth(s, f, iv_hat, rf, rule, skew5, q_div=0.015):
    legs = rule_specs(rule, make_swan_cd_fire(f, s))
    mats = synthetic_chain_days(s, pd.Timestamp("2005-01-01"), 0, 0)
    cal = [d for d in s.index if d >= pd.Timestamp("2006-01-01") and np.isfinite(iv_hat.asof(d))]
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
            p_sig = put_sig(sig, pos["K"], S1, skew5) if pos["side"] == "P" else sig
            px = (bs_put(S1, pos["K"], T_rem, rf_v, q_div, p_sig) if pos["side"] == "P"
                  else bs_call(S1, pos["K"], T_rem, rf_v, q_div, sig)) if T_rem > 0 else (
                  max(0.0, pos["K"] - S1) if pos["side"] == "P" else max(0.0, S1 - pos["K"]))
            pos["last_px"] = px
            pos["held"] += 1
            if pos["held"] >= pos["hold"] or (pos["mat"] - d).days <= MIN_DTE_EXIT or i == len(cal) - 1:
                slip = 0.03 if pos["otm"] >= 0.08 else 0.02
                proceeds = pos["lots"] * 100.0 * px * (1.0 - slip) - pos["lots"] * 2.0
                pnl = proceeds - pos["cost"]
                cash += proceeds
                pos["pnl"] = pnl
                pos["mult_ret"] = px / pos["entry_px"]
                pos["close_d"] = d
                trades.append(pos)
                pos = None
        if pos is None and pend is not None:
            lg = pend["leg"]
            cands = [m for m in mats if lg["dte"][0] <= (m - d).days <= lg["dte"][1]]
            if cands:
                mat = min(cands)
                if lg["side"] == "P":
                    K = round(S1 * (1.0 - lg["otm"]) / 100.0) * 100.0
                    px = bs_put(S1, K, (mat - d).days / 365.0, rf_v, q_div, put_sig(sig, K, S1, skew5))
                else:
                    K = round(S1 * (1.0 + lg["otm"]) / 100.0) * 100.0
                    px = bs_call(S1, K, (mat - d).days / 365.0, rf_v, q_div, sig)
                unit = px * 100.0 + 2.0 + 0.0002 * px * 100.0
                lots = int(np.floor(min(lg["budget"], max(0.0, cash)) / max(unit, 1.0)))
                if 1 <= lots <= 150 and px > 0.3:
                    cost = lots * unit
                    cash -= cost
                    pos = dict(open_d=d, mat=mat, K=K, lots=lots, entry_px=px, last_px=px, cost=cost,
                               held=0, side=lg["side"], otm=lg["otm"], hold=lg["hold"], leg_name=lg["name"])
            pend = None
        if pos is None and pend is None and i + 1 < len(cal):
            for lg in legs:
                if bool(lg["fire"](f.loc[d], S1)):
                    pend = dict(leg=lg)
                    break
        mtm = pos["lots"] * 100.0 * pos["last_px"] if pos else 0.0
        curve.append((d, cash + mtm))
    return pd.Series(dict(curve)).sort_index(), pd.DataFrame(trades)


def summarize(col, rule, eq, tr):
    if tr.empty:
        print(f"  {col:5s} {rule:12s} | 无成交")
        return
    ex = tr[~tr.open_d.dt.strftime("%Y-%m-%d").str.startswith(("2024-08", "2024-09"))]
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    cagr = ((eq.iloc[-1] / EQ0) ** (1 / yrs) - 1) * 100
    mdd = (eq / eq.cummax() - 1).min() * 100
    ret_d = eq.pct_change(fill_method=None).dropna()
    sh = ret_d.mean() * 244 / (ret_d.std() * np.sqrt(244)) if ret_d.std() > 0 else 0.0
    pf = tr.loc[tr.pnl > 0, "pnl"].sum() / max(1.0, abs(tr.loc[tr.pnl <= 0, "pnl"].sum())) if len(tr) else 0.0
    tr2 = tr.copy()
    tr2["era"] = pd.cut(tr2.open_d.dt.year, [2005, 2010, 2015, 2020, 2027], labels=["06-10", "11-15", "16-20", "21-26"])
    eras = tr2.groupby("era", observed=True).pnl.sum().round(0).to_dict()
    leg_pnl = tr2.groupby("leg_name").pnl.sum().round(0).to_dict() if "P" in rule and "+" in rule else ""
    print(f"  {col:5s} {rule:12s} | {len(tr):3d}笔(年均{len(tr)/yrs:.1f}) 胜率{(tr.pnl>0).mean()*100:3.0f}%｜"
          f"累计 {(eq.iloc[-1]/EQ0-1)*100:+6.1f}%(年化{cagr:+5.1f}%)｜剔924 {ex.pnl.sum():+8,.0f}｜"
          f"PF {pf:5.2f}｜回撤 {mdd:6.1f}%｜夏普 {sh:4.2f}｜{eras} {leg_pnl}")


def main():
    iv_df = build_iv_training()
    iv_model = lgb.LGBMRegressor(n_estimators=200, max_depth=3, num_leaves=7, learning_rate=0.03,
                                 min_child_samples=40, subsample=0.8, colsample_bytree=0.8, reg_lambda=5.0, verbose=-1)
    iv_model.fit(iv_df[IV_FEATURES], iv_df.iv)
    rf = pd.read_csv(os.path.join(APP_DATA, "cgb_1y_daily.csv"), parse_dates=["date"]).set_index("date")["y1"]
    idx = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")

    rules = ["C_orig", "B_lottery",
             "P_high", "P_crash", "P_swan", "P_swan_cd", "P_mirrorC", "P_mirrorB", "P_topcrack", "P_trend",
             "C+P_high", "C+P_crash", "C+P_mirrorC", "C+P_swan", "C+P_swan_cd", "C+SwanCD+High", "B+P_mirrorB"]
    for col in ("中证1000", "沪深300", "上证50"):
        print(f"\n================ {col} 合成期权 22 年检验（2006–2026，含 Put 偏度成本）================", flush=True)
        s = idx[col].dropna()
        s = s[s > 0]
        r = s.pct_change(fill_method=None)
        f = pd.DataFrame(index=s.index)
        f["rv5"] = r.rolling(5).std() * sqrt(252)
        f["rv20"] = r.rolling(20).std() * sqrt(252)
        f["rv60"] = r.rolling(60).std() * sqrt(252)
        f["dd250"] = s / s.rolling(250, min_periods=120).max() - 1.0
        f["pct250"] = s.rolling(250, min_periods=120).rank(pct=True)
        f["ma60"] = s.rolling(60).mean()
        f["ma120"] = s.rolling(120).mean()
        f["lo120"] = s.rolling(120).min()
        f["lo120_prev"] = f["lo120"].shift(1)
        f["d1"] = r
        for n in (5, 10, 20, 60):
            f[f"r{n}"] = s / s.shift(n) - 1.0
        f["down_streak"] = (s < s.shift(1)).astype(int).groupby((s >= s.shift(1)).cumsum()).cumsum()
        v = f.dropna(subset=IV_FEATURES).index
        iv_hat = pd.Series(np.clip(iv_model.predict(f.loc[v, IV_FEATURES]), 0.08, 0.80), index=v)
        for rule in rules:
            eq, tr = run_synth(s, f, iv_hat, rf, rule, PUT_SKEW_5PCT[col], q_div=0.010 if col == "中证1000" else 0.020)
            summarize(col, rule, eq, tr)


if __name__ == "__main__":
    main()
