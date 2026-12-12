# -*- coding: utf-8 -*-
"""海外机构版期权增强回测（真实 50ETF / 300ETF 期权日线，合约真实乘数结算）

对比策略（本金 50 万，月度移仓：到期日前 4 个交易日平仓并开新仓）：
  hold        买入持有 ETF（pct_chg 真实分红复权收益）
  cc          备兑增强：100% ETF + 每月卖 5% 虚值 Call（DTE 25–45 天）
  put_write   现金担保卖 Put：现金（1.5% 计息）+ 每月卖 3% 虚值 Put（DTE 25–45 天，100% 现金担保）
  collar      零成本领口：100% ETF + 每月买 5% 虚值 Put + 卖 10% 虚值 Call（优先净权利金 ≥0 的最近档）
  collar_ice  零成本领口 + 冰点牛市价差：领口基础上，回撤≥25% 且 200日线上方≤20% 且破20日新高时，
              用 ≤5% 权利金买 60–100 天平值 Call + 卖 10% 虚值 Call，持有 30 天或翻倍回落 30% 止盈
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR  # noqa: E402
from exp_extreme_index_options import load_underlying  # noqa: E402
from exp_regime_option import load_market_state  # noqa: E402

EQ0 = 500_000.0


def perf_daily(nav):
    ret = nav.pct_change(fill_method=None).dropna()
    yrs = len(ret) / 244.0
    cagr = (nav.iloc[-1] ** (1 / yrs) - 1) * 100
    vol = ret.std() * np.sqrt(244) * 100
    sh = ret.mean() * 244 / (ret.std() * np.sqrt(244)) if ret.std() > 0 else 0.0
    mdd = (nav / nav.cummax() - 1).min() * 100
    return dict(cagr=round(cagr, 1), vol=round(vol, 1), sharpe=round(sh, 2), mdd=round(mdd, 1),
                total=round((nav.iloc[-1] - 1) * 100, 1))


def pick_leg(day, S, cp, target_otm, dte_lo=15, dte_hi=60, credit_min=None):
    g = day[day.call_put == cp].assign(dte=(day.mat - day.dt).dt.days)
    near = g[(g.dte >= dte_lo) & (g.dte <= dte_hi)]
    if near.empty:
        return None
    mat = near.sort_values("dte").mat.iloc[0]
    sub = near[near.mat == mat]
    if credit_min is not None:
        ok = sub[(sub.px >= credit_min) & (sub.K > S)]
        if not ok.empty:
            row = min(ok.itertuples(), key=lambda r: r.K)
        else:
            row = max(sub.itertuples(), key=lambda r: r.px)
    else:
        row = min(sub.itertuples(), key=lambda r: abs(r.K - S * (1 + target_otm)))
    if row.px <= 0:
        return None
    return dict(ts=row.ts_code, K=float(row.K), mat=row.mat, px=float(row.px), mult=float(row.mult))


def run_overlay(etf_g, ch, mode, mkt):
    px_s = pd.Series(pd.to_numeric(etf_g.close, errors="coerce").values,
                     index=pd.to_datetime(etf_g.trade_date.astype(str))).dropna()
    ret_s = pd.Series(pd.to_numeric(etf_g.pct_chg, errors="coerce").fillna(0).values / 100.0,
                      index=px_s.index)
    by_day = {dt: day for dt, day in ch.groupby("dt")}
    cal = [d for d in px_s.index if d in by_day and d >= ch.dt.min()]
    hi20 = px_s.rolling(20).max().shift(1)
    ice_fired = False

    # 现货净值单独滚动（含分红复权），期权腿用权利金差额记账
    etf_val = EQ0
    cash_val = 0.0 if mode != "put_write" else EQ0
    shorts, longs = [], []   # 月度备兑/领口腿
    ice_pos = None           # 牛市价差进攻腿
    opt_cum_pnl = 0.0
    curve = []
    roll_count = 0

    for i, d in enumerate(cal):
        day = by_day[d]
        S1 = float(px_s.loc[d])
        etf_val *= (1.0 + float(ret_s.loc[d]))
        if cash_val > 0:
            cash_val *= (1.0 + 0.015 / 244.0)

        # 更新持仓期权价格
        for leg in shorts + longs + ([ice_pos] if ice_pos else []):
            if leg is None:
                continue
            q = day[day.ts_code == leg["ts"]]
            if len(q):
                leg["last_px"] = float(q.px.iloc[0])
            leg["dte"] = (leg["mat"] - d).days

        # 移仓：仅当有持仓且临近到期（≤5 天）时结算旧仓；无持仓时尝试建仓
        if (not shorts) or all(l["dte"] <= 5 for l in shorts):
            if shorts:
                for l in shorts:
                    opt_cum_pnl += l["lots"] * l["mult"] * (l["open_px"] - l["last_px"]) - l["lots"] * 2.0
                for l in longs:
                    opt_cum_pnl += l["lots"] * l["mult"] * (l["last_px"] - l["open_px"]) - l["lots"] * 2.0
                shorts, longs = [], []
            opened = False
            if mode in ("cc", "collar", "collar_ice"):
                lots = max(1, int(etf_val / (S1 * 10000)))
                if mode == "cc":
                    sc = pick_leg(day, S1, "C", 0.05)
                    if sc:
                        sc.update(lots=lots, open_px=sc["px"], last_px=sc["px"])
                        shorts.append(sc)
                        opened = True
                else:
                    lp = pick_leg(day, S1, "P", -0.05)
                    if lp:
                        sc = pick_leg(day, S1, "C", 0.10, credit_min=lp["px"])
                        if sc:
                            lp.update(lots=lots, open_px=lp["px"], last_px=lp["px"])
                            sc.update(lots=lots, open_px=sc["px"], last_px=sc["px"])
                            longs.append(lp)
                            shorts.append(sc)
                            opened = True
            elif mode == "put_write":
                lp = pick_leg(day, S1, "P", -0.03)
                if lp:
                    lots = max(1, int((cash_val + opt_cum_pnl) / (lp["K"] * lp["mult"])))
                    lp.update(lots=lots, open_px=lp["px"], last_px=lp["px"])
                    shorts.append(lp)
                    opened = True
            if opened:
                roll_count += 1

        # 冰点牛市价差进攻（仅 collar_ice）
        if mode == "collar_ice":
            row = mkt.reindex(px_s.index).ffill().loc[d]
            dd250 = px_s / px_s.rolling(250, min_periods=120).max() - 1.0
            if ice_pos is None and dd250.loc[d] <= -0.25 and row.above200 <= 0.20 and S1 > hi20.loc[d]:
                g = day[day.call_put == "C"].assign(dte=(day.mat - day.dt).dt.days)
                near = g[(g.dte >= 60) & (g.dte <= 100)]
                if not near.empty:
                    mat = near.sort_values("dte").mat.iloc[0]
                    sub = near[near.mat == mat]
                    k1 = min(sub.itertuples(), key=lambda r: abs(r.K - S1)).K
                    k2 = min(sub.itertuples(), key=lambda r: abs(r.K - S1 * 1.10)).K
                    p1 = float(sub[sub.K == k1].px.iloc[0])
                    p2 = float(sub[sub.K == k2].px.iloc[0])
                    cost_unit = (p1 - p2) * 10000 + 4.0
                    lots = max(1, int(0.05 * (etf_val + cash_val) / cost_unit))
                    ice_pos = dict(kind="bull", mat=mat, ts1=sub[sub.K == k1].ts_code.iloc[0],
                                   ts2=sub[sub.K == k2].ts_code.iloc[0], open_px=p1 - p2, last_px=p1 - p2,
                                   lots=lots, mult=10000.0, held=0)
            if ice_pos is not None:
                q1 = day[day.ts_code == ice_pos["ts1"]]
                q2 = day[day.ts_code == ice_pos["ts2"]]
                if len(q1) and len(q2):
                    ice_pos["last_px"] = float(q1.px.iloc[0]) - float(q2.px.iloc[0])
                ice_pos["held"] += 1
                if ice_pos["held"] >= 30 or (ice_pos["mat"] - d).days <= 10 or ice_pos["last_px"] <= ice_pos["open_px"] * 0.3:
                    opt_cum_pnl += ice_pos["lots"] * 10000 * (ice_pos["last_px"] - ice_pos["open_px"]) - ice_pos["lots"] * 4.0
                    ice_pos = None

        short_liability = sum(l["lots"] * l["mult"] * l["last_px"] for l in shorts)
        long_asset = sum(l["lots"] * l["mult"] * l["last_px"] for l in longs)
        ice_val = ice_pos["lots"] * 10000 * ice_pos["last_px"] if ice_pos else 0.0
        # 注意：月度腿的已实现盈亏在移仓时结算进 cash_val/etf_val 等价于累计进 opt_cum_pnl，这里统一用现金账户核算
        total_nav = etf_val + cash_val + opt_cum_pnl + long_asset - short_liability + ice_val
        curve.append((d, total_nav))

    return pd.Series(dict(curve)).sort_index(), opt_cum_pnl, roll_count


def main():
    etf = pd.read_csv(os.path.join(DATA_DIR, "alt_etf_daily.csv"))
    mkt = load_market_state()
    for name, code, oc in [("上证50/50ETF", "510050.SH", "OP510050.SH"), ("沪深300/300ETF", "510300.SH", "OP510300.SH")]:
        g = etf[etf.ts_code == code].drop_duplicates("trade_date").sort_values("trade_date")
        g = g[pd.to_datetime(g.trade_date.astype(str)) >= pd.Timestamp("2016-11-01" if code == "510050.SH" else "2019-12-23")]
        ch = load_underlying(oc)
        print(f"\n================ {name}（{g.trade_date.min()} ~ {g.trade_date.max()}，真实期权行情）================")
        r0 = pd.Series(pd.to_numeric(g.pct_chg, errors="coerce").fillna(0).values / 100.0,
                       index=pd.to_datetime(g.trade_date.astype(str)))
        st0 = perf_daily((1 + r0).cumprod())
        print(f"  {'买入持有 ETF':28s} | 年化 {st0['cagr']:+5.1f}%｜累计 {st0['total']:+6.1f}%｜波动 {st0['vol']:4.1f}%｜夏普 {st0['sharpe']:.2f}｜最大回撤 {st0['mdd']:6.1f}%")
        for mode, lbl in [("cc", "备兑（卖5%虚值Call）"), ("put_write", "现金担保卖3%虚值Put"),
                          ("collar", "零成本领口(Put5%/Call10%)"), ("collar_ice", "领口 + 冰点牛市价差")]:
            nav, pnl, n_roll = run_overlay(g, ch, mode, mkt)
            st = perf_daily(nav / EQ0)
            print(f"  {lbl:28s} | 年化 {st['cagr']:+5.1f}%｜累计 {st['total']:+6.1f}%｜波动 {st['vol']:4.1f}%｜夏普 {st['sharpe']:.2f}｜最大回撤 {st['mdd']:6.1f}%｜期末 {nav.iloc[-1]:,.0f} 元｜移仓 {n_roll} 次")


if __name__ == "__main__":
    main()
