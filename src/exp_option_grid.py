# -*- coding: utf-8 -*-
"""期权端全排列组合网格搜索：信号 × 期限 × 虚值 × 持有天数 × 仓位（1%~10%）

赔率导向指标（不看胜率）：
  payoff      ：总盈利 / 总亏损（Profit Factor）
  ex924_ret   ：剔除 2024-08/09 开仓后的固定本金收益率（防单次行情过拟合）
  max_mult    ：最大单笔期权倍数
  rom         ：净盈亏 / 累计投入权利金（资金使用效率）
  top3_share  ：盈利前 3 笔占总盈利比例（彩票集中度）
  max_dd      ：固定本金权益曲线最大回撤
"""
import os
import sys
from itertools import product

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from exp_extreme_index_options import load_underlying  # noqa: E402
from exp_two_regimes import build_ctx, EQ0  # noqa: E402

DTE_BUCKETS = [(15, 45), (30, 60), (45, 75), (60, 100), (90, 150)]
OTMS = [0.0, 0.03, 0.05, 0.08, 0.10, 0.15, 0.20, 0.25]
HOLDS = [1, 2, 3, 5, 7, 9, 12, 15, 20]
BETS = [0.01, 0.02, 0.03, 0.05, 0.08, 0.10]
MIN_DTE_EXIT = 15


def build_signals(f, S):
    d1 = S / S.shift(1) - 1.0
    r10 = S / S.shift(10) - 1.0
    bias20 = S / S.rolling(20).mean() - 1.0
    return {
        "B1_低位5_20跌5": (f.pct250 <= 0.05) & (f.r20 <= -0.05),
        "B2_回撤25_20跌8": (f.dd250 <= -0.25) & (f.r20 <= -0.08),
        "B3_回撤30_分位5": (f.dd250 <= -0.30) & (f.pct250 <= 0.05),
        "B4_分位10_20跌8": (f.pct250 <= 0.10) & (f.r20 <= -0.08),
        "B5_回撤25_5跌5": (f.dd250 <= -0.25) & (f.r5 <= -0.05),
        "B6_回撤20_分位15_10跌6": (f.dd250 <= -0.20) & (f.pct250 <= 0.15) & (r10 <= -0.06),
        "B7_回撤35_20跌10": (f.dd250 <= -0.35) & (f.r20 <= -0.10),
        "R1_5日跌6": f.r5 <= -0.06,
        "R2_5日跌5": f.r5 <= -0.05,
        "R3_3日跌4": f.r3 <= -0.04,
        "R4_单日跌3.5": d1 <= -0.035,
        "R5_10日跌8": r10 <= -0.08,
        "R6_20日跌12": f.r20 <= -0.12,
        "R7_乖离8": bias20 <= -0.08,
    }


def precompute_matrix(ctx):
    """返回 cal, sigs, table[(bi, oi)] -> (entry, exits, exit_idx)，字典索引加速"""
    S, by_day = ctx["S"], ctx["by_day"]
    ch = pd.concat(list(by_day.values()), ignore_index=True)
    px_map = {(r.dt, r.call_put, r.mat, r.K): r.px for r in ch.itertuples()}
    sigs = build_signals(ctx["feat"], S)
    cal = [d for d in ctx["feat"].index if d in by_day and d >= ctx["start"]]
    n = len(cal)
    pos_in_cal = {d: i for i, d in enumerate(cal)}
    all_days = sorted(by_day.keys())
    day_i = {d: i for i, d in enumerate(all_days)}
    # 预先把每天的合约表整理好，避免重复 assign
    day_groups = {}
    for d, day in by_day.items():
        g = day[day.call_put == "C"].assign(dte=(day.mat - day.dt).dt.days)
        mats = {}
        for mat, sub in g.groupby("mat"):
            mats[(mat - d).days] = (mat, sub.K.values)
        day_groups[d] = mats
    table = {}
    for bi, (lo, hi) in enumerate(DTE_BUCKETS):
        for oi, otm in enumerate(OTMS):
            entry = np.full(n, np.nan)
            exits = {h: np.full(n, np.nan) for h in HOLDS}
            exit_idx = {h: np.arange(n) + h for h in HOLDS}
            for idx_d, d in enumerate(cal):
                mats = day_groups[d]
                cands = [(m[0], m[1]) for k, m in mats.items() if lo <= k <= hi]
                if not cands:
                    continue
                mat, ks = min(cands, key=lambda x: x[0])
                S1 = float(S.asof(d))
                K = float(ks[np.argmin(np.abs(ks - S1 * (1.0 + otm)))])
                px0 = px_map.get((d, "C", mat, K), np.nan)
                if not np.isfinite(px0) or px0 <= 0:
                    continue
                entry[idx_d] = px0
                j0 = day_i[d]
                last_px = px0
                last_i = min(idx_d + 1, n - 1)
                for step, d2 in enumerate(all_days[j0 + 1:], start=1):
                    v = px_map.get((d2, "C", mat, K))
                    if v is not None and np.isfinite(v):
                        last_px = v
                    if d2 in pos_in_cal:
                        last_i = pos_in_cal[d2]
                    if step in exits:
                        exits[step][idx_d] = last_px
                        exit_idx[step][idx_d] = min(idx_d + step, n - 1)
                    if (mat - d2).days <= MIN_DTE_EXIT or d2 == all_days[-1]:
                        for h in HOLDS:
                            if np.isnan(exits[h][idx_d]) and h >= step:
                                exits[h][idx_d] = last_px
                                exit_idx[h][idx_d] = last_i
                        break
            table[(bi, oi)] = (entry, exits, exit_idx)
    return cal, sigs, table


def eval_combo(cal, fire_arr, entry, exit_arr, eidx_arr, bet):
    """同一时刻最多 1 笔；固定本金 bet*EQ0 下注；返回赔率统计"""
    n = len(cal)
    i = 0
    pnls, costs, mults, opens = [], [], [], []
    while i < n - 1:
        if fire_arr[i] and not np.isnan(entry[i]):
            unit = entry[i] * 100.0 + 2.0 + 0.0002 * entry[i] * 100.0
            lots = int(np.floor(bet * EQ0 / unit))
            if lots < 1 and unit <= 40_000.0:
                lots = 1
            if 1 <= lots <= 100:
                cost = lots * unit
                proceeds = lots * 100.0 * exit_arr[i] - lots * (2.0 + 0.0002 * entry[i] * 100.0)
                pnl = proceeds - cost
                pnls.append(pnl)
                costs.append(cost)
                mults.append(exit_arr[i] / entry[i])
                opens.append(cal[i + 1].strftime("%Y-%m-%d"))
                i = max(i + 1, int(eidx_arr[i]))
                continue
        i += 1
    if len(pnls) < 3:
        return None
    pnls = np.array(pnls)
    costs = np.array(costs)
    ex_mask = np.array([not o.startswith(("2024-08", "2024-09")) for o in opens])
    win_sum = pnls[pnls > 0].sum()
    loss_sum = abs(pnls[pnls <= 0].sum())
    eq = EQ0 + np.cumsum(pnls)
    mdd = (eq / np.maximum.accumulate(np.insert(eq, 0, EQ0))[1:] - 1.0).min()
    return dict(
        笔数=len(pnls), 胜率=round((pnls > 0).mean() * 100, 1),
        净盈亏=round(pnls.sum()), 剔24_08_09=round(pnls[ex_mask].sum()),
        固定本金收益=round(pnls.sum() / EQ0 * 100, 1),
        赔率PF=round(win_sum / max(loss_sum, 1.0), 2),
        最大单笔倍数=round(max(mults), 1),
        最大回撤=round(mdd * 100, 1),
        权利金回报率=round(pnls.sum() / costs.sum(), 2),
    )


def main():
    all_results = []
    for code, col, oc, start in [("MO", "中证1000", "OP000852.SH", "2022-07-22"),
                                 ("IO", "沪深300", "OP000300.SH", "2019-12-23")]:
        ctx = build_ctx(code, col, oc, start)
        cal, sigs, table = precompute_matrix(ctx)
        print(f"\n================ {code} 网格搜索（{len(cal)} 个交易日，{len(DTE_BUCKETS)*len(OTMS)*len(HOLDS)*len(BETS)*len(sigs):,} 组合）================")
        fire_map = {k: v.reindex(cal).fillna(False).values for k, v in sigs.items()}
        for sname, fire in fire_map.items():
            for bi, (lo, hi) in enumerate(DTE_BUCKETS):
                for oi, otm in enumerate(OTMS):
                    entry, exits, eidx = table[(bi, oi)]
                    for hi_i, hd in enumerate(HOLDS):
                        ex = exits[hd]
                        for bet in BETS:
                            r = eval_combo(cal, fire, entry, ex, eidx[hd], bet)
                            if r is not None:
                                all_results.append(dict(标的=code, 信号=sname, 期限=f"{lo}-{hi}", 虚值=f"{otm*100:.0f}%",
                                                        持有=f"{hd}天", 仓位=f"{bet*100:.0f}%", **r))
        df = pd.DataFrame([x for x in all_results if x["标的"] == code])
        print(f"\n【{code} Top 12：剔除 2024-08/09 后净盈亏（防单次行情过拟合）】")
        print(df.sort_values("剔24_08_09", ascending=False).head(12).to_string(index=False))
        print(f"\n【{code} Top 12：赔率 PF（要求笔数≥5）】")
        print(df[df.笔数 >= 5].sort_values("赔率PF", ascending=False).head(12).to_string(index=False))
        print(f"\n【{code} Top 8：最大单笔倍数（极致彩票）】")
        print(df[df.笔数 >= 5].sort_values("最大单笔倍数", ascending=False).head(8).to_string(index=False))
    out = pd.DataFrame(all_results)
    out.to_csv(os.path.join(ROOT, "src", "option_grid_results.csv"), index=False)
    print("\n全部组合结果已保存：src/option_grid_results.csv（%d 行）" % len(out))


if __name__ == "__main__":
    main()
