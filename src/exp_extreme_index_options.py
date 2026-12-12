# -*- coding: utf-8 -*-
"""极端位置股指期权策略（10 年回测：2016-12 ~ 2026-12）

覆盖标的（按期权上市时间分段纳入）：
  上证50  ：50ETF 期权 OP510050.SH（2015 起，覆盖全 10 年；2022-12 后亦有 HO 股指期权）
  沪深300 ：300ETF 期权 OP510300.SH / IO（2019-12 起）
  中证1000：MO 股指期权 OP000852.SH（2022-07 起）

两类极端位置信号（收盘生成，次日结算价成交，避免开盘价失真）：
  ① 极端恐慌抄底：52 周价格分位 < 25% 且 13 周跌幅 > 5% 且 (IV−RV20) 溢价分位 > 85% 且偏度分位 > 75%
     → 卖出认沽价差（卖 5% 虚值 put + 买 10% 虚值 put，DTE 20–50 天）
     止盈：权利金回落至入场 40%；止损：价差涨至入场 2 倍；DTE≤7 天到期平仓
  ② 极端高位且保险便宜：52 周价格分位 > 80% 且 ATM 隐波分位 < 30% 且 IV−RV20 < 3%
     → 买入认沽价差（买 2% 虚值 put + 卖 8% 虚值 put，DTE 25–60 天）
     止盈：价值涨至入场 2 倍；止损：跌至入场 35%；DTE≤7 天平仓
风控：单笔最大风险 ≤ 1% 权益；每标的最多 1 笔同向持仓；成本 2 元/张 + 每腿 0.0002 滑点。
"""
import glob
import os
import sys
from math import erf, exp, sqrt

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR  # noqa: E402

TARGETS = [
    ("上证50", "510050.SH", "OP510050.SH"),
    ("沪深300", "510300.SH", "OP510300.SH"),
    ("中证1000", "512100.SH", "OP000852.SH"),
]


def bs_iv(price, S, K, T, cp, r=0.02, lo=0.005, hi=2.5):
    if T <= 0 or price <= 0 or S <= 0 or K <= 0:
        return np.nan
    mult = 1 if cp == "C" else -1

    def px(sig):
        d1 = (np.log(S / K) + (r + sig * sig / 2) * T) / (sig * sqrt(T))
        d2 = d1 - sig * sqrt(T)
        n = lambda x: 0.5 * (1 + erf(x / sqrt(2)))
        return mult * (S * n(mult * d1) - K * exp(-r * T) * n(mult * d2))

    if (price - px(lo)) < 0 or (px(hi) - price) < 0:
        return np.nan
    for _ in range(30):
        mid = (lo + hi) / 2
        if px(mid) > price:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def load_underlying(opt_code):
    b = pd.read_parquet(glob.glob(os.path.join(DATA_DIR, "ml_data", "opt_basic", "*.parquet"))[0])
    b = b[b.opt_code == opt_code][["ts_code", "call_put", "exercise_price", "maturity_date", "opt_multiplier", "list_date", "delist_date"]]
    fs = sorted(glob.glob(os.path.join(DATA_DIR, "ml_data", "opt_daily", "*.parquet")))
    d = pd.concat([pd.read_parquet(f, columns=["ts_code", "trade_date", "settle", "close"]) for f in fs], ignore_index=True)
    d = d.merge(b, on="ts_code", how="inner")
    d["dt"] = pd.to_datetime(d.trade_date.astype(str))
    d["mat"] = pd.to_datetime(d.maturity_date.astype(str))
    d["K"] = pd.to_numeric(d.exercise_price, errors="coerce")
    d["px"] = pd.to_numeric(d.settle, errors="coerce").fillna(pd.to_numeric(d.close, errors="coerce"))
    d["mult"] = pd.to_numeric(d.opt_multiplier, errors="coerce").fillna(10000.0)
    return d[["dt", "ts_code", "call_put", "K", "mat", "px", "mult"]].dropna(subset=["K", "px", "mat"])


def daily_features(etf_nav, chain):
    """计算标的 52 周分位、13 周收益，以及期权 ATM 隐波、IV−RV20、偏度。"""
    rows = []
    for dt, g in chain.groupby("dt"):
        S = etf_nav.asof(dt)
        if not np.isfinite(S):
            continue
        g = g.assign(dte=(g.mat - dt).dt.days)
        near = g[(g.dte >= 12) & (g.dte <= 65)]
        if not len(near):
            continue
        ivs, otm_put = [], []
        for (cp, K, dte), sub in near.groupby(["call_put", "K", "dte"]):
            T = dte / 365.0
            if abs(K / S - 1) <= 0.015:
                v = np.median([bs_iv(r.px, S, K, T, cp) for r in sub.itertuples()])
                if np.isfinite(v):
                    ivs.append(v)
            if cp == "P" and 0.93 <= K / S <= 0.96:
                v = np.median([bs_iv(r.px, S, K, T, cp) for r in sub.itertuples()])
                if np.isfinite(v):
                    otm_put.append(v)
        if ivs:
            iv_atm = float(np.median(ivs))
            rows.append((dt, iv_atm, float(np.median(otm_put)) - iv_atm if otm_put else np.nan))
    f = pd.DataFrame(rows, columns=["dt", "iv", "skew_v"]).set_index("dt").sort_index()
    f["pct_1y"] = etf_nav.rolling(252, min_periods=120).rank(pct=True).reindex(f.index)
    f["r13"] = (etf_nav / etf_nav.shift(65) - 1).reindex(f.index)
    f["rv20"] = etf_nav.pct_change(fill_method=None).rolling(20).std() * np.sqrt(252)
    f["iv_pct"] = f.iv.rolling(600, min_periods=120).rank(pct=True)
    f["skew_pct"] = f["skew_v"].rolling(600, min_periods=120).rank(pct=True)
    f["vrp"] = f.iv - f.rv20
    f["vrp_pct"] = f.vrp.rolling(600, min_periods=120).rank(pct=True)
    return f


def pick_legs(g, S, cp, k_near, k_far, dte_lo, dte_hi):
    g = g.assign(dte=(g.mat - g.dt).dt.days)
    near = g[(g.dte >= dte_lo) & (g.dte <= dte_hi) & (g.call_put == cp)]
    if not len(near):
        return None
    mat = near.sort_values("dte").mat.iloc[0]
    sub = near[near.mat == mat]
    r1 = min(sub.itertuples(), key=lambda r: abs(r.K - k_near))
    r2 = min(sub.itertuples(), key=lambda r: abs(r.K - k_far))
    if r1.K == r2.K or r1.px <= 0 or r2.px <= 0:
        return None
    return dict(mat=mat, cp=cp, k1=r1.K, k2=r2.K, px1=r1.px, px2=r2.px, mult=float(r1.mult))


def leg_px(g, leg, dt):
    sub = g[(g.ts_code.notna()) & (g.call_put == leg["cp"]) & (g.mat == leg["mat"]) & (g.dt <= dt)]
    if sub.empty:
        return None
    sub = sub[sub.dt == sub.dt.max()]
    v1 = sub[sub.K == leg["k1"]].px
    v2 = sub[sub.K == leg["k2"]].px
    if v1.empty or v2.empty:
        return None
    return float(v1.iloc[0] - v2.iloc[0])


def run_backtest():
    etf = pd.read_csv(os.path.join(DATA_DIR, "alt_etf_daily.csv"))
    etf["dt"] = pd.to_datetime(etf.trade_date.astype(str))
    all_trades = []
    daily_pnls = {}
    eq0 = 1_000_000.0  # 组合本金 100 万

    for name, etf_code, opt_code in TARGETS:
        g_etf = etf[etf.ts_code == etf_code].drop_duplicates("dt").sort_values("dt")
        # 期权行权价对应真实价格；用 close 作为标的价格，收益计算用 pct_chg 去股息跳空
        nav = pd.to_numeric(g_etf.close, errors="coerce")
        nav.index = g_etf.dt
        chain = load_underlying(opt_code)
        feat = daily_features(nav, chain)
        by_day = {dt: day for dt, day in chain.groupby("dt")}

        eq = eq0 / 3.0
        pos = None
        last_dt = None
        start_d = max(pd.Timestamp("2016-12-01"), feat.dropna(subset=["iv_pct"]).index.min())
        cal = [d for d in feat.index if d >= start_d and d in by_day]

        for i, d in enumerate(cal):
            if last_dt is not None and d > last_dt:
                pass
            day = by_day[d]
            S = float(nav.asof(d))
            # 1) 持仓管理
            if pos is not None:
                v = leg_px(day, pos["leg"], d)
                if v is not None:
                    pos["last_v"] = v
                    pnl_day = pos["sign"] * (v - pos["prev_v"]) * pos["leg"]["mult"] * pos["lots"] - (pos.get("pending_close", 0))
                    pos["prev_v"] = v
                    eq += pnl_day
                else:
                    pnl_day = 0.0
                dte = (pos["leg"]["mat"] - d).days
                take_profit = (pos["kind"] == "panic_sell" and v is not None and v <= pos["entry_v"] * 0.4) or \
                              (pos["kind"] == "hedge_buy" and v is not None and v >= pos["entry_v"] * 2.0)
                stop_loss = (pos["kind"] == "panic_sell" and v is not None and v >= pos["entry_v"] * 2.0) or \
                            (pos["kind"] == "hedge_buy" and v is not None and v <= pos["entry_v"] * 0.35)
                if dte <= 7 or take_profit or stop_loss or i == len(cal) - 1:
                    fee = pos["lots"] * 4.0 + pos["lots"] * pos["leg"]["mult"] * 0.0002
                    eq -= fee
                    ret_p = (eq / pos["eq_start"] - 1) * 100
                    all_trades.append(dict(target=name, kind=pos["kind"], open=pos["open_d"].strftime("%Y-%m-%d"),
                                           close=d.strftime("%Y-%m-%d"), lots=pos["lots"], pnl=round(eq - pos["eq_start"], 0),
                                           ret=round(ret_p, 2), reason="止盈" if take_profit else ("止损" if stop_loss else "到期")))
                    pos = None
            daily_pnls.setdefault(d, 0.0)
            daily_pnls[d] += eq - getattr(run_backtest, "_prev_eq_" + name, eq0 / 3.0)
            setattr(run_backtest, "_prev_eq_" + name, eq)

            # 2) 开仓（无持仓时，极端位置触发，按当日结算价成交）
            if pos is None and d in feat.index:
                f = feat.loc[d]
                if np.isfinite(f.iv_pct) and np.isfinite(f.vrp_pct):
                    if f.pct_1y < 0.25 and f.r13 < -0.05 and f.vrp_pct > 0.85 and f.skew_pct > 0.75:
                        leg = pick_legs(day, S, "P", S * 0.95, S * 0.90, 20, 50)
                        if leg:
                            credit = leg["px1"] - leg["px2"]
                            width = leg["k1"] - leg["k2"]
                            risk_per_lot = (width - credit) * leg["mult"]
                            lots = int(np.floor(0.01 * eq / max(risk_per_lot, 1.0)))
                            if 1 <= lots <= 20 and credit > 0:
                                pos = dict(kind="panic_sell", sign=-1, leg=leg, lots=lots, entry_v=credit,
                                           prev_v=credit, last_v=credit, open_d=d, eq_start=eq)
                                eq -= lots * 4.0
                    elif f.pct_1y > 0.80 and f.iv_pct < 0.30 and f.vrp < 0.03:
                        leg = pick_legs(day, S, "P", S * 0.98, S * 0.92, 25, 60)
                        if leg:
                            debit = leg["px1"] - leg["px2"]
                            risk_per_lot = debit * leg["mult"]
                            lots = int(np.floor(0.01 * eq / max(risk_per_lot, 1.0)))
                            if 1 <= lots <= 20 and debit > 0:
                                pos = dict(kind="hedge_buy", sign=+1, leg=leg, lots=lots, entry_v=debit,
                                           prev_v=debit, last_v=debit, open_d=d, eq_start=eq)
                                eq -= lots * 4.0
            last_dt = d
        print("%-7s（%s 起，%s）：期末权益 %.0f，期末持仓 %s"
              % (name, start_d.date(), opt_code, eq, "有" if pos else "无"))

    tr = pd.DataFrame(all_trades)
    pnl_s = pd.Series(daily_pnls).sort_index()
    port_ret = pnl_s / eq0
    nav_port = (1 + port_ret).cumprod()
    yrs = len(port_ret) / 244.0
    cagr = (nav_port.iloc[-1] ** (1 / yrs) - 1) * 100
    vol = port_ret.std() * np.sqrt(244) * 100
    sharpe = port_ret.mean() * 244 / (port_ret.std() * np.sqrt(244)) if port_ret.std() > 0 else np.nan
    mdd = (nav_port / nav_port.cummax() - 1).min() * 100
    print("\n== 极端位置期权组合（2016-12 ~ 2026-12，本金 100 万）==")
    print("  年化 %+.2f%% ｜ 夏普 %.2f ｜ 最大回撤 %.2f%% ｜ 期末权益 %.0f 元" % (cagr, sharpe, mdd, eq0 * nav_port.iloc[-1]))
    if len(tr):
        print("\n分标的/类型统计：")
        print(tr.groupby(["target", "kind"]).agg(次数=("pnl", "count"), 胜率=("pnl", lambda x: round((x > 0).mean() * 100, 1)),
              总盈亏=("pnl", "sum"), 平均单笔=("pnl", "mean"), 最差单笔=("pnl", "min")).round(1).to_string())
        tr["year"] = tr.close.str[:4]
        print("\n分年度已平仓盈亏（元）：", tr.groupby("year")["pnl"].sum().to_dict())
        print("\n全部交易明细：")
        print(tr.to_string(index=False))


if __name__ == "__main__":
    run_backtest()
