# -*- coding: utf-8 -*-
"""离线复现并检验：宏观5指标 + 126日成长价值相对动量 风格轮动信号（严格宏观发布滞后20天）"""
import os, sys
import numpy as np, pandas as pd

CACHE = "/Users/kunrongcai/Desktop/资产数据/A股数据/应用数据/cache"
APP = "/Users/kunrongcai/Desktop/资产数据/A股数据/应用数据"

af = pd.read_csv(APP + "/afg_macro_monthly.csv", parse_dates=["date"]).set_index("date").sort_index()
sf = pd.read_parquet(os.path.join(CACHE, "sf_month_raw.parquet"))
sf["dt"] = pd.to_datetime(sf["month"].astype(str) + "01") + pd.offsets.MonthEnd(0)
sf = sf.set_index("dt").sort_index()["stk_endval"].astype(float)
sf_yoy = sf / sf.shift(12) - 1.0

# 5 个宏观子信号（正值=偏成长）
macro = pd.DataFrame(index=af.index)
macro["d_m1"] = af["m1_yoy"].diff(1)
macro["d_m2"] = af["m2_yoy"].diff(1)
macro["sf_m2"] = (sf_yoy - af["m2_yoy"]).reindex(macro.index).ffill()
# sf_m2 不要用 ffill 跨月随意填：直接对齐月末日期
macro["sf_m2"] = sf_yoy.reindex(macro.index) - af["m2_yoy"]
macro["d_fai"] = af["fai_yoy"].diff(1)   # 本地为当月同比（研报为累计同比）
macro["d_cpippi"] = (af["cpi_yoy"] - af["ppi_yoy"]).diff(1)

# 与过去60个月中位数比较（严格 rolling，不含未来）
vote = pd.DataFrame(index=macro.index)
for c in macro.columns:
    med = macro[c].rolling(60, min_periods=24).median()
    vote[c] = np.where(macro[c] > med, 1.0, np.where(macro[c] < med, -1.0, 0.0))
vote[macro.isna()] = np.nan
m_raw = vote.mean(axis=1, skipna=True)

# 发布滞后处理：月末日期 + 20 天才可得（次月20日之后才能在月末调仓时使用）
avail_idx = macro.index + pd.Timedelta(days=20)
m_avail = pd.Series(m_raw.values, index=avail_idx).sort_index()

# 风格指数：本地国证成长 399372、国证价值 399371（2005年起），以及中证红利做参考
sidx = pd.read_parquet(os.path.join(CACHE, "style_indices_daily.parquet"))
sidx["dt"] = pd.to_datetime(sidx["trade_date"].astype(str))
spx = sidx.pivot(index="dt", columns="name", values="close").sort_index()
g_ser = spx["国证成长"].dropna()
v_ser = spx["国证价值"].dropna()

# 月末调仓序列（取每月最后一个交易日）
cal = g_ser.index
mends = cal.to_series().resample("ME").last().dropna().values
mends = pd.DatetimeIndex(mends)
mends = mends[mends >= "2011-06-01"]

g_ret = g_ser.pct_change()
v_ret = v_ser.pct_change()

for conflict_rule in ["研报规则(冲突连续2月降75%)", "纯宏观信号(不与动量纠缠)", "纯126日动量"]:
    # 逐月生成目标权重 (w_growth, w_value)
    weights = {}
    prev_macro_sign = 0
    conflict_cnt = 0
    for i, me in enumerate(mends[:-1]):
        # 在 me 日收盘时可得的宏观值（已加20天滞后）
        sub_m = m_avail.loc[:me].dropna()
        mv = float(sub_m.iloc[-1]) if len(sub_m) else 0.0
        m_sign = 1 if mv > 0.05 else (-1 if mv < -0.05 else 0)   # +1 偏成长, -1 偏价值
        # 126 日相对动量
        i0 = cal.get_loc(me)
        mom_diff = g_ser.iloc[i0]/g_ser.iloc[i0-126] - 1 - (v_ser.iloc[i0]/v_ser.iloc[i0-126] - 1)
        d_sign = 1 if mom_diff > 0 else -1

        if conflict_rule.startswith("纯宏观"):
            s = m_sign if m_sign != 0 else d_sign
            w_g = 1.0 if s >= 0 else 0.0
        elif conflict_rule.startswith("纯126"):
            w_g = 1.0 if d_sign > 0 else 0.0
        else:
            # 研报规则：宏观明确且与动量未持续冲突时维持宏观；连续两月相反 → 偏好风格75%
            eff_m = m_sign
            if eff_m != 0 and ((eff_m > 0 and d_sign < 0) or (eff_m < 0 and d_sign > 0)):
                conflict_cnt += 1
            else:
                conflict_cnt = 0
            final_s = eff_m if eff_m != 0 else d_sign
            if conflict_cnt >= 2:
                w_g = 0.75 if final_s > 0 else 0.25
            else:
                w_g = 1.0 if final_s >= 0 else 0.0
        # 执行：次月第一个交易日收盘调仓（T信号次月首日收盘生效，无未来函数）
        exec_d = cal[i0 + 1]
        weights[exec_d] = (w_g, 1 - w_g)

    # 日度收益模拟（持有权重在执行日收盘更新，次日起吃新权重收益）
    w_s = pd.DataFrame(weights, index=["g", "v"]).T
    rets = pd.DataFrame({"g": g_ret.reindex(cal).fillna(0), "v": v_ret.reindex(cal).fillna(0)})
    port_r, cur = [], np.array([0.5, 0.5])
    turn_out = []
    for d in cal:
        if d in w_s.index:
            nw = w_s.loc[d].values
            turn = np.abs(nw - cur).sum() / 2.0
            r_day = (1 - turn) * float(np.dot(cur, rets.loc[d].values)) - turn * 0.0005 * 2
            cur = nw
        else:
            r_day = float(np.dot(cur, rets.loc[d].values))
        port_r.append((d, r_day))
    pr = pd.Series(dict(port_r)).sort_index()
    pr = pr.loc["2012-01-01":]
    bench_r = (0.5 * g_ret + 0.5 * v_ret).reindex(pr.index).fillna(0)
    nav, bnav = (1+pr).cumprod(), (1+bench_r).cumprod()
    yrs = len(pr)/244.0
    cagr = (nav.iloc[-1]**(1/yrs)-1)*100
    bcagr = (bnav.iloc[-1]**(1/yrs)-1)*100
    rel_nav = nav / bnav
    ex_cagr = (rel_nav.iloc[-1]**(1/yrs)-1)*100
    ex_mdd = (rel_nav / rel_nav.cummax() - 1).min()*100
    mdd = (nav/nav.cummax()-1).min()*100
    # 逐年超额胜率
    yr_ex = {}
    for y, grp in pr.groupby(pr.index.year):
        bgrp = bench_r.loc[grp.index]
        yr_ex[y] = round((((1+grp).prod()/(1+bgrp).prod()) - 1)*100, 1)
    pos_yrs = sum(1 for v in yr_ex.values() if v > 0)
    print(f"\n【{conflict_rule}】 2012~2026")
    print(f"  策略年化 {cagr:.2f}%（等权基准 {bcagr:.2f}%）｜ 复合年化超额 {ex_cagr:.2f}% ｜ 超额最大回撤 {ex_mdd:.1f}% ｜ 绝对最大回撤 {mdd:.1f}% ｜ 年度正超额 {pos_yrs}/{len(yr_ex)} 年")
    print("  分年超额(%):", yr_ex)
    print("  最新风格信号（宏观值 %.2f，当前权重 成长 %.0f%%/价值 %.0f%%）：" % (m_avail.iloc[-1], w_s.iloc[-1][0]*100, w_s.iloc[-1][1]*100))
