# -*- coding: utf-8 -*-
"""CTA 精简品种实验：Top K 信号优选 + 调仓频率统计

优选分（全部先验，无拟合）：score = |三通道投票| × ER120 × 基差同向加成（1.2 / 0.8）
可选约束：单板块最多 per_sector 个品种。
统计：年化/夏普/回撤/卡玛、平均持仓数、每周平均变动品种数、每月调仓周数、单笔平均持有周数。
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from exp_cta_enhance import load_continuous, load_carry_panel, WINDOWS  # noqa: E402
from exp_turtle_improved import donchian_state  # noqa: E402
from exp_turtle_cta import perf, COST  # noqa: E402


def run_simplified(data, carry, top_k=25, per_sector=99, target_vol=0.15):
    cal = pd.DatetimeIndex(sorted(set().union(*[set(d.index) for d in data.values()])))
    cal = cal[(cal >= "2011-06-01") & (cal <= "2026-11-30")]
    rets = pd.DataFrame(0.0, index=cal, columns=data.keys())
    signed_units = pd.DataFrame(0.0, index=cal, columns=data.keys())
    traded = pd.DataFrame(False, index=cal, columns=data.keys())
    raw_w = pd.DataFrame(0.0, index=cal, columns=data.keys())
    scores = pd.DataFrame(0.0, index=cal, columns=data.keys())
    sec_map = {k: k.split("_")[0] for k in data}

    for k, df in data.items():
        ens = sum(donchian_state(df, wi, wo) for wi, wo in WINDOWS)
        conv = (ens / 3.0).where((ens / 3.0).abs() >= 0.5, 0.0)
        er120 = df.a_close.diff(120).abs() / df.a_close.diff().abs().rolling(120).sum()
        unit_frac = (0.01 / df.atr_pct.fillna(0.02)).clip(upper=0.25)
        u = (conv.abs() * unit_frac).clip(upper=1.0)
        ok = er120 >= 0.08
        prev_sign = np.sign(u.shift(1).fillna(0))
        u = u.where(ok | (np.sign(u) == prev_sign), 0.0)
        sym = k.split("_", 1)[1]
        cy = carry.get(sym, pd.Series(dtype=float)).reindex(df.index).ffill() if sym in carry else pd.Series(np.nan, index=df.index)
        same_dir = (np.sign(cy) == np.sign(conv)) | (cy.abs() < 0.01)
        u = u.where(same_dir, u * 0.5)
        sc = conv.abs() * er120.fillna(0).clip(lower=0) * same_dir.map({True: 1.2, False: 0.8})
        signed_units[k] = (np.sign(conv) * u).shift(1).reindex(cal).ffill().fillna(0.0)
        raw_w[k] = u.abs().reindex(cal).ffill().fillna(0.0)
        scores[k] = sc.shift(1).fillna(0.0)
        traded[k] = pd.Series(cal.isin(df.index), index=cal)

    # 每周五优选 Top K（单板块 ≤ per_sector）
    is_fri = cal.dayofweek == 4
    for i in range(len(cal)):
        if not is_fri[i] and i > 0:
            # 沿用本周已选名单，仅更新权重与退出信号
            prev_sel = [k for k in data if raw_w.iloc[i - 1][k] > 0 and signed_units.iloc[i][k] != 0]
            keep = pd.Series(False, index=data.keys())
            for k in prev_sel:
                keep[k] = True
            keep &= (signed_units.iloc[i] != 0)
            scale = pd.Series(np.where(keep, 1.0, 0.0), index=data.keys())
        else:
            row = raw_w.iloc[i]
            sc = scores.iloc[i]
            elig = sc[row > 0].sort_values(ascending=False)
            # 缓冲带：已持有品种只要仍在信号池且排名未跌出 top_k+buffer 就继续持有，避免每周排名噪声换仓
            prev_held = [k for k in data if raw_w.iloc[i - 1][k] > 0 and signed_units.iloc[i][k] != 0]
            rank_pos = {k: r for r, k in enumerate(elig.index)}
            chosen = [k for k in prev_held if k in rank_pos and rank_pos[k] < top_k + 8]
            cnt = {}
            for k in chosen:
                cnt[sec_map[k]] = cnt.get(sec_map[k], 0) + 1
            chosen = chosen[:top_k]
            for k in elig.index:
                if len(chosen) >= top_k:
                    break
                if k in chosen or signed_units.iloc[i][k] == 0:
                    continue
                s = sec_map[k]
                if cnt.get(s, 0) >= per_sector:
                    continue
                chosen.append(k)
                cnt[s] = cnt.get(s, 0) + 1
            scale = pd.Series(0.0, index=data.keys())
            scale.loc[chosen] = 1.0
        if i == 0:
            scale[:] = 0.0
        signed_units.iloc[i] = signed_units.iloc[i] * scale
        raw_w.iloc[i] = raw_w.iloc[i] * scale

    sec_risk = pd.DataFrame(0.0, index=cal, columns=["金属", "黑色", "能化", "农产", "新能源"])
    for k in data:
        sec_risk[sec_map[k]] = sec_risk[sec_map[k]] + raw_w[k]
    total_u = sec_risk.sum(axis=1).replace(0, np.nan)
    sec_scale = sec_risk.copy()
    for sc in sec_risk.columns:
        excess = sec_risk[sc] > total_u / 3.0
        sec_scale.loc[excess, sc] = (total_u[excess] / 3.0 / sec_risk.loc[excess, sc]).values
    sec_scale = sec_scale.fillna(1.0)
    for k in data:
        raw_w[k] = raw_w[k] * sec_scale[sec_map[k]]
        rets[k] = signed_units[k] * sec_scale[sec_map[k]] * data[k].a_close.pct_change(fill_method=None).reindex(cal).fillna(0)

    gross = raw_w.sum(axis=1)
    scale_cap = np.where(gross > 3.5, 3.5 / gross.replace(0, np.nan), 1.0)
    port_raw = (rets.mul(scale_cap, axis=0)).sum(axis=1)
    rv = port_raw.ewm(halflife=20).std().shift(1) * np.sqrt(244)
    vol_scale = (target_vol / rv.replace(0, np.nan)).clip(upper=2.5).fillna(1.0)
    port_ret = port_raw * vol_scale
    # 调仓统计（按周五快照）
    fri_pos = np.sign(signed_units.loc[is_fri])
    chg = fri_pos.ne(fri_pos.shift(1)).sum(axis=1)
    chg = chg[fri_pos.abs().sum(axis=1) + fri_pos.shift(1).fillna(0).abs().sum(axis=1) > 0]
    n_pos = (fri_pos != 0).sum(axis=1)
    # 单笔持有周数（某品种方向连续非零的周数）
    holds = []
    for k in data:
        s = fri_pos[k]
        grp = (s != s.shift(1)).cumsum()
        for _, g in s[s != 0].groupby(grp):
            holds.append(len(g))
    turnover = raw_w.diff().abs().where(traded, 0.0).sum(axis=1) * COST * vol_scale
    r = port_ret - turnover + 0.015 / 244.0
    return r, dict(avg_pos=n_pos.mean(), wk_chg=chg.mean(), chg_wk_pct=(chg > 0).mean() * 100,
                   hold_wks=np.median(holds) if holds else 0, trades_per_m=chg.sum() / (len(chg) / 52.0 * 12))


def main():
    data = load_continuous()
    carry = load_carry_panel()
    tests = [(25, 99, "全池（最多 25 个）"), (12, 3, "Top 12（单板块≤3）"),
             (8, 2, "Top 8（单板块≤2）"), (5, 2, "Top 5（单板块≤2）"), (4, 1, "Top 4（每板块≤1）")]
    for k, ps, lbl in tests:
        r, st = run_simplified(data, carry, top_k=k, per_sector=ps)
        r = r.loc["2012-01-01":"2026-11-30"]
        p = perf(r)
        print("\n%-22s %s | 卡玛 %.2f" % (lbl, p, round(p["cagr"] / abs(p["mdd"]), 2)))
        print("   平均持仓 %.1f 个 · 每周平均变动 %.2f 个 · %.0f%% 的周有调仓 · 每月约 %.1f 次开/平仓 · 单笔中位持有 %.0f 周"
              % (st["avg_pos"], st["wk_chg"], st["chg_wk_pct"], st["trades_per_m"], st["hold_wks"]))


if __name__ == "__main__":
    main()
