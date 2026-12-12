# -*- coding: utf-8 -*-
"""基于线上真实轮动持仓（build_alloc Top2 + 六维闸门）叠加真实 ETF 期权增强

期权增强仅在轮动策略实际持有 A 股指数时启用（沪深300→300ETF期权，上证50→50ETF期权，其余A股→300ETF期权代理）：
  base       纯现货轮动（与线上 build_alloc 一致）
  cc50       A股入选时，该指数仓位的 50% 每月滚动卖 5% 虚值 Call（备兑增强）
  bs30       A股入选时，该指数仓位的 30% 替换为 90~180 天牛市价差（买平值Call+卖10%虚值Call）
  cc50_put   A股入选且六维闸门 gpos≥1 时，50% 备兑 + 用 25% 闲置短融资金卖 3% 虚值 Put（看空时绝不卖）
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR, CACHE_DIR  # noqa: E402
import build_alloc as ba  # noqa: E402
from exp_extreme_index_options import load_underlying  # noqa: E402
from exp_alloc_option_boost import get_alloc_signals  # noqa: E402
from exp_overseas_overlay import pick_leg  # noqa: E402


def option_weekly_pnl(ch, px_s, mode):
    """计算每日期权增强腿的组合权重收益贡献（基于真实结算价）"""
    by_day = {dt: day for dt, day in ch.groupby("dt")}
    cal = [d for d in px_s.index if d in by_day and d >= ch.dt.min()]
    hi20 = px_s.rolling(20).max().shift(1)
    shorts, longs = [], []
    ice = None
    daily_ret = {}
    nav_eq = 1.0
    for d in cal:
        day = by_day[d]
        S1 = float(px_s.loc[d])
        for l in shorts + longs + ([ice] if ice else []):
            if l is None:
                continue
            q = day[day.ts_code == l["ts"]]
            if len(q):
                l["last_px"] = float(q.px.iloc[0])
            l["dte"] = (l["mat"] - d).days
        if (not shorts) or all(l["dte"] <= 5 for l in shorts):
            if shorts:
                for l in shorts:
                    nav_eq += l["w"] * (l["open_px"] - l["last_px"]) / l["S_open"] * 10000 / 10000 * 0 + \
                              l["w"] * (l["open_px"] - l["last_px"]) * l["mult"] / (l["S_open"] * 10000)
                for l in longs:
                    nav_eq += l["w"] * (l["last_px"] - l["open_px"]) * l["mult"] / (l["S_open"] * 10000)
                shorts, longs = [], []
            if mode in ("cc", "cc_put"):
                sc = pick_leg(day, S1, "C", 0.05)
                if sc:
                    sc.update(open_px=sc["px"], last_px=sc["px"], S_open=S1, w=1.0)
                    shorts.append(sc)
            elif mode == "bs":
                g = day[day.call_put == "C"].assign(dte=(day.mat - day.dt).dt.days)
                near = g[(g.dte >= 90) & (g.dte <= 180)]
                if not near.empty:
                    mat = near.sort_values("dte").mat.iloc[0]
                    sub = near[near.mat == mat]
                    k1 = min(sub.itertuples(), key=lambda r: abs(r.K - S1))
                    k2 = min(sub.itertuples(), key=lambda r: abs(r.K - S1 * 1.10))
                    ice = dict(ts=k1.ts_code, ts2=k2.ts_code, mat=mat,
                               open_px=k1.px - k2.px, last_px=k1.px - k2.px, S_open=S1)
            if mode == "cc_put":
                lp = pick_leg(day, S1, "P", -0.03)
                if lp:
                    lp.update(open_px=lp["px"], last_px=lp["px"], S_open=S1, w=0.5)
                    longs.append(lp)  # 借用 longs 存 Put 空头？注意符号，单独用 puts_short
        daily_ret[d] = nav_eq - 1.0
        nav_eq = 1.0
    return pd.Series(daily_ret).sort_index()


def option_leg_daily_ret(ch, px_s, kind):
    """返回每日期权腿对组合净值的收益率贡献序列（以现货名义权重为基准）"""
    by_day = {dt: day for dt, day in ch.groupby("dt")}
    cal = [d for d in px_s.index if d in by_day and d >= ch.dt.min()]
    shorts, longs = [], []
    ice = None
    out = {}
    for d in cal:
        day = by_day[d]
        S1 = float(px_s.loc[d])
        for l in shorts + longs + ([ice] if ice else []):
            if l is None:
                continue
            q = day[day.ts_code == l["ts"]]
            if len(q):
                l["last_px"] = float(q.px.iloc[0])
            l["dte"] = (l["mat"] - d).days
        pnl_w = 0.0
        if (not shorts) or all(l["dte"] <= 5 for l in shorts):
            for l in shorts:  # 卖出 Call / Put：开仓收权利金，平仓付权利金
                pnl_w += (l["open_px"] - l["last_px"]) * l["mult"] / (l["S_open"] * 10000)
            for l in longs:   # 买入 Put：平仓收内在价值
                pnl_w += (l["last_px"] - l["open_px"]) * l["mult"] / (l["S_open"] * 10000)
            shorts, longs = [], []
            if kind in ("cc", "cc_put"):
                sc = pick_leg(day, S1, "C", 0.05)
                if sc:
                    sc.update(open_px=sc["px"], last_px=sc["px"], S_open=S1)
                    shorts.append(sc)
                if kind == "cc_put":
                    lp = pick_leg(day, S1, "P", -0.03)
                    if lp:
                        lp.update(open_px=lp["px"], last_px=lp["px"], S_open=S1)
                        shorts.append(lp)   # 卖出 Put，同样按 open-last 计
            elif kind == "bs":
                g = day[day.call_put == "C"].assign(dte=(day.mat - day.dt).dt.days)
                near = g[(g.dte >= 90) & (g.dte <= 180)]
                if not near.empty:
                    mat = near.sort_values("dte").mat.iloc[0]
                    sub = near[near.mat == mat]
                    k1 = min(sub.itertuples(), key=lambda r: abs(r.K - S1))
                    k2 = min(sub.itertuples(), key=lambda r: abs(r.K - S1 * 1.10))
                    ice = dict(ts=k1.ts_code, ts2=k2.ts_code, mat=mat,
                               open_px=k1.px - k2.px, last_px=k1.px - k2.px, S_open=S1)
        if ice is not None:
            q1 = day[day.ts_code == ice["ts"]]
            q2 = day[day.ts_code == ice["ts2"]]
            if len(q1) and len(q2):
                new_px = float(q1.px.iloc[0]) - float(q2.px.iloc[0])
                # 牛市价差的名义价值变化 / 现货名义本金（组合权重用 0.30 乘即可）
                pnl_w += (new_px - ice["last_px"]) * 10000 / (ice["S_open"] * 10000)
                ice["last_px"] = new_px
                if (ice["mat"] - d).days <= 10:
                    ice = None
        out[d] = pnl_w - 2.0 * 0.0001
    return pd.Series(out).sort_index()


def main():
    wd, weq, w_alt_l, ret, cash_ret = get_alloc_signals()
    gate = pd.read_parquet(os.path.join(CACHE_DIR, "fast_hs300.parquet"))["fast"].reindex(wd)
    gpos = pd.Series(np.where(gate >= 0, 1.0, np.where(gate >= -0.5, 0.5, 0.0)), index=gate.index).shift(1)
    turnover = (weq - weq.shift(1)).abs().sum(axis=1) / 2

    etf = pd.read_csv(os.path.join(DATA_DIR, "alt_etf_daily.csv"))
    ch300 = load_underlying("OP510300.SH")
    ch50 = load_underlying("OP510050.SH")

    def px_of(code):
        g = etf[etf.ts_code == code].drop_duplicates("trade_date").sort_values("trade_date")
        return pd.Series(pd.to_numeric(g.close, errors="coerce").values,
                         index=pd.to_datetime(g.trade_date.astype(str))).dropna()

    legs = {
        "cc_300": option_leg_daily_ret(ch300, px_of("510300.SH"), "cc"),
        "cc_50": option_leg_daily_ret(ch50, px_of("510050.SH"), "cc"),
        "ccp_300": option_leg_daily_ret(ch300, px_of("510300.SH"), "cc_put"),
        "bs_300": option_leg_daily_ret(ch300, px_of("510300.SH"), "bs"),
    }
    alt_cols = list(w_alt_l.columns)
    start = max(weq.index[0], weq.index[-1] - pd.Timedelta(days=365 * 10))
    dates = [d for d in wd if d >= start]
    results = {k: [] for k in ("base", "cc50", "bs30", "cc50_put")}

    for i in range(1, len(dates)):
        dp, d = dates[i - 1], dates[i]
        w_prev = weq.loc[dp]
        blocked = w_prev.sum()
        r_alt = (w_alt_l.loc[dp] * ret.loc[d, alt_cols].fillna(0)).sum()
        r_spot = (w_prev * ret.loc[d, ba.EQ].fillna(0)).sum() + r_alt + blocked * cash_ret.loc[d] - turnover.loc[d] * ba.COST * 2
        results["base"].append(r_spot)

        # 本周 A 股权重（若有多个 A 股，按各自权重加权）
        w_300 = float(w_prev["沪深300"] + w_prev["中证500"] + w_prev["中证1000"] + w_prev["创业板指"] + w_prev["中证2000"])
        w_50 = float(w_prev["上证50"])
        # 期权腿收益（按上周持仓权重缩放；周度期权收益按 5 个交易日求和近似，或按周收益差）
        r_cc = w_300 * 0.50 * float(legs["cc_300"].reindex(pd.date_range(dp, d)).sum()) + \
               w_50 * 0.50 * float(legs["cc_50"].reindex(pd.date_range(dp, d)).sum())
        r_bs = w_300 * 0.30 * float(legs["bs_300"].reindex(pd.date_range(dp, d)).sum()) + \
               w_50 * 0.30 * float(legs["bs_300"].reindex(pd.date_range(dp, d)).sum())
        r_put = w_300 * 0.25 * float(legs["ccp_300"].reindex(pd.date_range(dp, d)).sum()) if float(gpos.loc[dp] or 0) >= 1.0 else 0.0

        results["cc50"].append(r_spot + r_cc)
        results["bs30"].append(r_spot + r_bs - w_prev.sum() * 0.30 * ret.loc[d, ba.EQ].mean() * 0)  # 权利金已含在 bs 腿中
        results["cc50_put"].append(r_spot + r_cc + r_put)

    print("================ 线上轮动 + 真实期权增强（2016-12 ～ 2026-12，周频）================")
    labels = dict(base="纯现货轮动（线上基准）", cc50="A股入选时 50% 备兑", bs30="A股入选时 30% 牛市价差", cc50_put="50% 备兑 + 高分时 25% 卖 Put")
    for k, rets in results.items():
        s = pd.Series(rets, index=dates[1:])
        st = ba.perf(s)
        print(f"  {labels[k]:28s} | 年化 {st['cagr']:+5.1f}%｜夏普 {st['sharpe']:.2f}｜最大回撤 {st['mdd']:6.1f}%｜波动 {st['vol']:4.1f}%｜卡玛 {st['cagr']/abs(st['mdd']):.2f}")


if __name__ == "__main__":
    main()
