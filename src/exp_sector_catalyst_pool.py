# -*- coding: utf-8 -*-
"""「多候选主线 + 去弱留强 + 催化确认」可行性回测（不修改线上策略）。

以可回测的本地数据作为「持续产业催化」代理：
  - 广度扩散：主题内等权 20 日收益 > 市值加权 20 日收益（产业链普涨而非单只权重股拉抬）
  - 拥挤过滤：融资买入占比 marg_buy20 处于横截面后 30%（剔除杠杆资金过热主线）
对比：
  A. 线上 Top1 周频
  B. Top2 主线等权周频（无缓冲）
  C. Top3 候选池 + 持有 2 条主线 + 去弱留强（跌出前4 或 20日相对强度转负才换出）
  D. C + 广度扩散确认（优先选等权20日收益 > 加权20日收益的主线）
  E. C + 融资拥挤过滤（剔除 marg_buy20 最高 30%）
  F. 核心-卫星：60% Top1 主线（细分Top2 60/40）+ 40% 第二条「去弱留强」主线（细分Top1）
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import CACHE_DIR  # noqa: E402
import build_sector_strat as B  # noqa: E402


def sub_weights(sig_g_row, theme, topn=2):
    cand = [g for g, th in B.SUB_TO_THEME.items() if th == theme]
    s = sig_g_row.reindex(cand).dropna().nlargest(topn)
    if topn == 1:
        return {s.index[0]: 1.0} if len(s) else {}
    return {g: float(wt) for g, wt in zip(s.index, B.SUB_WEIGHTS)}


def run_mode(mode, cal, hyb_ret, sig_t, sig_g, rel_t, breadth_ok, crowd_ok):
    sub_cal = cal[cal >= "2017-01-06"]
    fri = [d for d in pd.Series(sub_cal, index=sub_cal).resample("W-FRI").last().dropna()]
    fri_set = set(fri)
    w_cur = {}
    r_list, turn_list = [], []
    held_themes = []
    rs20 = rel_t / rel_t.shift(20) - 1

    for dt in sub_cal:
        r_p = sum(wt * float(hyb_ret.loc[dt, g]) for g, wt in w_cur.items()) if w_cur else 0.0
        if dt in fri_set:
            rk = sig_t.loc[dt].dropna().sort_values(ascending=False)
            sg = sig_g.loc[dt]
            w_new = {}
            if mode == "A_top1":
                if len(rk):
                    w_new = sub_weights(sg, rk.index[0], 2)
            elif mode == "B_top2_eq":
                for mt in rk.index[:2]:
                    for g, wt in sub_weights(sg, mt, 1).items():
                        w_new[g] = w_new.get(g, 0) + 0.5 * wt
            elif mode in ("C_buffer", "D_breadth", "E_crowd"):
                # 去弱：已持有主线跌出前4 或 20日相对强度 < -1% → 剔除
                kept = [t for t in held_themes if t in rk.index[:4] and rs20.loc[dt, t] > -0.01]
                pool = list(rk.index[:5])
                if mode == "D_breadth":
                    pool = [t for t in pool if breadth_ok.loc[dt, t]] + [t for t in pool if not breadth_ok.loc[dt, t]]
                elif mode == "E_crowd":
                    pool = [t for t in pool if crowd_ok.loc[dt, t]] + [t for t in pool if not crowd_ok.loc[dt, t]]
                new_held = list(kept)
                for t in pool:
                    if len(new_held) >= 2:
                        break
                    if t not in new_held:
                        new_held.append(t)
                held_themes = new_held
                for t in new_held:
                    for g, wt in sub_weights(sg, t, 1).items():
                        w_new[g] = w_new.get(g, 0) + 0.5 * wt
            elif mode == "F_core_sat":
                if len(rk):
                    for g, wt in sub_weights(sg, rk.index[0], 2).items():
                        w_new[g] = w_new.get(g, 0) + 0.6 * wt
                    kept = [t for t in held_themes if t in rk.index[:4] and rs20.loc[dt, t] > -0.01 and t != rk.index[0]]
                    pool = [rk.index[1]] + [t for t in rk.index[2:5] if t != rk.index[0]]
                    sat = kept[0] if kept else next((t for t in pool if breadth_ok.loc[dt, t]), pool[0])
                    held_themes = [sat]
                    for g, wt in sub_weights(sg, sat, 1).items():
                        w_new[g] = w_new.get(g, 0) + 0.4 * wt
            turn = sum(abs(w_new.get(g, 0) - w_cur.get(g, 0)) for g in set(w_new) | set(w_cur)) / 2.0
            if turn > 0.005:
                r_p -= turn * B.COST * 2
            turn_list.append(turn)
            w_cur = w_new
        r_list.append(r_p)

    r_s = pd.Series(r_list, index=sub_cal)
    st = B.perf_detail((1 + r_s).cumprod(), r_s, sub_cal)
    yrs = (sub_cal[-1] - sub_cal[0]).days / 365.25
    st["turnover"] = round(float(np.sum(turn_list) / yrs), 1)
    pre, post = r_s.loc[:"2021-12-31"], r_s.loc["2022-01-01":]
    st["pre_cagr"] = B.perf_detail((1 + pre).cumprod(), pre, pre.index)["cagr"]
    pst = B.perf_detail((1 + post).cumprod(), post, post.index)
    st["post_cagr"], st["post_mdd"] = pst["cagr"], pst["mdd"]
    return st


def main():
    cal, ret_t, amt_t, hyb_ret, is_etf, etf_c, sig_t, sig_g, rel_t, rel_g, b_nav = B.load_inputs()
    th = pd.read_parquet(os.path.join(CACHE_DIR, "theme_daily.parquet"))
    th["date"] = pd.to_datetime(th["date"])
    eq20 = (1 + th.pivot(index="date", columns="theme", values="ret_equal").reindex(cal).fillna(0)).rolling(20).apply(np.prod, raw=True) - 1
    mv20 = rel_t / rel_t.shift(20) - 1
    breadth_ok = (eq20 > mv20).reindex(cal).fillna(False)
    crowd_df = pd.read_parquet(os.path.join(CACHE_DIR, "new_factors", "untapped_sector_panel.parquet"))
    crowd_df["date"] = pd.to_datetime(crowd_df["date"])
    mb = crowd_df.pivot(index="date", columns="theme", values="marg_buy20").reindex(cal).ffill()
    crowd_ok = mb.lt(mb.quantile(0.7, axis=1), axis=0).reindex(cal).fillna(False)

    print("%-42s | %7s %7s %6s %6s | %9s %9s %8s" % (
        "模式", "年化", "回撤", "夏普", "换手", "17-21年化", "22-26年化", "22-26回撤"))
    for mode in ["A_top1", "B_top2_eq", "C_buffer", "D_breadth", "E_crowd", "F_core_sat"]:
        st = run_mode(mode, cal, hyb_ret, sig_t, sig_g, rel_t, breadth_ok, crowd_ok)
        print("%-42s | %+6.2f%% %6.2f%% %6.2f %6.1f | %+8.2f%% %+8.2f%% %7.2f%%" % (
            mode, st["cagr"], st["mdd"], st["sharpe"], st["turnover"],
            st["pre_cagr"], st["post_cagr"], st["post_mdd"]))


if __name__ == "__main__":
    main()
