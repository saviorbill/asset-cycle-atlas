# -*- coding: utf-8 -*-
"""用指数数据反推期权价格（合成期权）并校准误差，将策略回测拉长至 22 年

方法：
  1. BS 欧式 Call 定价：C = S·e^(−qT)·N(d1) − K·e^(−rT)·N(d2)
  2. 隐波模型：用 2016 年以来 50ETF/IO/MO 真实平值隐波，训练 LightGBM（指数 RV20/RV60/回撤/短期跌幅/分位 → ATM IV）
  3. 校准：在真实期权行情上对比合成价与结算价误差；对比同一策略真实回测 vs 合成回测的差异
  4. 长历史回测：2005–2026 三大指数的 短线反弹 / 底部彩票 / 唐奇安120/60 趋势 Call
"""
import glob
import os
import sys
from math import erf, exp, log, sqrt

import lightgbm as lgb
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, DATA_DIR, APP_DATA  # noqa: E402
from exp_extreme_index_options import load_underlying, bs_iv  # noqa: E402

EQ0 = 500_000.0
IV_FEATURES = ["rv20", "rv60", "rv5", "dd250", "pct250", "r5", "r10", "r20", "down_streak"]


def norm_cdf(x):
    return float(0.5 * (1.0 + erf(x / sqrt(2.0))))


def bs_call(S, K, T, r, q, sig):
    S, K, T, sig = float(S), float(K), float(T), float(sig)
    if T <= 0:
        return max(0.0, S - K)
    sig = max(sig, 0.03)
    d1 = (log(S / K) + (r - q + 0.5 * sig * sig) * T) / (sig * sqrt(T))
    d2 = d1 - sig * sqrt(T)
    return float(S * exp(-q * T) * norm_cdf(d1) - K * exp(-r * T) * norm_cdf(d2))


def third_friday(year, month):
    d = pd.Timestamp(year, month, 1)
    fridays = pd.date_range(d, d + pd.offsets.MonthEnd(0), freq="W-FRI")
    return fridays[2]


def build_iv_training():
    """从 50ETF 期权、IO、MO 提取真实平值隐波，结合指数特征构建训练集"""
    iv_idx = pd.read_parquet(os.path.join(APP_DATA, "cache", "iv_index.parquet"))
    iv_idx["date"] = pd.to_datetime(iv_idx["date"])
    iv50 = iv_idx.dropna(subset=["iv50"]).set_index("date")["iv50"]
    etf = pd.read_csv(os.path.join(DATA_DIR, "alt_etf_daily.csv"))
    g = etf[etf.ts_code == "510050.SH"].drop_duplicates("trade_date").sort_values("trade_date")
    s50 = pd.Series(pd.to_numeric(g.close, errors="coerce").values, index=pd.to_datetime(g.trade_date.astype(str))).dropna()

    def feat_of(s):
        f = pd.DataFrame(index=s.index)
        r = s.pct_change(fill_method=None)
        f["rv5"] = r.rolling(5).std() * sqrt(252)
        f["rv20"] = r.rolling(20).std() * sqrt(252)
        f["rv60"] = r.rolling(60).std() * sqrt(252)
        f["dd250"] = s / s.rolling(250, min_periods=120).max() - 1.0
        f["pct250"] = s.rolling(250, min_periods=120).rank(pct=True)
        for n in (5, 10, 20):
            f[f"r{n}"] = s / s.shift(n) - 1.0
        f["down_streak"] = (s < s.shift(1)).astype(int).groupby((s >= s.shift(1)).cumsum()).cumsum()
        return f

    rows = []
    f50 = feat_of(s50)
    for d, iv in iv50.items():
        if d in f50.index:
            rows.append((d, "50ETF", iv, f50.loc[d]))
    for name, col, oc in [("IO", "沪深300", "OP000300.SH"), ("MO", "中证1000", "OP000852.SH")]:
        idx = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
        s = idx[col].dropna()
        s = s[s > 0]
        f = feat_of(s)
        ch = load_underlying(oc)
        ch = ch.assign(dte=(ch.mat - ch.dt).dt.days)
        near = ch[(ch.dte >= 20) & (ch.dte <= 60)]
        for dt, day in near.groupby("dt"):
            S1 = s.asof(dt)
            if not np.isfinite(S1):
                continue
            sub = day.iloc[(day.K - S1).abs().argsort()[:6]]
            ivs = [bs_iv(r.px, S1, r.K, r.dte / 365.0, r.call_put) for r in sub.itertuples()]
            ivs = [v for v in ivs if np.isfinite(v) and 0.05 < v < 1.5]
            if ivs and dt in f.index:
                rows.append((dt, name, float(np.median(ivs)), f.loc[dt]))
    df = pd.DataFrame([(d, n, iv, *feat.loc[IV_FEATURES].values) for d, n, iv, feat in rows],
                      columns=["dt", "src", "iv"] + IV_FEATURES).dropna()
    return df.set_index("dt").sort_index()


def synthetic_chain_days(s, start, dte_lo, dte_hi):
    """为回测生成简化的可交易合约到期日：每月第三个周五（若遇非交易日取前一交易日）"""
    trade_days = set(s.index)
    mats = []
    for y in range(start.year, s.index.max().year + 1):
        for m in range(1, 13):
            tf = third_friday(y, m)
            valid = [d for d in s.index if d <= tf]
            if valid:
                mats.append(valid[-1])
    return sorted(set(mats))


def run_synthetic_bt(s, feat, iv_pred, rf_ser, strat, q_div=0.015):
    """用合成期权价格跑回测：strat in ('rebound', 'lottery', 'trend')"""
    trade_days = list(s.index)
    mats = synthetic_chain_days(s, pd.Timestamp("2005-01-01"), 0, 0)
    r_ser = feat.copy()
    r_ser["iv_hat"] = iv_pred
    cal = [d for d in trade_days if d >= pd.Timestamp("2006-01-01") and np.isfinite(r_ser["iv_hat"].asof(d))]
    hi120 = s.rolling(120).max().shift(1)
    lo60 = s.rolling(60).min().shift(1)
    trend = pd.Series(0, index=s.index)
    cur = 0
    for d in s.index:
        if cur == 0 and s.loc[d] > hi120.loc[d]:
            cur = 1
        elif cur == 1 and s.loc[d] < lo60.loc[d]:
            cur = 0
        trend.loc[d] = cur

    cash = EQ0
    pos = pend = None
    trades = []
    eq_curve = []
    for i, d in enumerate(cal):
        S1 = float(s.asof(d))
        rf = float(rf_ser.asof(d)) / 100.0 if d >= rf_ser.index.min() else 0.025
        sig = float(r_ser["iv_hat"].asof(d))
        # 持仓管理
        if pos is not None:
            T_rem = max(0.0, (pos["mat"] - d).days / 365.0)
            cur_px = bs_call(S1, pos["K"], T_rem, rf, q_div, sig) if T_rem > 0 else max(0.0, S1 - pos["K"])
            pos["last_px"] = cur_px
            pos["held"] += 1
            if strat == "rebound":
                exit_now = pos["held"] >= 3 or (pos["mat"] - d).days <= 15
            elif strat == "lottery":
                exit_now = pos["held"] >= 9 or (pos["mat"] - d).days <= 15
            else:
                exit_now = trend.loc[d] == 0 or (pos["mat"] - d).days <= 20
            if exit_now or i == len(cal) - 1:
                # 深度虚值加 5% 买卖价差滑点
                slip = 0.05 if pos["K"] / pos["S_entry"] > 1.10 else 0.02
                proceeds = pos["lots"] * 100.0 * cur_px * (1.0 - slip) - pos["lots"] * 2.0
                pnl = proceeds - pos["cost"]
                cash += proceeds
                pos["pnl"] = pnl
                pos["mult_ret"] = cur_px / pos["entry_px"]
                trades.append(pos)
                pos = None
        # 次日成交
        if pos is None and pend is not None:
            otm, dte_lo, dte_hi, _ = pend
            S1 = float(s.asof(d))
            cands = [m for m in mats if dte_lo <= (m - d).days <= dte_hi]
            if cands:
                mat = min(cands)
                T = (mat - d).days / 365.0
                K = round(S1 * (1.0 + otm) / 100.0) * 100.0
                px = bs_call(S1, K, T, rf, q_div, sig)
                unit = px * 100.0 + 2.0 + 0.0002 * px * 100.0
                lots = int(np.floor(pend[3] * EQ0 / max(unit, 1.0)))
                if 1 <= lots <= 100 and px > 0.5:
                    cost = lots * unit
                    cash -= cost
                    pos = dict(open_d=d, mat=mat, K=K, lots=lots, entry_px=px, last_px=px,
                               cost=cost, held=0, S_entry=S1)
            pend = None
        # 收盘信号
        if pos is None and pend is None and i + 1 < len(cal):
            f = r_ser.loc[d]
            if strat == "rebound" and f.r5 <= -0.06:
                pend = (0.03, 15, 45, 0.05)
            elif strat == "lottery" and f.pct250 <= 0.05 and f.r20 <= -0.05:
                pend = (0.15, 15, 45, 0.01)
            elif strat == "trend" and trend.loc[d] == 1:
                pend = (0.0, 150, 270, 0.05)
        mtm = pos["lots"] * 100.0 * pos["last_px"] if pos else 0.0
        eq_curve.append((d, cash + mtm))
    return pd.Series(dict(eq_curve)).sort_index(), pd.DataFrame(trades)


def main():
    print("【1】构建真实平值隐波训练集...")
    iv_df = build_iv_training()
    print("  样本 %d 条，区间 %s ~ %s（%s）" % (len(iv_df), iv_df.index.min().date(), iv_df.index.max().date(),
          iv_df.src.value_counts().to_dict()))
    tr = iv_df[iv_df.index < "2022-01-01"]
    te = iv_df[iv_df.index >= "2022-01-01"]
    model = lgb.LGBMRegressor(n_estimators=200, max_depth=3, num_leaves=7, learning_rate=0.03,
                              min_child_samples=40, subsample=0.8, colsample_bytree=0.8, reg_lambda=5.0, verbose=-1)
    model.fit(tr[IV_FEATURES], tr.iv)
    pred_te = model.predict(te[IV_FEATURES])
    mae_ml = np.mean(np.abs(pred_te - te.iv.values))
    mae_rv = np.mean(np.abs((te.rv20.values + 0.03) - te.iv.values))
    corr = np.corrcoef(pred_te, te.iv.values)[0, 1]
    print("  样本外 IV 预测 MAE：ML %.2f%% vs 经验(RV20+3%%) %.2f%%｜相关系数 %.3f" % (mae_ml * 100, mae_rv * 100, corr))

    print("\n【2】用真实 MO / IO 期权行情校准「合成期权策略回测」误差...")
    idx = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    rf = pd.read_csv(os.path.join(APP_DATA, "cgb_1y_daily.csv"), parse_dates=["date"]).set_index("date")["y1"]
    full_pred = pd.Series(model.predict(iv_df[IV_FEATURES]), index=iv_df.index)

    for code, col, oc, q_div in [("MO", "中证1000", "OP000852.SH", 0.010), ("IO", "沪深300", "OP000300.SH", 0.020)]:
        s = idx[col].dropna()
        s = s[s > 0]
        # 全历史特征与 IV 预测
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
        iv_hat = pd.Series(model.predict(f.dropna(subset=IV_FEATURES)[IV_FEATURES]), index=f.dropna(subset=IV_FEATURES).index)
        # 限制 IV 合理区间 [8%, 80%]
        iv_hat = iv_hat.clip(0.08, 0.80)

        for strat in ("rebound", "lottery", "trend"):
            eq_s, tr = run_synthetic_bt(s, f, iv_hat, rf, strat, q_div)
            if tr.empty:
                continue
            ex = tr[~tr.open_d.dt.strftime("%Y-%m-%d").str.startswith(("2024-08", "2024-09"))]
            pf = tr.loc[tr.pnl > 0, "pnl"].sum() / max(1.0, abs(tr.loc[tr.pnl <= 0, "pnl"].sum()))
            mdd = (eq_s / eq_s.cummax() - 1).min() * 100
            yrs = (eq_s.index[-1] - eq_s.index[0]).days / 365.25
            cagr = ((eq_s.iloc[-1] / EQ0) ** (1 / yrs) - 1) * 100
            print("  [{} 合成 {}] 2006~2026：{} 笔 胜率 {:.0f}%｜期末 {:,.0f} 元（累计 {:+.1f}%, 年化 {:+.1f}%）｜PF {:.2f}｜最大回撤 {:.1f}%｜剔24-08/09 {:+,.0f}".format(
                code, strat, len(tr), (tr.pnl > 0).mean() * 100, eq_s.iloc[-1], (eq_s.iloc[-1] / EQ0 - 1) * 100,
                cagr, pf, mdd, ex.pnl.sum()))
            tr["era"] = pd.cut(tr.open_d.dt.year, [2005, 2010, 2015, 2020, 2027], labels=["06-10", "11-15", "16-20", "21-26"])
            print("      分时代净盈亏：", tr.groupby("era", observed=True).pnl.sum().round(0).to_dict())

        # 同期真实期权 vs 合成期权对比（rebound）
        from exp_two_regimes import build_ctx
        from exp_left_ambush import run_ambush
        real_ctx = build_ctx(code, col, oc, "2022-07-22" if code == "MO" else "2019-12-23")
        eq_real, tr_real = run_ambush(real_ctx, "orig_low", 0.03, "fixed20")
        # 用真实 5日跌6% 3%虚值 3天 与合成对比
        from exp_hold_split import run_bt
        eq_real2, tr_real2 = run_bt(real_ctx, "drop5_6", 0.03, 15, 45, hold_days=3)
        sub_s = s[s.index >= pd.Timestamp("2022-07-22" if code == "MO" else "2019-12-23")]
        eq_syn2, tr_syn2 = run_synthetic_bt(sub_s, f.loc[sub_s.index], iv_hat.loc[sub_s.index], rf, "rebound", q_div)
        if len(tr_real2) and len(tr_syn2):
            print("  [校准 {} 短线反弹·同期] 真实行情：{} 笔 胜率 {:.0f}% 净盈亏 {:+,.0f} 元｜合成行情：{} 笔 胜率 {:.0f}% 净盈亏 {:+,.0f} 元".format(
                code, len(tr_real2), (tr_real2.pnl > 0).mean() * 100, tr_real2.pnl.sum(),
                len(tr_syn2), (tr_syn2.pnl > 0).mean() * 100, tr_syn2.pnl.sum()))


if __name__ == "__main__":
    main()
