# -*- coding: utf-8 -*-
"""个股策略实验：以板块两层轮动信号（主线 Top1）为闸门，在主线内精选 Top5 个股。
股票成本：佣金+印花税+滑点，单边按换手扣 0.10%（满仓换仓来回 0.20%），显著高于 ETF。
"""
import os
import sys
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import CACHE_DIR, INDEX_CSV, PANEL_PARQUET, STOCK_BASIC_CSV  # noqa: E402
from theme_map import industry_to_theme  # noqa: E402
import build_sector_strat as B  # noqa: E402

STOCK_COST = 0.001  # 单边 0.10%（佣金万2.5 + 卖出印花税万5~千1 + 滑点）


def load_stock_panel():
    sb = pd.read_csv(STOCK_BASIC_CSV, usecols=["ts_code", "name", "industry", "list_date", "market"])
    sb["theme"] = sb["industry"].map(industry_to_theme)
    sb = sb[sb["theme"] != "其他"]
    df = pq.read_table(PANEL_PARQUET, columns=["date", "ticker", "close", "open", "volume", "amount", "total_mv"]).to_pandas()
    df["date"] = pd.to_datetime(df["date"])
    df = df.merge(sb, left_on="ticker", right_on="ts_code", how="inner")
    df = df.sort_values(["ticker", "date"])
    df["ret"] = df.groupby("ticker")["close"].pct_change(fill_method=None)
    df["bar_n"] = df.groupby("ticker").cumcount()
    df["amt20_yi"] = df.groupby("ticker")["amount"].transform(lambda s: s.rolling(20, min_periods=15).median() / 1e8)
    # 个股相对沪深300的 120 日与 20 日动量（个股自身复权净值）
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")["沪深300"].dropna()
    px = px[px > 0]
    b_nav = (1 + px.pct_change(fill_method=None).fillna(0)).cumprod()
    df["b_nav"] = df["date"].map(b_nav).ffill()
    df["s_nav"] = (1 + df["ret"].fillna(0)).groupby(df["ticker"]).cumprod()
    df["rel"] = df["s_nav"] / df["b_nav"]
    df["r120"] = df["rel"] / df.groupby("ticker")["rel"].shift(120) - 1
    df["r20"] = df["rel"] / df.groupby("ticker")["rel"].shift(20) - 1
    return df, px


def perf(r_s, dates):
    ns = (1 + r_s).cumprod()
    yrs = (dates[-1] - dates[0]).days / 365.25
    cagr = (ns.iloc[-1] ** (1 / yrs) - 1) * 100
    mdd = (ns / ns.cummax() - 1).min() * 100
    sh = r_s.mean() / r_s.std() * np.sqrt(252)
    return cagr, mdd, sh, cagr / abs(mdd), ns


def run():
    cal, ret_t, amt_t, hyb_ret, is_etf, etf_c, sig_t, sig_g, rel_t, rel_g, b_nav = B.load_inputs()
    sub_cal = cal[cal >= "2017-01-06"]
    fri = [d for d in pd.Series(sub_cal, index=sub_cal).resample("W-FRI").last().dropna()]
    fri_set = set(fri)

    print("加载个股面板并计算动量（约 15 秒）...")
    df, px = load_stock_panel()
    # 上市满120日、当日未停牌、20日日均额≥0.5亿、剔除北交所
    ok = (df["bar_n"] >= 120) & (df["volume"] > 0) & (df["amt20_yi"] >= 0.5) & (~df["market"].isin(["北交所"]))
    df = df[ok & df["r120"].notna() & df["r20"].notna()]

    # 预生成周五选股名单：{date: {mode: {ticker: weight}}}
    plans = {m: {} for m in ["cap5_eq", "cap5_mv", "mom5_eq", "mom3_w", "sub_3_2", "sub_mom3_2"]}
    fri_sub = [d for d in fri if d >= sub_cal[0]]
    df_fri = df[df["date"].isin(fri_sub)]
    for dt, g in df_fri.groupby("date"):
        mt = sig_t.loc[dt].dropna().idxmax()
        gs = g[g["theme"] == mt].copy()
        if len(gs) < 5:
            continue
        gs["mom_sc"] = 0.8 * gs["r120"].rank(pct=True) + 0.2 * gs["r20"].rank(pct=True)
        c5 = gs.nlargest(5, "total_mv")
        plans["cap5_eq"][dt] = {t: 0.2 for t in c5["ticker"]}
        plans["cap5_mv"][dt] = dict(zip(c5["ticker"], c5["total_mv"] / c5["total_mv"].sum()))
        m5 = gs.nlargest(5, "mom_sc")
        plans["mom5_eq"][dt] = {t: 0.2 for t in m5["ticker"]}
        m3 = gs.nlargest(3, "mom_sc")
        plans["mom3_w"][dt] = dict(zip(m3["ticker"], [0.5, 0.3, 0.2]))
        # 细分 60/40：在主线内前2细分中分别选市值前3 + 前2
        cand = [grp for grp, th_name in B.GROUP_TO_THEME.items() if th_name == mt]
        top_sub = sig_g.loc[dt, cand].dropna().nlargest(2)
        if len(top_sub) >= 1:
            inds0 = B.GROUP_TO_IND[top_sub.index[0]]
            s0 = gs[gs["industry"].isin(inds0)].nlargest(3, "total_mv")
            w0 = {t: 0.6 / 3 for t in s0["ticker"]}
            if len(top_sub) > 1:
                inds1 = B.GROUP_TO_IND[top_sub.index[1]]
                s1 = gs[gs["industry"].isin(inds1)].nlargest(2, "total_mv")
                for t in s1["ticker"]:
                    w0[t] = 0.2
            if len(w0) >= 3:
                plans["sub_3_2"][dt] = w0
            # 细分内动量 3 + 2
            m0 = gs[gs["industry"].isin(inds0)].nlargest(3, "mom_sc")
            wm = {t: 0.2 for t in m0["ticker"]}
            if len(top_sub) > 1:
                m1 = gs[gs["industry"].isin(inds1)].nlargest(2, "mom_sc")
                for t in m1["ticker"]:
                    wm[t] = 0.2
            if len(wm) >= 3:
                plans["sub_mom3_2"][dt] = wm

    # 日度收益矩阵查询加速
    ret_piv = df.pivot(index="date", columns="ticker", values="ret").reindex(sub_cal).fillna(0)
    labels = {
        "cap5_eq": "主线内 市值Top5 等权",
        "cap5_mv": "主线内 市值Top5 市值加权",
        "mom5_eq": "主线内 动量Top5 等权",
        "mom3_w": "主线内 动量Top3 (50/30/20)",
        "sub_3_2": "细分60/40 → 市值3+2只",
        "sub_mom3_2": "细分60/40 → 动量3+2只",
    }
    print("\n=== 个股策略回测（2017-01 ~ 2026-12，周频，单边千1/来回千2）===")
    for mode, label in labels.items():
        w_cur = {}
        rl = []
        turn_sum = 0.0
        for dt in sub_cal:
            if w_cur:
                rp = sum(wt * float(ret_piv.loc[dt, t]) for t, wt in w_cur.items() if t in ret_piv.columns)
            else:
                rp = 0.0
            if dt in fri_set and dt in plans[mode]:
                w_new = plans[mode][dt]
                turn = sum(abs(w_new.get(t, 0) - w_cur.get(t, 0)) for t in set(w_new) | set(w_cur)) / 2.0
                rp -= turn * STOCK_COST * 2
                turn_sum += turn
                w_cur = w_new
            rl.append(rp)
        rs = pd.Series(rl, index=sub_cal)
        cagr, mdd, sh, calmar, ns = perf(rs, sub_cal)
        yrs = (sub_cal[-1] - sub_cal[0]).days / 365.25
        oos = rs.loc["2022-01-01":]
        oc, om, osh, ocal, _ = perf(oos, oos.index)
        print("%-28s | 年化 %+6.2f%% 回撤 %6.2f%% 夏普 %.2f 卡玛 %.2f | 22后 %+6.2f%% / %.2f%% | 年换手 %4.1f倍" % (
            label, cagr, mdd, sh, calmar, oc, om, turn_sum / yrs))
        if mode in ("cap5_eq", "mom5_eq"):
            print("   逐年:", " ".join("%d:%+.0f%%" % (y, ((1 + rs[rs.index.year == y]).prod() - 1) * 100) for y in range(2017, 2027)))

    # 最新一期持仓
    last_dt = max(plans["cap5_eq"].keys())
    print("\n最新(%s) 主线=%s 的 Top5 个股:" % (last_dt.date(), sig_t.loc[last_dt].idxmax()))
    sb = pd.read_csv(STOCK_BASIC_CSV).set_index("ts_code")
    for mode in ["cap5_eq", "mom5_eq", "sub_3_2"]:
        names = ["%s(%s %.0f%%)" % (sb.loc[t, "name"], t.split(".")[0], w * 100) for t, w in plans[mode][last_dt].items()]
        print("  %-12s %s" % (labels[mode], "、".join(names)))


if __name__ == "__main__":
    run()
