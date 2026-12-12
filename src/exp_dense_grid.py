# -*- coding: utf-8 -*-
"""加密排列组合寻优：虚值 1%~10% × 期限 10~100 天 × 金额 1~5 万 × 持有 1~10 天 × 细分回撤位置

防过拟合设计：两阶段测试
  阶段一（分类独立寻优）：分别对低位埋伏 L、黑天鹅 K、超跌反弹 R 遍历全部位置×期限×虚值×持有×金额组合
  阶段二（样本外验证）：训练段 2022-07~2024-12 选出 Top 组合，在样本外 2025-01~2026-12 检验真实表现
"""
import os
import sys
from itertools import product

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from exp_two_regimes import build_ctx, EQ0, MIN_DTE_EXIT  # noqa: E402

DTE_RANGES = [(10, 25), (20, 35), (30, 45), (40, 55), (50, 65), (60, 75), (70, 85), (80, 100)]
OTMS = [round(0.01 * i, 2) for i in range(1, 11)]          # 1% ~ 10%
HOLDS = list(range(1, 11))                                 # 1 ~ 10 天
BETS = [1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0]                 # 1 ~ 5 万元
SPLIT_DATE = pd.Timestamp("2025-01-01")


def load_features(col):
    from config import INDEX_CSV
    idx = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    s = idx[col].dropna()
    s = s[s > 0]
    f = pd.DataFrame(index=s.index)
    f["close"] = s
    f["pct250"] = s.rolling(250, min_periods=120).rank(pct=True)
    f["dd250"] = s / s.rolling(250, min_periods=120).max() - 1.0
    f["d1"] = s / s.shift(1) - 1.0
    f["r3"] = s / s.shift(3) - 1.0
    f["r5"] = s / s.shift(5) - 1.0
    f["r10"] = s / s.shift(10) - 1.0
    f["r20"] = s / s.shift(20) - 1.0
    f["r60"] = s / s.shift(60) - 1.0
    f["overheat"] = (f.pct250 >= 0.85) & (f.r60 >= 0.30)
    return s, f


def precompute_table(ctx):
    S, by_day = ctx["S"], ctx["by_day"]
    cal = [d for d in ctx["feat"].index if d in by_day and d >= ctx["start"]]
    ch = pd.concat(list(by_day.values()), ignore_index=True)
    px_map = {(r.dt, r.call_put, r.mat, r.K): r.px for r in ch.itertuples()}
    all_days = sorted(by_day.keys())
    day_i = {d: i for i, d in enumerate(all_days)}
    day_groups = {}
    for d, day in by_day.items():
        g = day[day.call_put == "C"].assign(dte=(day.mat - day.dt).dt.days)
        mats = {}
        for mat, sub in g.groupby("mat"):
            mats[(mat - d).days] = (mat, sub.K.values)
        day_groups[d] = mats
    table = {}
    for bi, (lo, hi) in enumerate(DTE_RANGES):
        for oi, otm in enumerate(OTMS):
            entry = np.full(len(cal), np.nan)
            exits = {h: np.full(len(cal), np.nan) for h in HOLDS}
            eidx = {h: np.arange(len(cal)) + h for h in HOLDS}
            for idx_d, d in enumerate(cal):
                cands = [(m[0], m[1]) for k, m in day_groups[d].items() if lo <= k <= hi]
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
                last_px, last_i = px0, min(idx_d + 1, len(cal) - 1)
                for step, d2 in enumerate(all_days[j0 + 1:], start=1):
                    v = px_map.get((d2, "C", mat, K))
                    if v is not None and np.isfinite(v):
                        last_px = v
                    if d2 in cal:
                        last_i = idx_d + step if (idx_d + step) < len(cal) else len(cal) - 1
                    if step in exits:
                        exits[step][idx_d] = last_px
                        eidx[step][idx_d] = last_i
                    if (mat - d2).days <= MIN_DTE_EXIT or d2 == all_days[-1]:
                        for h in HOLDS:
                            if np.isnan(exits[h][idx_d]) and h >= step:
                                exits[h][idx_d] = last_px
                                eidx[h][idx_d] = last_i
                        break
            table[(bi, oi)] = (entry, exits, eidx)
    return cal, table


def trade_indices(cal, fire_arr, entry, eidx_arr, end_date=None):
    n = len(cal)
    i = 0
    o_idx, c_idx = [], []
    while i < n - 1:
        if end_date is not None and cal[i] >= end_date:
            break
        if fire_arr[i] and not np.isnan(entry[i]):
            o_idx.append(i + 1)
            c_idx.append(i)
            i = max(i + 1, int(eidx_arr[i]))
        else:
            i += 1
    return np.array(o_idx, dtype=int), np.array(c_idx, dtype=int)


def eval_bets(cal, o_idx, c_idx, entry, exit_arr, bet_list=BETS):
    if len(o_idx) < 3:
        return []
    ep = entry[c_idx]
    xp = exit_arr[c_idx]
    unit = ep * 100.0 + 2.0 + 0.0002 * ep * 100.0
    ex924 = np.array([not cal[j].strftime("%Y-%m-%d").startswith(("2024-08", "2024-09")) for j in o_idx])
    out = []
    for bet_wan in bet_list:
        budget = bet_wan * 10_000.0
        raw_lots = np.floor(budget / unit)
        lots = np.where(raw_lots < 1, np.where(unit <= 50_000.0, 1, 0), np.minimum(raw_lots, 150)).astype(int)
        valid = lots >= 1
        if valid.sum() < 3:
            continue
        pnls = lots[valid] * (100.0 * xp[valid] - 2.0 - 0.0002 * ep[valid] * 100.0 - unit[valid])
        ex_mask = ex924[valid]
        win = pnls[pnls > 0].sum()
        loss = abs(pnls[pnls <= 0].sum())
        eq = EQ0 + np.cumsum(pnls)
        mdd = (eq / np.maximum.accumulate(np.insert(eq, 0, EQ0))[1:] - 1.0).min()
        out.append(dict(笔数=len(pnls), 胜率=round((pnls > 0).mean() * 100, 1), 净盈亏=round(pnls.sum()),
                        剔924=round(pnls[ex_mask].sum()), PF=round(win / max(loss, 1.0), 2),
                        最大回撤=round(mdd * 100, 1), 金额=f"{bet_wan}万"))
    return out


def build_masks(f):
    """细分回撤位置掩码"""
    masks = {"L": {}, "K": {}, "R": {}}
    oh = f.overheat.fillna(False)
    # 低位埋伏：250 日高点回撤（10%~40%）× 250 日分位 × 20 日跌幅
    for dd in (-0.10, -0.15, -0.20, -0.25, -0.30, -0.35, -0.40):
        for pc in (0.05, 0.10, 0.20):
            for r20 in (-0.03, -0.05, -0.08):
                if dd <= -0.25 and pc > 0.10:
                    continue
                name = f"回撤≤{dd*100:.0f}%&分位≤{pc*100:.0f}%&20日≤{r20*100:.0f}%"
                masks["L"][name] = ((f.dd250 <= dd) & (f.pct250 <= pc) & (f.r20 <= r20) & (~oh)).fillna(False).values
    # 黑天鹅：单日暴跌 / 20 日急跌 × 250 日分位上限
    for r20 in (-0.08, -0.10, -0.12, -0.15):
        for pc in (0.30, 0.50, 0.80, 1.01):
            name = f"20日≤{r20*100:.0f}%&分位≤{pc*100:.0f}%"
            masks["K"][name] = ((f.r20 <= r20) & (f.pct250 <= pc) & (~oh)).fillna(False).values
    for d1 in (-0.035, -0.045, -0.06):
        name = f"单日≤{d1*100:.1f}%"
        masks["K"][name] = ((f.d1 <= d1) & (~oh)).fillna(False).values
    # 超跌反弹：5 日 / 10 日 / 3 日急跌 × 分位上限
    for r5 in (-0.04, -0.05, -0.06, -0.07, -0.08, -0.10):
        for pc in (0.30, 0.70, 1.01):
            name = f"5日≤{r5*100:.0f}%&分位≤{pc*100:.0f}%"
            masks["R"][name] = ((f.r5 <= r5) & (f.pct250 <= pc) & (~oh)).fillna(False).values
    for r10 in (-0.06, -0.08, -0.10):
        name = f"10日≤{r10*100:.0f}%"
        masks["R"][name] = ((f.r10 <= r10) & (~oh)).fillna(False).values
    return masks


def main():
    for code, col, oc, start in [("MO", "中证1000", "OP000852.SH", "2022-07-22"),
                                 ("IO", "沪深300", "OP000300.SH", "2019-12-23"),
                                 ("HO", "上证50", "OP000016.SH", "2022-12-19")]:
        ctx = build_ctx(code, col, oc, start)
        s, f = load_features(col)
        cal, table = precompute_table(ctx)
        fc = f.loc[cal]
        masks = build_masks(fc)
        print(f"\n================ {code} 加密网格寻优（{len(cal)} 交易日）================", flush=True)
        for kind in ("L", "K", "R"):
            results = []
            for mname, marr in masks[kind].items():
                for bi, (lo, hi) in enumerate(DTE_RANGES):
                    for oi, otm in enumerate(OTMS):
                        entry, exits, eidx = table[(bi, oi)]
                        for h in HOLDS:
                            o_idx, c_idx = trade_indices(cal, marr, entry, eidx[h], end_date=SPLIT_DATE)
                            for tr in eval_bets(cal, o_idx, c_idx, entry, exits[h]):
                                results.append(dict(位置=mname, 期限=f"{lo}-{hi}天", 虚值=f"{otm*100:.0f}%",
                                                    持有=f"{h}天", **tr))
            df = pd.DataFrame(results)
            print(f"\n--- {code} · {kind} 类触发：训练段(2022~2024)共评估 {len(df):,} 组有效组合 ---", flush=True)
            if df.empty:
                continue
            df["卡玛"] = (df.净盈亏 / df.最大回撤.abs().clip(lower=1)).round(2)
            top = df[(df.最大回撤 >= -25) & (df.剔924 > 0)].sort_values("卡玛", ascending=False).head(8)
            print(top.to_string(index=False), flush=True)
            print(f"  [{code}·{kind}] 训练段 Top 3 在样本外（2025~2026）的表现：", flush=True)
            mask_oos = np.array([d >= SPLIT_DATE for d in cal])
            cal_oos = [d for d in cal if d >= SPLIT_DATE]
            offset = int(mask_oos.argmax())
            for r in top.head(3).itertuples():
                bi = [i for i, x in enumerate(DTE_RANGES) if f"{x[0]}-{x[1]}天" == r.期限][0]
                oi = OTMS.index(int(r.虚值[:-1]) / 100.0)
                h = int(r.持有[:-1])
                bet = float(r.金额[:-1])
                marr = masks[kind][r.位置]
                entry, exits, eidx = table[(bi, oi)]
                entry_o, exit_o, eidx_o = entry[mask_oos], exits[h][mask_oos], eidx[h][mask_oos]
                eidx_o = np.clip(eidx_o - offset, 0, len(cal_oos) - 1)
                o_idx, c_idx = trade_indices(cal_oos, marr[mask_oos], entry_o, eidx_o)
                for oos in eval_bets(cal_oos, o_idx, c_idx, entry_o, exit_o, [bet]):
                    print(f"    {r.位置} | {r.期限} 虚值{r.虚值} 持{r.持有} {r.金额} → 样本外：{oos['笔数']}笔 胜率{oos['胜率']:.0f}% 净盈亏{oos['净盈亏']:+,.0f} 回撤{oos['最大回撤']:.1f}%", flush=True)


if __name__ == "__main__":
    main()
