# -*- coding: utf-8 -*-
"""结合历史牛熊状态的期权策略增强：估值/宽度/趋势过滤 + 动态权利金仓位

对照（2006–2026 合成期权，固定 50 万本金，180~270 天期 Call）：
  A 基准：唐奇安 120/60 突破，固定 5% 权利金
  B 牛熊规则动态仓位：熊市底部反转 12%、牛市主升确认 8%、高位过热禁买
  C 同 B 信号，改用牛市价差（买平值 Call + 卖 12% 虚值 Call）降低成本
  D LightGBM 牛熊状态打分动态仓位（2006–2018 训练，2019–2026 样本外）
"""
import os
import sys
from math import sqrt

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, APP_DATA  # noqa: E402
from exp_synthetic_options import bs_call, build_iv_training, synthetic_chain_days, IV_FEATURES  # noqa: E402

EQ0 = 500_000.0
MKT_FEATURES = ["idx_dd250", "idx_pct250", "above200", "nl_ratio", "pb_chg1y", "r20", "r60", "vol20"]


def load_market_state():
    pre = pd.read_parquet(os.path.join(APP_DATA, "cache", "market_daily_pre2016.parquet"))
    cur = pd.read_parquet(os.path.join(APP_DATA, "cache", "market_daily.parquet"))
    m = pd.concat([pre, cur], ignore_index=True)
    m["date"] = pd.to_datetime(m["date"])
    m = m.drop_duplicates("date").sort_values("date").set_index("date")
    m["pb_pct"] = m["pb_median"].expanding(min_periods=250).rank(pct=True)
    m["pb_chg1y"] = m["pb_median"] / m["pb_median"].shift(244) - 1.0
    m["nl_ratio"] = m["new_low_n"] / m["count"].replace(0, np.nan)
    m["above200"] = m["above200_ratio"]
    return m[["pb_pct", "pb_chg1y", "nl_ratio", "above200", "amount"]]


def build_features(col, mkt, iv_hat):
    idx = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    s = idx[col].dropna()
    s = s[s > 0]
    f = pd.DataFrame(index=s.index)
    f["close"] = s
    f["idx_dd250"] = s / s.rolling(250, min_periods=120).max() - 1.0
    f["idx_pct250"] = s.rolling(250, min_periods=120).rank(pct=True)
    f["ma120"] = s.rolling(120).mean()
    f["ma250"] = s.rolling(250).mean()
    f["hi60"] = s.rolling(60).max().shift(1)
    f["hi120"] = s.rolling(120).max().shift(1)
    f["lo60"] = s.rolling(60).min().shift(1)
    f["r20"] = s / s.shift(20) - 1.0
    f["r60"] = s / s.shift(60) - 1.0
    f["vol20"] = s.pct_change(fill_method=None).rolling(20).std() * sqrt(252)
    for n in (5, 10, 20):
        f[f"r{n}"] = s / s.shift(n) - 1.0
    f["rv20"] = f.vol20
    f["rv60"] = s.pct_change(fill_method=None).rolling(60).std() * sqrt(252)
    f["rv5"] = s.pct_change(fill_method=None).rolling(5).std() * sqrt(252)
    f["pct250"] = f.idx_pct250
    f["dd250"] = f.idx_dd250
    f["down_streak"] = (s < s.shift(1)).astype(int).groupby((s >= s.shift(1)).cumsum()).cumsum()
    f["iv_hat"] = iv_hat
    f = f.join(mkt, how="left").ffill()
    f["break60"] = s > f.hi60
    f["break120"] = s > f.hi120
    # 标签（仅用于 ML 训练）：未来 60 日内最大涨幅 ≥15%
    f["up60"] = pd.concat([(s.shift(-k) / s - 1.0) for k in range(1, 61)], axis=1).max(axis=1)
    f["y60"] = (f.up60 >= 0.15).astype(int)
    return f


def bt_regime(s, f, rf, mode, ml_score=None):
    mats = synthetic_chain_days(s, pd.Timestamp("2005-01-01"), 0, 0)
    cal = [d for d in s.index if d >= pd.Timestamp("2006-01-01") and np.isfinite(f["iv_hat"].asof(d))]
    cash = EQ0
    pos = pend = None
    trades = []
    curve = []
    for i, d in enumerate(cal):
        S1 = float(s.asof(d))
        row = f.loc[d]
        rf_v = float(rf.asof(d)) / 100.0 if d >= rf.index.min() else 0.025
        sig = float(row.iv_hat)
        if pos is not None:
            T_rem = max(0.0, (pos["mat"] - d).days / 365.0)
            c1 = bs_call(S1, pos["K1"], T_rem, rf_v, 0.015, sig) if T_rem > 0 else max(0.0, S1 - pos["K1"])
            c2 = bs_call(S1, pos["K2"], T_rem, rf_v, 0.015, sig) if (pos["K2"] and T_rem > 0) else (max(0.0, S1 - pos["K2"]) if pos["K2"] else 0.0)
            val = c1 - c2
            pos["last_px"] = val
            pos["held"] += 1
            if S1 < row.lo60 or (pos["mat"] - d).days <= 20 or i == len(cal) - 1:
                slip = 0.02 if mode != "C_spread" else 0.03
                proceeds = pos["lots"] * 100.0 * val * (1.0 - slip) - pos["lots"] * 4.0
                pnl = proceeds - pos["cost"]
                cash += proceeds
                pos["pnl"] = pnl
                pos["mult_ret"] = val / pos["entry_px"]
                trades.append(pos)
                pos = None
        if pos is None and pend is not None:
            bet, use_spread = pend
            cands = [m for m in mats if 150 <= (m - d).days <= 270]
            if cands and bet > 0:
                mat = min(cands)
                T = (mat - d).days / 365.0
                K1 = round(S1 / 100.0) * 100.0
                K2 = round(S1 * 1.12 / 100.0) * 100.0 if use_spread else None
                px = bs_call(S1, K1, T, rf_v, 0.015, sig) - (bs_call(S1, K2, T, rf_v, 0.015, sig) if K2 else 0.0)
                unit = px * 100.0 + 4.0 + 0.0002 * px * 100.0
                lots = int(np.floor(bet * EQ0 / max(unit, 1.0)))
                if 1 <= lots <= 100 and px > 0.5:
                    cost = lots * unit
                    cash -= cost
                    pos = dict(open_d=d, mat=mat, K1=K1, K2=K2, lots=lots, entry_px=px, last_px=px, cost=cost, held=0, bet=bet)
            pend = None
        if pos is None and pend is None and i + 1 < len(cal):
            if mode == "A_base":
                if row.close > row.hi120:
                    pend = (0.05, False)
            elif mode in ("B_rule", "C_spread"):
                overheat = row.pb_pct >= 0.90 and row.idx_pct250 >= 0.90
                if not overheat:
                    if row.idx_dd250 <= -0.25 and row.above200 <= 0.20 and row.break60:
                        pend = (0.12, mode == "C_spread")
                    elif row.close > row.ma250 and row.break120:
                        pend = (0.08, mode == "C_spread")
            elif mode == "D_ml":
                sc = float(ml_score.asof(d)) if ml_score is not None else 0.0
                if sc >= 0.45:
                    pend = (0.15, False)
                elif sc >= 0.30:
                    pend = (0.08, False)
        mtm = pos["lots"] * 100.0 * pos["last_px"] if pos else 0.0
        curve.append((d, cash + mtm))
    return pd.Series(dict(curve)).sort_index(), pd.DataFrame(trades)


def summarize(name, eq, tr, cash_interest=0.0):
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    cagr = ((eq.iloc[-1] / EQ0) ** (1 / yrs) - 1) * 100
    mdd = (eq / eq.cummax() - 1).min() * 100
    pf = tr.loc[tr.pnl > 0, "pnl"].sum() / max(1.0, abs(tr.loc[tr.pnl <= 0, "pnl"].sum())) if len(tr) else 0.0
    tr = tr.copy()
    tr["era"] = pd.cut(tr.open_d.dt.year, [2005, 2010, 2015, 2020, 2027], labels=["06-10", "11-15", "16-20", "21-26"])
    eras = tr.groupby("era", observed=True).pnl.sum().round(0).to_dict()
    print(f"  {name:28s} | {len(tr):2d} 笔 胜率 {(tr.pnl>0).mean()*100:3.0f}%｜期末 {eq.iloc[-1]:10,.0f} 元（累计 {(eq.iloc[-1]/EQ0-1)*100:+6.1f}%, 年化 {cagr:+5.1f}%）｜PF {pf:5.2f}｜回撤 {mdd:5.1f}%｜{eras}")


def bt_pyramid(s, f, rf, bet1=0.10, bet2=0.10):
    """熊市冰点（回撤≥25% 且 200日线上方占比≤25%）出现单日涨≥2.5% → 买90~150天平值Call；
    持仓浮盈>30% 且站上 MA250 → 金字塔加仓 bet2；跌破60日新低或 DTE≤15 平仓"""
    mats = synthetic_chain_days(s, pd.Timestamp("2005-01-01"), 0, 0)
    cal = [d for d in s.index if d >= pd.Timestamp("2006-01-01") and np.isfinite(f["iv_hat"].asof(d))]
    cash = EQ0
    positions = []
    pend = None
    trades = []
    curve = []
    for i, d in enumerate(cal):
        S1 = float(s.asof(d))
        row = f.loc[d]
        rf_v = float(rf.asof(d)) / 100.0 if d >= rf.index.min() else 0.025
        sig = float(row.iv_hat)
        for pos in list(positions):
            T_rem = max(0.0, (pos["mat"] - d).days / 365.0)
            val = bs_call(S1, pos["K1"], T_rem, rf_v, 0.015, sig) if T_rem > 0 else max(0.0, S1 - pos["K1"])
            pos["last_px"] = val
            pos["held"] += 1
            if S1 < row.lo60 or (pos["mat"] - d).days <= 15 or i == len(cal) - 1:
                proceeds = pos["lots"] * 100.0 * val * 0.98 - pos["lots"] * 4.0
                pnl = proceeds - pos["cost"]
                cash += proceeds
                pos["pnl"] = pnl
                pos["mult_ret"] = val / pos["entry_px"]
                trades.append(pos)
                positions.remove(pos)
        if pend is not None:
            bet, dte_lo, dte_hi, tag = pend
            cands = [m for m in mats if dte_lo <= (m - d).days <= dte_hi]
            if cands:
                mat = min(cands)
                px = bs_call(S1, round(S1 / 100.0) * 100.0, (mat - d).days / 365.0, rf_v, 0.015, sig)
                unit = px * 100.0 + 2.0 + 0.0002 * px * 100.0
                lots = int(np.floor(bet * EQ0 / max(unit, 1.0)))
                if 1 <= lots <= 100 and px > 0.5:
                    cost = lots * unit
                    cash -= cost
                    positions.append(dict(open_d=d, mat=mat, K1=round(S1 / 100.0) * 100.0, K2=None, lots=lots,
                                          entry_px=px, last_px=px, cost=cost, held=0, tag=tag))
            pend = None
        if i + 1 < len(cal):
            d1 = row.close / f["close"].iloc[i - 1] - 1.0 if i > 0 else 0.0
            ice_break = (row.idx_dd250 <= -0.25 and row.above200 <= 0.25 and d1 >= 0.025)
            confirm = (len(positions) == 1 and positions[0]["tag"] == "early" and
                       positions[0]["last_px"] > positions[0]["entry_px"] * 1.30 and row.close > row.ma250)
            if ice_break and not any(p["tag"] == "early" for p in positions) and not (pend and pend[3] == "early"):
                pend = (bet1, 90, 150, "early")
            elif confirm:
                pend = (bet2, 150, 270, "add")
        mtm = sum(p["lots"] * 100.0 * p["last_px"] for p in positions)
        curve.append((d, cash + mtm))
    return pd.Series(dict(curve)).sort_index(), pd.DataFrame(trades)


def main():
    iv_df = build_iv_training()
    iv_model = lgb.LGBMRegressor(n_estimators=200, max_depth=3, num_leaves=7, learning_rate=0.03,
                                 min_child_samples=40, subsample=0.8, colsample_bytree=0.8, reg_lambda=5.0, verbose=-1)
    iv_model.fit(iv_df[IV_FEATURES], iv_df.iv)
    mkt = load_market_state()
    rf = pd.read_csv(os.path.join(APP_DATA, "cgb_1y_daily.csv"), parse_dates=["date"]).set_index("date")["y1"]

    for col in ("沪深300", "中证1000"):
        print(f"\n================ {col}（2006–2026，合成期权，不含闲置资金利息）================")
        s = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")[col].dropna()
        s = s[s > 0]
        f0 = pd.DataFrame(index=s.index)
        r = s.pct_change(fill_method=None)
        f0["rv5"] = r.rolling(5).std() * sqrt(252)
        f0["rv20"] = r.rolling(20).std() * sqrt(252)
        f0["rv60"] = r.rolling(60).std() * sqrt(252)
        f0["dd250"] = s / s.rolling(250, min_periods=120).max() - 1.0
        f0["pct250"] = s.rolling(250, min_periods=120).rank(pct=True)
        for n in (5, 10, 20):
            f0[f"r{n}"] = s / s.shift(n) - 1.0
        f0["down_streak"] = (s < s.shift(1)).astype(int).groupby((s >= s.shift(1)).cumsum()).cumsum()
        valid = f0.dropna(subset=IV_FEATURES).index
        iv_hat = pd.Series(np.clip(iv_model.predict(f0.loc[valid, IV_FEATURES]), 0.08, 0.80), index=valid)
        f = build_features(col, mkt, iv_hat)

        eq_a, tr_a = bt_regime(s, f, rf, "A_base")
        eq_b, tr_b = bt_regime(s, f, rf, "B_rule")
        eq_c, tr_c = bt_regime(s, f, rf, "C_spread")
        summarize("A 基准（120突破固定5%）", eq_a, tr_a)
        summarize("B 牛熊规则动态仓位(12%/8%)", eq_b, tr_b)
        summarize("C 牛熊+牛市价差(12%/8%)", eq_c, tr_c)

        # ML 样本外：2006–2018 训练，2019–2026 测试
        tr_df = f.loc["2006-01-01":"2018-12-31"].dropna(subset=MKT_FEATURES + ["up60"])
        te_mask = (f.index >= "2019-01-01")
        ml = lgb.LGBMClassifier(n_estimators=200, max_depth=3, num_leaves=7, learning_rate=0.03,
                                min_child_samples=60, subsample=0.8, colsample_bytree=0.8, reg_lambda=5.0, verbose=-1)
        ml.fit(tr_df[MKT_FEATURES], tr_df.y60)
        # 全样本打分（2019 前用规则近似，2019 后用样本外预测）
        sc_te = pd.Series(ml.predict_proba(f.loc[te_mask, MKT_FEATURES].fillna(0))[..., 1], index=f.index[te_mask])
        sc_tr = pd.Series(ml.predict_proba(tr_df[MKT_FEATURES])[..., 1], index=tr_df.index)
        y_te = f.loc[te_mask, "y60"]
        sc_al = sc_te.reindex(y_te.index)
        ok = y_te.notna() & sc_al.notna()
        print("  ML 60日涨≥15%% 样本外 AUC：%.3f" % roc_auc_score(y_te[ok], sc_al[ok]))
        eq_d, tr_d = bt_regime(s, f, rf, "D_ml", ml_score=sc_te)
        summarize("D ML动态仓位(2019后样本外)", eq_d, tr_d)
        eq_e, tr_e = bt_pyramid(s, f, rf, 0.10, 0.10)
        summarize("E 冰点反转10%+加仓10%", eq_e, tr_e)
        eq_g, tr_g = bt_pyramid(s, f, rf, 0.20, 0.10)
        summarize("G 冰点反转20%+加仓10%", eq_g, tr_g)


if __name__ == "__main__":
    main()
