# -*- coding: utf-8 -*-
"""实验：经典海龟策略在申万二级行业上的运用（2010-01 ~ 2026-11）

标准海龟规则（日线计算，周频调仓以降低行业指数交易成本）：
  - 入场：收盘价突破过去 55 日最高价（S2）或 20 日最高价（S1）
  - 离场：收盘价跌破过去 20 日最低价（S2）或 10 日最低价（S1），或跌破入场后最高收盘 − 2×ATR20
  - 组合：
      A. 全信号等权：持有所有处于海龟多头状态的行业，周频等权；无信号持现金（短融ETF）
      B. 强度 Top5：处于多头状态的行业中，按 (收盘 − 55日最低) / ATR20 选前 5 等权
  - 基准：82 行业等权买入持有
"""
import glob
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR  # noqa: E402
from exp_gf_industry_rotation import REPORT82, load_industry_close  # noqa: E402


def load_ohlc():
    cls = pd.read_parquet(glob.glob(os.path.join(DATA_DIR, "ml_data", "index_classify", "*"))[0])
    l2 = cls[cls.level == "L2"][["index_code", "industry_name"]]
    name_map = dict(zip(l2.index_code.str.split(".").str[0], l2.industry_name))
    h, l = {}, {}
    for code, nm in name_map.items():
        if nm not in REPORT82:
            continue
        d = pd.read_parquet(os.path.join(DATA_DIR, "ml_data", "sw_l2_daily", code + ".parquet"))
        idx = pd.to_datetime(d["日期"])
        h[nm] = pd.Series(pd.to_numeric(d["最高"], errors="coerce").values, index=idx)
        l[nm] = pd.Series(pd.to_numeric(d["最低"], errors="coerce").values, index=idx)
    return pd.DataFrame(h).sort_index()[REPORT82], pd.DataFrame(l).sort_index()[REPORT82]


def turtle_state(hi, lo, cl, win_in, win_out):
    hh = hi.shift(1).rolling(win_in).max()
    ll = lo.shift(1).rolling(win_out).min()
    tr = pd.DataFrame(np.maximum.reduce([(hi - lo).values, (hi - cl.shift(1)).abs().values,
                                         (lo - cl.shift(1)).abs().values]), index=cl.index, columns=cl.columns)
    atr = tr.rolling(20).mean()
    states, peaks = pd.DataFrame(0, index=cl.index, columns=cl.columns), pd.DataFrame(0.0, index=cl.index, columns=cl.columns)
    arr_hh, arr_ll, arr_cl = hh.values, ll.values, cl.values
    st, pk = states.values, peaks.values
    for i in range(len(cl)):
        prev_st = st[i - 1] if i > 0 else np.zeros(cl.shape[1])
        prev_pk = pk[i - 1] if i > 0 else np.zeros(cl.shape[1])
        c = arr_cl[i]
        up = (prev_st == 0) & (c > arr_hh[i])
        new_st = np.where(c < arr_ll[i], 0, prev_st)
        new_st = np.where(up, 1, new_st)
        new_pk = np.where(new_st == 1, np.maximum(np.where(prev_st == 1, prev_pk, c), c), 0.0)
        stop = new_st == 1
        stop &= c < (new_pk - 2 * atr.values[i])
        new_st = np.where(stop, 0, new_st)
        st[i] = new_st
        pk[i] = new_pk
    return pd.DataFrame(st, index=cl.index, columns=cl.columns), atr


def perf(x):
    x = x.dropna()
    nav = (1 + x).cumprod()
    yrs = len(x) / 52.0
    cagr = nav.iloc[-1] ** (1 / yrs) - 1
    vol = x.std() * np.sqrt(52)
    mdd = (nav / nav.cummax() - 1).min()
    return dict(cagr=round(cagr * 100, 2), sharpe=round(x.mean() * 52 / vol, 2),
                mdd=round(mdd * 100, 2), vol=round(vol * 100, 2), win=round((x > 0).mean() * 100, 1))


def main():
    cl = load_industry_close()[REPORT82].sort_index().loc["2008-01-01":"2026-11-30"]
    hi, lo = load_ohlc()
    hi, lo = hi.reindex(cl.index), lo.reindex(cl.index)
    # 周频收益（周五收盘）
    wk_cl = cl.resample("W-FRI").last()
    wk_ret = wk_cl.pct_change(fill_method=None)
    bench = wk_ret.mean(axis=1)
    etf = pd.read_csv(os.path.join(DATA_DIR, "alt_etf_daily.csv"), usecols=["ts_code", "trade_date", "pct_chg"])
    etf["trade_date"] = pd.to_datetime(etf["trade_date"].astype(str))
    cg = etf[etf.ts_code == "511360.SH"].drop_duplicates("trade_date").sort_values("trade_date")
    cash_w = (1 + cg.set_index("trade_date")["pct_chg"].astype(float).fillna(0) / 100).cumprod() \
        .resample("W-FRI").last().reindex(wk_cl.index).ffill().pct_change(fill_method=None).fillna(0)

    for label, wi, wo in [("海龟 S2（55日突破/20日离场）", 55, 20), ("海龟 S1（20日突破/10日离场）", 20, 10)]:
        st, atr = turtle_state(hi, lo, cl, wi, wo)
        wk_st = st.resample("W-FRI").last().reindex(wk_cl.index).fillna(0)
        wk_atr = atr.resample("W-FRI").last().reindex(wk_cl.index)
        strength = (wk_cl - wk_cl.rolling(55).min()) / wk_atr.replace(0, np.nan)
        out = {"all": [], "top5": []}
        for i in range(1, len(wk_cl)):
            active = wk_st.iloc[i - 1]
            w_all = (active / active.sum()) if active.sum() > 0 else None
            r_all = (w_all * wk_ret.iloc[i]).sum() if w_all is not None else cash_w.iloc[i]
            s = strength.iloc[i - 1][active > 0].dropna().nlargest(5).index
            r_top5 = wk_ret.iloc[i][s].mean() if len(s) else cash_w.iloc[i]
            # 周频调仓成本：双边万五 × 权重变动
            out["all"].append(r_all - (w_chg_cost(wk_st, i) if w_all is not None else 0))
            out["top5"].append(r_top5)
        idx = wk_cl.index[1:]
        for k, tag in [("all", "全信号等权"), ("top5", "强度Top5等权")]:
            ser = pd.Series(out[k], index=idx)
            print("\n== %s · %s ==" % (label, tag))
            for p_label, sub in [("2010-01~2026-11", ser.loc["2010-01-01":]),
                                 ("2016-04~2026-11", ser.loc["2016-04-01":]),
                                 ("2016-04~2022-01（研报窗口）", ser.loc["2016-04-01":"2022-01-31"])]:
                b = bench.loc[sub.index]
                print("  %-26s %s | 同期基准年化 %.2f%% 回撤 %.2f%%"
                      % (p_label, perf(sub), perf(b)["cagr"], perf(b)["mdd"]))
        print("  平均持仓行业数（全信号）：%.1f / 82" % (wk_st.loc["2010-01-01":].sum(axis=1).mean()))


def w_chg_cost(wk_st, i):
    prev = wk_st.iloc[i - 2] if i >= 2 else pd.Series(0, index=wk_st.columns)
    cur = wk_st.iloc[i - 1]
    wp = prev / prev.sum() if prev.sum() > 0 else prev
    wc = cur / cur.sum() if cur.sum() > 0 else cur
    return (wc - wp).abs().sum() / 2 * 0.001


if __name__ == "__main__":
    main()
