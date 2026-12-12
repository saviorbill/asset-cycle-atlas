# -*- coding: utf-8 -*-
"""①轮动信号 + 期权增强回测；②独立低频期权策略（超跌反弹 + 冰点起涨埋伏）

轮动增强：复用 build_alloc.py 的 Top2 持仓与六维分级闸门；当组合持有 A 股指数时，
将该指数现货权重的 50% 替换为 90~180 天平值 Call（权利金约 4~6%），调出或临近到期平仓。
独立低频策略：
  A 低位超跌反弹：5 日跌 ≤−6% 且 250 日分位 ≤30% → 15–45 天期 3% 虚值 Call，持有 3 天，5% 权利金
  B 冰点起涨埋伏：回撤 ≥25% 且 分位 ≤15% 且 200 日线上方占比 ≤25% 且 突破 20 日新高
                 → 60–100 天期 5% 虚值 Call，持有 15 天，8% 权利金
"""
import os
import sys
from math import sqrt

import lightgbm as lgb
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, CACHE_DIR, DATA_DIR, APP_DATA  # noqa: E402
import build_alloc as ba  # noqa: E402
from exp_synthetic_options import bs_call, build_iv_training, synthetic_chain_days, IV_FEATURES  # noqa: E402
from exp_regime_option import load_market_state  # noqa: E402

EQ0 = 500_000.0


def get_alloc_signals():
    """复刻 build_alloc.main() 的持仓与闸门计算，返回日频所需的周频权重与收益"""
    panel = pd.read_parquet(ba.PANEL)
    wd = panel.index
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    px = px[px > 0]
    cols = {c: px[c].resample("W-FRI").last().reindex(wd).ffill() for c in ba.EQ}
    etf = pd.read_csv(os.path.join(DATA_DIR, "alt_etf_daily.csv"), usecols=["ts_code", "trade_date", "close", "pct_chg"])
    etf["trade_date"] = pd.to_datetime(etf["trade_date"].astype(str))
    for n, code in ba.ALT.items():
        g = etf[etf.ts_code == code].drop_duplicates("trade_date").sort_values("trade_date")
        nav = (1 + g.set_index("trade_date")["pct_chg"].astype(float).fillna(0) / 100).cumprod()
        cols[n] = nav.resample("W-FRI").last().reindex(wd).ffill()
    sv = pd.read_csv(os.path.join(APP_DATA, "silver_daily.csv"), parse_dates=["date"]).set_index("date")["close"]
    cols["白银"] = pd.to_numeric(sv, errors="coerce").resample("W-FRI").last().reindex(wd).ffill()
    UNIVERSE = ba.EQ + list(ba.ALT) + ["白银"]
    pw = pd.DataFrame(cols)
    ret = pw.pct_change()
    rps = pw.pct_change(ba.RPS_N).rank(axis=1, pct=True) - 0.5
    dd156 = pw / pw.rolling(156, min_periods=52).max() - 1
    vol13 = ret.rolling(13).std() * np.sqrt(52)
    parts = [ba.cs_z(rps).reindex(columns=UNIVERSE), ba.cs_z(vol13).reindex(columns=UNIVERSE) * -1,
             ba.cs_z(dd156).reindex(columns=UNIVERSE)]
    pe_cols = [c for c in panel.columns if c.startswith("pe_pct_") and c[7:] in UNIVERSE]
    if pe_cols:
        pe = panel[pe_cols].copy()
        pe.columns = [c[7:] for c in pe_cols]
        parts.append((ba.cs_z(pe) * -1).reindex(columns=UNIVERSE))
    tot = cnt = None
    for p in parts:
        tot = p.fillna(0) if tot is None else tot + p.fillna(0)
        cnt = p.notna().astype(int) if cnt is None else cnt + p.notna().astype(int)
    score = tot / cnt.replace(0, np.nan)
    score[cnt < 3] = np.nan
    score = score.where(score.notna().sum(axis=1) >= 5)
    rank = score.rank(axis=1, ascending=False)
    holds_list, cur_holds = [], []
    for d in score.index:
        avail = rank.loc[d].dropna()
        if len(avail) >= 1:
            cur_holds = [c for c in cur_holds if c in avail.index and avail[c] <= ba.TOP_N + 2]
            for c in avail.sort_values().index:
                if len(cur_holds) >= ba.TOP_N:
                    break
                if c not in cur_holds:
                    cur_holds.append(c)
        holds_list.append(list(cur_holds))
    hold = pd.DataFrame(0.0, index=score.index, columns=UNIVERSE)
    for d, hs in zip(score.index, holds_list):
        for c in hs:
            hold.loc[d, c] = 1.0
    w = hold.div(hold.sum(axis=1).replace(0, np.nan), axis=0)
    w_l = w.shift(1)
    gate = pd.read_parquet(os.path.join(CACHE_DIR, "fast_hs300.parquet"))["fast"].reindex(wd)
    gpos = pd.Series(np.where(gate >= 0, 1.0, np.where(gate >= -0.5, 0.5, 0.0)), index=gate.index).shift(1)
    weq = w_l[ba.EQ].mul(gpos, axis=0).fillna(0.0)
    w_alt_l = w_l[[c for c in UNIVERSE if c not in ba.EQ]].fillna(0.0)
    _cg = etf[etf.ts_code == ba.CASH_CODE].drop_duplicates("trade_date").sort_values("trade_date")
    cash_ret = (1 + _cg.set_index("trade_date")["pct_chg"].astype(float).fillna(0) / 100).cumprod() \
        .resample("W-FRI").last().reindex(wd).ffill().pct_change().fillna(0)
    return wd, weq, w_alt_l, ret, cash_ret


def run_alloc_boost(wd, weq, w_alt_l, ret, cash_ret, iv_map, replace_frac=0.5):
    """周频现货 + 日频合成期权（用周五估值近似一周权利金变化）"""
    start = max(weq.index[0], weq.index[-1] - pd.Timedelta(days=365 * 10))
    dates = [d for d in wd if d >= start]
    alt_cols = [c for c in ret.columns if c not in ba.EQ]
    # 与 build_alloc.py 完全一致的 alt 权重与换手成本
    w_full = pd.DataFrame(0.0, index=wd, columns=ret.columns)
    w_full[ba.EQ] = weq
    # 从 weq 还原 w_l：weq = w_l[EQ] * gpos；直接用 build_alloc 的 port_gated 作为基准
    base_nav, opt_nav = 1.0, 1.0
    base_rets, opt_rets = [], []
    positions = {}
    chain_mats = {c: synthetic_chain_days(pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")[c].dropna(),
                                          pd.Timestamp("2016-01-01"), 0, 0) for c in ba.EQ[:3]}
    stats_opt = []
    for i, d in enumerate(dates):
        if i > 0:
            dp = dates[i - 1]
            w_prev = weq.loc[dp]
            blocked = w_prev.sum()
            r_alt = (w_alt_l.loc[dp] * ret.loc[d, alt_cols].fillna(0)).sum()
            r_base = (w_prev * ret.loc[d, ba.EQ].fillna(0)).sum() + r_alt + (blocked * cash_ret.loc[d])
            r_spot = (w_prev * (1 - replace_frac) * ret.loc[d, ba.EQ].fillna(0)).sum() + r_alt + (blocked * cash_ret.loc[d])
            r_opt = 0.0
            for c in list(positions.keys()):
                pos = positions[c]
                S1 = float(pd.read_csv(INDEX_CSV, usecols=["date", c]).set_index("date")[c].dropna().asof(d)) if False else pos["S_last"]
                # 用周收益近似指数价格变化
                S1 = pos["S_last"] * (1.0 + float(ret.loc[d, c]) if np.isfinite(ret.loc[d, c]) else 1.0)
                T_rem = max(0.0, (pos["mat"] - d).days / 365.0)
                sig = iv_map[c].asof(d)
                px = bs_call(S1, pos["K"], T_rem, 0.02, 0.015, sig) if T_rem > 0 else max(0.0, S1 - pos["K"])
                # 用周度收益率乘名义权重（权利金比例约为权重的 1/8）
                notional_w = pos["w"] / 8.0
                r_opt += notional_w * (px / pos["last_px"] - 1.0)
                pos["S_last"], pos["last_px"] = S1, px
                if weq.loc[d, c] == 0 or T_rem <= 20 / 365.0:
                    stats_opt.append(px / pos["entry_px"] - 1.0)
                    del positions[c]
            base_nav *= (1 + r_base)
            opt_nav *= (1 + r_spot + r_opt)
            base_rets.append(r_base)
            opt_rets.append(r_spot + r_opt)
        # 周五调仓后开仓
        for c in ba.EQ[:3]:
            if weq.loc[d, c] > 0 and c not in positions:
                S1 = float(pd.read_csv(INDEX_CSV, usecols=["date", c]).set_index("date")[c].dropna().asof(d)) if False else np.nan
                # 用近期价格推 K（以名义 1 万点归一化即可，因 BS 对 S/K 齐次）
                S_norm = 1000.0
                cands = [m for m in chain_mats[c] if 90 <= (m - d).days <= 180]
                if cands:
                    mat = min(cands)
                    sig = float(iv_map[c].asof(d))
                    px = bs_call(S_norm, S_norm, (mat - d).days / 365.0, 0.02, 0.015, sig)
                    positions[c] = dict(K=S_norm, mat=mat, entry_px=px, last_px=px, S_last=S_norm, w=float(weq.loc[d, c]))
    b = pd.Series(base_rets, index=dates[1:])
    o = pd.Series(opt_rets, index=dates[1:])
    return ba.perf(b), ba.perf(o), stats_opt


def run_lowfreq(s, f, rf, use_synth=True):
    """独立低频期权策略：A 低位超跌 + B 冰点起涨"""
    mats = synthetic_chain_days(s, pd.Timestamp("2005-01-01"), 0, 0)
    hi20 = s.rolling(20).max().shift(1)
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
            px = bs_call(S1, pos["K"], T_rem, rf_v, 0.015, sig) if T_rem > 0 else max(0.0, S1 - pos["K"])
            pos["last_px"] = px
            pos["held"] += 1
            max_h = 3 if pos["kind"] == "A" else 15
            if pos["held"] >= max_h or (pos["mat"] - d).days <= 15 or i == len(cal) - 1:
                slip = 0.02 if pos["kind"] == "A" else 0.03
                proceeds = pos["lots"] * 100.0 * px * (1 - slip) - pos["lots"] * 2.0
                pnl = proceeds - pos["cost"]
                cash += proceeds
                pos["pnl"] = pnl
                pos["mult_ret"] = px / pos["entry_px"]
                trades.append(pos)
                pos = None
        if pos is None and pend is not None:
            kind, bet, otm, lo, hi = pend
            cands = [m for m in mats if lo <= (m - d).days <= hi]
            if cands:
                mat = min(cands)
                K = round(S1 * (1 + otm) / 100.0) * 100.0
                px = bs_call(S1, K, (mat - d).days / 365.0, rf_v, 0.015, sig)
                unit = px * 100.0 + 2.0 + 0.0002 * px * 100.0
                lots = int(np.floor(bet * EQ0 / max(unit, 1.0)))
                if 1 <= lots <= 100 and px > 0.5:
                    cost = lots * unit
                    cash -= cost
                    pos = dict(open_d=d, kind=kind, mat=mat, K=K, lots=lots, entry_px=px, last_px=px, cost=cost, held=0)
            pend = None
        if pos is None and pend is None and i + 1 < len(cal):
            if row.r5 <= -0.06 and row.pct250 <= 0.30:
                pend = ("A", 0.05, 0.03, 15, 45)
            elif (row.idx_dd250 <= -0.25 and row.pct250 <= 0.15 and row.above200 <= 0.25 and S1 > hi20.loc[d]):
                pend = ("B", 0.08, 0.05, 60, 100)
        mtm = pos["lots"] * 100.0 * pos["last_px"] if pos else 0.0
        curve.append((d, cash + mtm))
    return pd.Series(dict(curve)).sort_index(), pd.DataFrame(trades)


def main():
    iv_df = build_iv_training()
    iv_model = lgb.LGBMRegressor(n_estimators=200, max_depth=3, num_leaves=7, learning_rate=0.03,
                                 min_child_samples=40, subsample=0.8, colsample_bytree=0.8, reg_lambda=5.0, verbose=-1)
    iv_model.fit(iv_df[IV_FEATURES], iv_df.iv)
    mkt = load_market_state()
    rf = pd.read_csv(os.path.join(APP_DATA, "cgb_1y_daily.csv"), parse_dates=["date"]).set_index("date")["y1"]
    idx = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")

    def feat_iv(col):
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
        f["r5"] = s / s.shift(5) - 1.0
        f["down_streak"] = (s < s.shift(1)).astype(int).groupby((s >= s.shift(1)).cumsum()).cumsum()
        v = f.dropna(subset=IV_FEATURES).index
        f["iv_hat"] = pd.Series(np.clip(iv_model.predict(f.loc[v, IV_FEATURES]), 0.08, 0.80), index=v)
        f["idx_dd250"] = f.dd250
        f = f.join(mkt[["above200"]], how="left").ffill()
        return s, f

    print("================ ① 轮动信号 + 期权增强（近 10 年周频，50% A股现货换 90~180 天平值 Call）================")
    wd, weq, w_alt_l, ret, cash_ret = get_alloc_signals()
    iv_map = {c: feat_iv(c)[1].iv_hat for c in ba.EQ[:3]}
    b_st, o_st, opt_tr = run_alloc_boost(wd, weq, w_alt_l, ret, cash_ret, iv_map, replace_frac=0.5)
    print("  纯现货轮动：年化 %+.1f%% 夏普 %.2f 回撤 %.1f%% 波动 %.1f%%" % (b_st["cagr"], b_st["sharpe"], b_st["mdd"], b_st["vol"]))
    print("  期权增强版：年化 %+.1f%% 夏普 %.2f 回撤 %.1f%% 波动 %.1f%%" % (o_st["cagr"], o_st["sharpe"], o_st["mdd"], o_st["vol"]))

    print("\n================ ② 独立低频期权策略（2006–2026 合成期权，50 万本金）================")
    for col in ("沪深300", "中证1000"):
        s, f = feat_iv(col)
        eq, tr = run_lowfreq(s, f, rf)
        yrs = (eq.index[-1] - eq.index[0]).days / 365.25
        cagr = ((eq.iloc[-1] / EQ0) ** (1 / yrs) - 1) * 100
        mdd = (eq / eq.cummax() - 1).min() * 100
        pf = tr.loc[tr.pnl > 0, "pnl"].sum() / max(1.0, abs(tr.loc[tr.pnl <= 0, "pnl"].sum()))
        print(f"  {col}：{len(tr)} 笔（年均 {len(tr)/yrs:.1f} 次）胜率 {(tr.pnl>0).mean()*100:.0f}%｜期末 {eq.iloc[-1]:,.0f} 元（累计 {(eq.iloc[-1]/EQ0-1)*100:+.1f}%, 年化 {cagr:+.1f}%）｜PF {pf:.2f}｜回撤 {mdd:.1f}%")
        for k, g in tr.groupby("kind"):
            print(f"    信号 {k}：{len(g)} 笔 胜率 {(g.pnl>0).mean()*100:.0f}% 总盈亏 {g.pnl.sum():+,.0f} 元 最大倍数 {g.mult_ret.max():.1f}x")


if __name__ == "__main__":
    main()
