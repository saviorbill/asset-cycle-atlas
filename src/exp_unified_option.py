# -*- coding: utf-8 -*-
"""统一单策略（三触发：低位埋伏 L > 黑天鹅错杀 K > 超跌反弹 R）全指数评估 + 期权排列组合寻优

Part 1：全部 9 个 A 股指数成立以来，三类触发的频率、去重后单策略年均下单次数、未来 10/20 日反弹空间
Part 2：MO / IO / HO 真实期权（上市起）单策略网格寻优：
  位置阈值（低位分位 × 黑天鹅20日跌幅 × 超跌5日跌幅）× 各触发虚值 × 各触发持有天数 × 各触发仓位
  约束：覆盖关键历史大机会（2022-10、2024-02、2024-09、2025-04、2026-11）
  目标：最大化固定本金收益率 / 卡玛比率（同一时刻最多 1 笔持仓）
"""
import os
import sys
from itertools import product

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV  # noqa: E402
from exp_extreme_index_options import load_underlying  # noqa: E402
from exp_two_regimes import build_ctx, EQ0, MIN_DTE_EXIT  # noqa: E402

DTE_BUCKETS = [(15, 45), (30, 60), (45, 75), (60, 100)]
OTMS = [0.0, 0.03, 0.05, 0.08, 0.10, 0.15]
HOLDS = [3, 5, 7, 9, 12, 15]


def features(s):
    f = pd.DataFrame(index=s.index)
    f["close"] = s
    f["pct250"] = s.rolling(250, min_periods=120).rank(pct=True)
    f["d1"] = s / s.shift(1) - 1.0
    f["r5"] = s / s.shift(5) - 1.0
    f["r20"] = s / s.shift(20) - 1.0
    f["r60"] = s / s.shift(60) - 1.0
    f["up10"] = pd.concat([(s.shift(-k) / s - 1.0) for k in range(1, 11)], axis=1).max(axis=1)
    f["up20"] = pd.concat([(s.shift(-k) / s - 1.0) for k in range(1, 21)], axis=1).max(axis=1)
    f["L"] = (f.pct250 <= 0.10) & (f.r20 <= -0.05)
    f["K"] = ((f.d1 <= -0.045) | (f.r20 <= -0.12)) & (~f.L) & (~((f.pct250 >= 0.85) & (f.r60 >= 0.30)))
    f["R"] = (f.r5 <= -0.06) & (~f.L) & (~f.K)
    f["any"] = f.L | f.K | f.R
    return f.dropna(subset=["pct250", "r20", "r60", "up20"])


def independent_count(df, mask, cooldown=20):
    idxs = np.where(mask.fillna(False).values)[0]
    keep, last = [], -10_000
    for i in idxs:
        if i - last > cooldown:
            keep.append(i)
            last = i
    return df.iloc[keep]


def part1_all_indices():
    idx = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    print("================ Part 1：全部 A 股指数成立以来三类触发评估（独立事件冷却 20 日）================")
    rows = []
    for col in idx.columns:
        s = idx[col].dropna()
        s = s[s > 0]
        f = features(s)
        yrs = (f.index[-1] - f.index[0]).days / 365.25
        l_ev, k_ev, r_ev = independent_count(f, f["L"]), independent_count(f, f["K"]), independent_count(f, f["R"])
        all_ev = independent_count(f, f["any"])
        rows.append(dict(
            指数=col, 起点=f.index.min().strftime("%Y-%m"),
            低位L_年均=round(len(l_ev) / yrs, 2), 低位20日反弹中位=f"{l_ev.up20.median()*100:+.1f}%",
            黑天鹅K_年均=round(len(k_ev) / yrs, 2), 黑天鹤20日反弹中位=f"{k_ev.up20.median()*100:+.1f}%",
            超跌R_年均=round(len(r_ev) / yrs, 2), 超跌10日反弹中位=f"{r_ev.up10.median()*100:+.1f}%",
            单策略年均下单=round(len(all_ev) / yrs, 2), 单策略20日反弹超12比例=f"{(all_ev.up20 >= 0.12).mean()*100:.0f}%",
        ))
    df = pd.DataFrame(rows)
    df = df.rename(columns={"黑天鹤20日反弹中位": "黑天鹅20日反弹中位"})
    print(df.to_string(index=False))


def precompute(ctx):
    S, by_day = ctx["S"], ctx["by_day"]
    f = features(S)
    cal = [d for d in f.index if d in by_day and d >= ctx["start"]]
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
    for bi, (lo, hi) in enumerate(DTE_BUCKETS):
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
                    if step in exits:
                        exits[step][idx_d] = last_px
                        eidx[step][idx_d] = min(idx_d + step, len(cal) - 1)
                    if (mat - d2).days <= MIN_DTE_EXIT or d2 == all_days[-1]:
                        for h in HOLDS:
                            if np.isnan(exits[h][idx_d]) and h >= step:
                                exits[h][idx_d] = last_px
                                eidx[h][idx_d] = last_i
                        break
            table[(bi, oi)] = (entry, exits, eidx)
    return cal, f, table


def eval_unified(cal, kind_arr, p_low, p_swan, p_reb, bi, oi_l, oi_k, oi_r, h_l, h_k, h_r, b_l, b_k, b_r, table):
    n = len(cal)
    oi_arr = np.where(kind_arr == 1, oi_l, np.where(kind_arr == 2, oi_k, oi_r))
    h_arr = np.where(kind_arr == 1, h_l, np.where(kind_arr == 2, h_k, h_r))
    b_arr = np.where(kind_arr == 1, b_l, np.where(kind_arr == 2, b_k, b_r))
    i = 0
    pnls, opens, kinds = [], [], []
    while i < n - 1:
        kd = kind_arr[i]
        if kd > 0:
            oi = oi_arr[i]
            entry, exits, eidx = table[(bi, oi)]
            if not np.isnan(entry[i]):
                unit = entry[i] * 100.0 + 2.0 + 0.0002 * entry[i] * 100.0
                bet = b_arr[i]
                lots = int(np.floor(bet * EQ0 / unit))
                if lots < 1 and unit <= 0.08 * EQ0:
                    lots = 1
                if 1 <= lots <= 100:
                    cost = lots * unit
                    ex_px = exits[h_arr[i]][i]
                    proceeds = lots * 100.0 * ex_px - lots * (2.0 + 0.0002 * entry[i] * 100.0)
                    pnls.append(proceeds - cost)
                    opens.append(cal[i + 1])
                    kinds.append(kd)
                    i = max(i + 1, int(eidx[h_arr[i]][i]))
                    continue
        i += 1
    if len(pnls) < 8:
        return None
    pnls = np.array(pnls)
    ex_mask = np.array([not (d.strftime("%Y-%m-%d").startswith(("2024-08", "2024-09"))) for d in opens])
    win = pnls[pnls > 0].sum()
    loss = abs(pnls[pnls <= 0].sum())
    eq = EQ0 + np.cumsum(pnls)
    mdd = (eq / np.maximum.accumulate(np.insert(eq, 0, EQ0))[1:] - 1.0).min()
    ret_d = np.diff(np.insert(eq, 0, EQ0)) / np.insert(eq, 0, EQ0)[:-1]
    sh = ret_d.mean() / ret_d.std() * np.sqrt(244) if ret_d.std() > 0 else 0
    # 关键事件覆盖检查（信号日落在关键窗口内即算覆盖）
    key_windows = [("2022-10-01", "2022-10-31"), ("2024-02-01", "2024-02-08"),
                   ("2024-09-13", "2024-09-24"), ("2025-04-01", "2025-04-10")]
    sig_dates = set(d.strftime("%Y-%m-%d") for d, kd in zip(cal, kind_arr) if kd > 0)
    cov = sum(1 for a, b in key_windows if any(a <= sd <= b for sd in sig_dates))
    return dict(笔数=len(pnls), 胜率=round((pnls > 0).mean() * 100, 1),
                净盈亏=round(pnls.sum()), 剔24_08_09=round(pnls[ex_mask].sum()),
                收益率=round(pnls.sum() / EQ0 * 100, 1), PF=round(win / max(loss, 1.0), 2),
                最大回撤=round(mdd * 100, 1), 夏普=round(sh, 2), 关键事件覆盖=cov)


def part2_grid():
    print("\n================ Part 2：统一单策略真实期权排列组合寻优 ================")
    for code, col, oc, start in [("MO", "中证1000", "OP000852.SH", "2022-07-22"),
                                 ("IO", "沪深300", "OP000300.SH", "2019-12-23"),
                                 ("HO", "上证50", "OP000016.SH", "2022-12-19")]:
        ctx = build_ctx(code, col, oc, start)
        cal, f, table = precompute(ctx)
        # 位置阈值候选（各 3 档）
        loc_thrs = [(0.05, -0.05), (0.10, -0.05), (0.10, -0.08)]
        swan_thrs = [(-0.045, -0.10), (-0.045, -0.12), (-0.05, -0.15)]
        reb_thrs = [-0.05, -0.06, -0.08]
        otm_combos = [(0.10, 0.05, 0.03), (0.08, 0.05, 0.03), (0.05, 0.05, 0.03), (0.15, 0.05, 0.03), (0.05, 0.03, 0.0)]
        hold_combos = [(9, 9, 3), (12, 9, 5), (9, 7, 3), (15, 12, 5)]
        bet_combos = [(0.05, 0.05, 0.05), (0.08, 0.05, 0.03), (0.05, 0.05, 0.03), (0.10, 0.05, 0.05)]
        results = []
        fc = f.loc[cal]
        for (pl, rl), (d1t, r20t), rt, ots, hs, bs in product(loc_thrs, swan_thrs, reb_thrs, otm_combos, hold_combos, bet_combos):
            oh = (fc.pct250 >= 0.85) & (fc.r60 >= 0.30)
            L = (fc.pct250 <= pl) & (fc.r20 <= rl)
            K = ((fc.d1 <= d1t) | (fc.r20 <= r20t)) & (~L) & (~oh)
            R = (fc.r5 <= rt) & (~L) & (~K)
            kind_arr = np.where(L, 1, np.where(K, 2, np.where(R, 3, 0))).astype(int)
            for bi in range(len(DTE_BUCKETS)):
                r = eval_unified(cal, kind_arr, None, None, None, bi,
                                 OTMS.index(ots[0]), OTMS.index(ots[1]), OTMS.index(ots[2]),
                                 hs[0], hs[1], hs[2],
                                 bs[0], bs[1], bs[2], table)
                if r is not None:
                    results.append(dict(低位=f"分位≤{pl*100:.0f}%&20日≤{rl*100:.0f}%",
                                        黑天鹅=f"20日≤{r20t*100:.0f}%", 超跌=f"5日≤{rt*100:.0f}%",
                                        虚值_LKR=f"{ots[0]*100:.0f}/{ots[1]*100:.0f}/{ots[2]*100:.0f}%",
                                        持有_LKR=f"{hs[0]}/{hs[1]}/{hs[2]}天",
                                        仓位_LKR=f"{bs[0]*100:.0f}/{bs[1]*100:.0f}/{bs[2]*100:.0f}%",
                                        期限=f"{DTE_BUCKETS[bi][0]}-{DTE_BUCKETS[bi][1]}天", **r))
        df = pd.DataFrame(results)
        print(f"\n--- {code}（共评估 {len(df):,} 组有效组合）---")
        print("【Top 8：卡玛比率（收益率/|回撤|，要求关键事件覆盖≥3）】")
        top = df[df.关键事件覆盖 >= 3].assign(卡玛=lambda x: (x.收益率 / x.最大回撤.abs().clip(lower=1)).round(2))
        print(top.sort_values("卡玛", ascending=False).head(8).to_string(index=False))
        print("【Top 5：去 9·24 后净盈亏（要求关键事件覆盖=4）】")
        print(df[df.关键事件覆盖 == 4].sort_values("剔24_08_09", ascending=False).head(5).to_string(index=False))


if __name__ == "__main__":
    part1_all_indices()
    part2_grid()
