# -*- coding: utf-8 -*-
"""板块两层策略第一层「进攻得分」参数稳健性检验（不修改线上策略）。

检验维度：
  1. 长/短窗口组合：(60,20) (120,10) (120,20) (120,60) (180,20) (250,20) (250,60) 及单窗口
  2. 长短权重配比：(1,0) (0.8,0.2) (0.6,0.4) (0.5,0.5) (0.2,0.8) (0,1)
  3. 主线集中度：Top1 单主线 vs Top2 主线（各自主线第1细分 60/40）
回测口径与 build_sector_strat.py 完全一致：周五收盘成交、单边万五、细分 Top2 60/40、不足2个细分余仓0收益。
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import build_sector_strat as B  # noqa: E402


def run_bt(cal, hyb_ret, sig_t, sig_g, top_m=1):
    sub_cal = cal[cal >= "2017-01-06"]
    fri = [d for d in pd.Series(sub_cal, index=sub_cal).resample("W-FRI").last().dropna()]
    fri_set = set(fri)
    w_cur = {}
    r_list, turn_list = [], []
    for dt in sub_cal:
        r_p = sum(wt * float(hyb_ret.loc[dt, g]) for g, wt in w_cur.items()) if w_cur else 0.0
        if dt in fri_set:
            rk = sig_t.loc[dt].dropna().sort_values(ascending=False)
            if not len(rk):
                r_list.append(r_p)
                continue
            if top_m == 1:
                mt = rk.index[0]
                cand = [g for g, th_name in B.SUB_TO_THEME.items() if th_name == mt]
                s = sig_g.loc[dt, cand].dropna().nlargest(2)
                w_new = {g: float(wt) for g, wt in zip(s.index, B.SUB_WEIGHTS)}
            else:
                # Top2 主线：各取细分第 1 名，权重 60% / 40%
                m1, m2 = rk.index[:2]
                g1 = [g for g, th_name in B.SUB_TO_THEME.items() if th_name == m1]
                g2 = [g for g, th_name in B.SUB_TO_THEME.items() if th_name == m2]
                s1 = sig_g.loc[dt, g1].dropna().nlargest(1)
                s2 = sig_g.loc[dt, g2].dropna().nlargest(1)
                w_new = {}
                if len(s1):
                    w_new[s1.index[0]] = 0.6
                if len(s2):
                    w_new[s2.index[0]] = w_new.get(s2.index[0], 0) + 0.4
            turn = sum(abs(w_new.get(g, 0) - w_cur.get(g, 0)) for g in set(w_new) | set(w_cur)) / 2.0
            if turn > 0.005:
                r_p -= turn * B.COST * 2
            turn_list.append(turn)
            w_cur = w_new
        r_list.append(r_p)
    r_s = pd.Series(r_list, index=sub_cal)
    nav = (1 + r_s).cumprod()
    st = B.perf_detail(nav, r_s, sub_cal)
    yrs = (sub_cal[-1] - sub_cal[0]).days / 365.25
    st["turnover"] = round(float(np.sum(turn_list) / yrs), 1)
    pre = r_s.loc["2017-01-01":"2021-12-31"]
    post = r_s.loc["2022-01-01":]
    st["pre_cagr"] = B.perf_detail((1 + pre).cumprod(), pre, pre.index)["cagr"]
    st["post_cagr"] = B.perf_detail((1 + post).cumprod(), post, post.index)["cagr"]
    st["post_mdd"] = B.perf_detail((1 + post).cumprod(), post, post.index)["mdd"]
    return st


def make_sig(rel, w_l, w_s, a, b):
    return (a * (rel / rel.shift(w_l) - 1).rank(axis=1, pct=True)
            + b * (rel / rel.shift(w_s) - 1).rank(axis=1, pct=True)) * 100


def main():
    cal, ret_t, amt_t, hyb_ret, is_etf, etf_c, sig_t0, sig_g0, rel_t, rel_g, b_nav = B.load_inputs()
    print("=== 基准线上参数：80%×120日 + 20%×20日，主线 Top1 ===")
    base = run_bt(cal, hyb_ret, sig_t0, sig_g0, 1)
    print("年化 %+.2f%% ｜ 回撤 %.2f%% ｜ 夏普 %.2f ｜ 卡玛 %.2f ｜ 换手 %.1f ｜ 17-21 %+.2f%% ｜ 22-26 %+.2f%%（回撤 %.2f%%）" % (
        base["cagr"], base["mdd"], base["sharpe"], base["calmar"], base["turnover"],
        base["pre_cagr"], base["post_cagr"], base["post_mdd"]))

    print("\n--- 1. 窗口与权重网格（主线 Top1）---")
    print("%-22s | %7s %7s %6s %6s | %9s %9s %8s" % (
        "参数(长,短,长权)", "年化", "回撤", "夏普", "换手", "17-21年化", "22-26年化", "22-26回撤"))
    rows = []
    for w_l in [60, 120, 180, 250]:
        for w_s in [10, 20, 60]:
            if w_s >= w_l:
                continue
            for a in [1.0, 0.8, 0.6, 0.4, 0.2, 0.0]:
                b = round(1.0 - a, 2)
                st = run_bt(cal, hyb_ret, make_sig(rel_t, w_l, w_s, a, b), make_sig(rel_g, w_l, w_s, a, b), 1)
                tag = "%d/%d日 %.0f:%.0f" % (w_l, w_s, a * 100, b * 100)
                mark = " ◀线上" if (w_l, w_s, a) == (120, 20, 0.8) else ""
                print("%-22s | %+6.2f%% %6.2f%% %6.2f %6.1f | %+8.2f%% %+8.2f%% %7.2f%%%s" % (
                    tag, st["cagr"], st["mdd"], st["sharpe"], st["turnover"],
                    st["pre_cagr"], st["post_cagr"], st["post_mdd"], mark))
                rows.append(dict(tag=tag, **st))

    print("\n--- 2. 单窗口动量（无短周期项）---")
    for w in [20, 60, 120, 180, 250]:
        st = run_bt(cal, hyb_ret,
                    (rel_t / rel_t.shift(w) - 1).rank(axis=1, pct=True) * 100,
                    (rel_g / rel_g.shift(w) - 1).rank(axis=1, pct=True) * 100, 1)
        print("纯 %3d 日相对动量 Top1   | %+6.2f%% %6.2f%% %6.2f %6.1f | %+8.2f%% %+8.2f%% %7.2f%%" % (
            w, st["cagr"], st["mdd"], st["sharpe"], st["turnover"], st["pre_cagr"], st["post_cagr"], st["post_mdd"]))

    print("\n--- 3. 主线 Top1 vs Top2（同一信号下细分执行方式对比）---")
    for top_m in [1, 2]:
        st = run_bt(cal, hyb_ret, sig_t0, sig_g0, top_m)
        print("主线 Top%d                 | %+6.2f%% %6.2f%% %6.2f %6.1f | %+8.2f%% %+8.2f%% %7.2f%%" % (
            top_m, st["cagr"], st["mdd"], st["sharpe"], st["turnover"], st["pre_cagr"], st["post_cagr"], st["post_mdd"]))


if __name__ == "__main__":
    main()
