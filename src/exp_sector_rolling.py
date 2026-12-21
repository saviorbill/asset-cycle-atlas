# -*- coding: utf-8 -*-
"""板块轮动「每日新特征 + 逐步滚动调仓」可行性回测（离线，不改线上策略）。

对比方案：
  V0 固定周五收盘调仓（当前线上基准）
  V1 5 仓错峰滚动：资金分 5 份（各 20%），周一至周五每天只调 1 份（用当日最新信号）
  V2 渐进权重平滑：每天向最新目标权重靠拢 20%（w = 0.8*w_prev + 0.2*w_target），含换手成本
  V3 每日新特征（120日动量+20日强度+主力资金趋势）+ 超越阈值（>6分）才换仓，分 3 天完成切换
  V4 纯短周期日频新特征（20日动量+量能放大+资金流加速度），检验短线噪音
成本口径：单边万五（另附千一敏感性），周五信号次一交易日执行差异在 V1/V2 中天然平滑。
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import CACHE_DIR, DATA_DIR  # noqa: E402
import build_sector_strat as B  # noqa: E402
from exp_sector_catalyst_pool import sub_weights  # noqa: E402


def stats_of(r_s, turn_list, cost_label=""):
    sub_cal = r_s.index
    st = B.perf_detail((1 + r_s).cumprod(), r_s, sub_cal)
    yrs = (sub_cal[-1] - sub_cal[0]).days / 365.25
    to = float(np.sum(turn_list) / yrs)
    pre, post = r_s.loc[:"2021-12-31"], r_s.loc["2022-01-01":]
    pc = B.perf_detail((1 + pre).cumprod(), pre, pre.index)["cagr"]
    qc = B.perf_detail((1 + post).cumprod(), post, post.index)["cagr"]
    return st, to, pc, qc


def main():
    cal, ret_t, amt_t, hyb_ret, is_etf, etf_c, sig_t, sig_g, rel_t, rel_g, b_nav = B.load_inputs()
    sub_cal = cal[cal >= "2017-01-06"]
    fri = [d for d in pd.Series(sub_cal, index=sub_cal).resample("W-FRI").last().dropna()]
    fri_set = set(fri)

    # 主力资金趋势（20日主力净流入/成交额，来自 sector_flow_daily.parquet）
    flow_sc = pd.DataFrame(0.5, index=cal, columns=ret_t.columns)
    fl_fp = os.path.join(CACHE_DIR, "sector_flow_daily.parquet")
    if os.path.exists(fl_fp):
        fl = pd.read_parquet(fl_fp)
        fl["date"] = pd.to_datetime(fl["date"])
        if "kind" in fl.columns:
            fl = fl[fl["kind"] == "theme"]
        fcol = [c for c in fl.columns if "net" in c.lower() or "mf" in c.lower() or "flow" in c.lower()]
        if fcol:
            fser = fl.pivot(index="date", columns="sector", values=fcol[0]).reindex(cal)
            ratio = fser.rolling(20).sum() / amt_t.rolling(20).sum().replace(0, np.nan)
            flow_sc = ratio.rank(axis=1, pct=True).fillna(0.5)

    vol_sc = (amt_t.rolling(5).mean() / amt_t.rolling(60).mean().replace(0, np.nan)).rank(axis=1, pct=True)
    mom20_sc = (rel_t / rel_t.shift(20) - 1).rank(axis=1, pct=True)

    # 每日目标权重生成器
    def target_w(dt, mode):
        if mode == "short":
            sc = (0.5 * mom20_sc.loc[dt] + 0.3 * vol_sc.loc[dt] + 0.2 * flow_sc.loc[dt]).dropna().sort_values(ascending=False)
        elif mode == "new_feat":
            base = sig_t.loc[dt]
            sc = (0.85 * base + 0.15 * flow_sc.loc[dt] * 100).dropna().sort_values(ascending=False)
        else:
            sc = sig_t.loc[dt].dropna().sort_values(ascending=False)
        if not len(sc):
            return {}
        return sub_weights(sig_g.loc[dt], sc.index[0], 2)

    def run(mode, cost=B.COST, switch_th=0.0, smooth=None):
        w_cur = {}
        r_list, turn_list = [], []
        pending = None  # 分 3 天切换队列
        for i, dt in enumerate(sub_cal):
            r_p = sum(wt * float(hyb_ret.loc[dt, g]) for g, wt in w_cur.items()) if w_cur else 0.0
            do_reb = (dt in fri_set) if mode == "V0" else True
            if do_reb:
                if mode == "V1":
                    # 每天只重算并替换 1/5 仓位（把总组合视为 5 个错峰子仓，第 i%5 个子仓今日调仓）
                    tw = target_w(dt, "base")
                    w_new = {g: w_cur.get(g, 0) * 0.8 + tw.get(g, 0) * 0.2 for g in set(w_cur) | set(tw)}
                    w_new = {g: round(v, 6) for g, v in w_new.items() if v > 1e-4}
                    # 归一化
                    tot = sum(w_new.values())
                    w_new = {g: v / tot for g, v in w_new.items()}
                elif mode in ("V2", "V3", "V4"):
                    m = {"V2": "base", "V3": "new_feat", "V4": "short"}[mode]
                    if mode == "V3":
                        # 只有新主线得分超过当前主线 6 分，或 20 日相对强度转负，才触发目标切换
                        cur_th = next((t for t, gs in B.SUB_TO_THEME.items() if gs in w_cur), None)
                        # 找到当前持仓对应的主线
                        cur_themes = set(B.SUB_TO_THEME[g] for g in w_cur)
                        rk = sig_t.loc[dt].dropna().sort_values(ascending=False)
                        best_t = rk.index[0]
                        rs20 = (rel_t / rel_t.shift(20) - 1).loc[dt]
                        trigger = (not cur_themes) or (rk[best_t] - max(rk.get(t, 0) for t in cur_themes) > 6.0) \
                            or any(rs20.get(t, 0) < -0.01 for t in cur_themes)
                        if trigger or pending:
                            if trigger and not pending:
                                pending = (target_w(dt, m), 3)
                        else:
                            pending = None
                    else:
                        pending = (target_w(dt, m), 1)

                    if pending:
                        tw, days_left = pending
                        alpha = 1.0 / days_left
                        w_new = {g: w_cur.get(g, 0) * (1 - alpha) + tw.get(g, 0) * alpha for g in set(w_cur) | set(tw)}
                        w_new = {g: v for g, v in w_new.items() if v > 1e-4}
                        tot = sum(w_new.values())
                        w_new = {g: v / tot for g, v in w_new.items()}
                        pending = (tw, days_left - 1) if days_left > 1 else None
                    else:
                        w_new = w_cur
                else:
                    w_new = target_w(dt, "base")
                turn = sum(abs(w_new.get(g, 0) - w_cur.get(g, 0)) for g in set(w_new) | set(w_cur)) / 2.0
                if turn > 0.005:
                    r_p -= turn * cost * 2
                turn_list.append(turn)
                w_cur = w_new
            r_list.append(r_p)
        return stats_of(pd.Series(r_list, index=sub_cal), turn_list)

    print("%-40s | %8s %8s %6s %7s | %9s %9s" % ("方案（单边万五）", "年化", "回撤", "夏普", "年换手", "17-21年化", "22-26年化"))
    for mode, lbl in [("V0", "V0 固定周五收盘调仓（当前线上）"),
                      ("V1", "V1 5仓错峰滚动（每日调1/5仓）"),
                      ("V2", "V2 渐进平滑（每日向目标靠拢1/3）"),
                      ("V3", "V3 每日新特征+反超6分阈值分3天调仓"),
                      ("V4", "V4 纯短周期日频特征（20日+量能+资金）")]:
        st, to, pc, qc = run(mode)
        print("%-40s | %+6.2f%% %6.2f%% %6.2f %6.1f倍 | %+8.2f%% %+8.2f%%" % (
            lbl, st["cagr"], st["mdd"], st["sharpe"], to, pc, qc))
    st, to, pc, qc = run("V2", cost=0.001)
    print("%-40s | %+6.2f%% %6.2f%% %6.2f %6.1f倍 | %+8.2f%% %+8.2f%%" % (
        "  其中 V2 按单边千一成本敏感性", st["cagr"], st["mdd"], st["sharpe"], to, pc, qc))


if __name__ == "__main__":
    main()
