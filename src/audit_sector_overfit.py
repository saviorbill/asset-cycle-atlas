# -*- coding: utf-8 -*-
import os, sys
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import build_sector_strat as S


def stat(r):
    r = r.dropna()
    nav = (1 + r).cumprod()
    yrs = len(r) / 252.0
    cagr = (nav.iloc[-1] ** (1/yrs) - 1) * 100
    vol = r.std() * np.sqrt(252)
    sh = r.mean() * 252 / vol if vol > 0 else 0
    mdd = (nav / nav.cummax() - 1).min() * 100
    return f"{cagr:.1f}% / 夏普{sh:.2f} / 回撤{mdd:.1f}%"


def main():
    cal, ret_t, amt_t, hyb_ret, is_etf, etf_c, sig_t, sig_g, rel_t, rel_g, b_nav = S.load_inputs()
    sub_cal = cal[cal >= "2017-01-06"]
    _wk = pd.Series(sub_cal, index=sub_cal).resample("W-FRI").last().dropna()
    fri = [v for k, v in _wk.items() if k <= sub_cal[-1]]
    fri_set = set(fri)

    def run_sim(wl_w, ws_w, win_l, win_s, cost=0.0005):
        sig_tl = (wl_w * (rel_t / rel_t.shift(win_l) - 1).rank(axis=1, pct=True)
                  + ws_w * (rel_t / rel_t.shift(win_s) - 1).rank(axis=1, pct=True)) * 100
        sig_gl = (wl_w * (rel_g / rel_g.shift(win_l) - 1).rank(axis=1, pct=True)
                  + ws_w * (rel_g / rel_g.shift(win_s) - 1).rank(axis=1, pct=True)) * 100
        w_cur, r_list = {}, []
        for dt in sub_cal:
            r_p = sum(wt * float(hyb_ret.loc[dt, g]) for g, wt in w_cur.items()) if w_cur else 0.0
            if dt in fri_set:
                mt = sig_tl.loc[dt].dropna().idxmax()
                cand = [g for g, th_name in S.SUB_TO_THEME.items() if th_name == mt]
                s = sig_gl.loc[dt, cand].dropna().nlargest(2)
                w_new = {g: float(wt) for g, wt in zip(s.index, S.SUB_WEIGHTS)}
                turn = sum(abs(w_new.get(g, 0) - w_cur.get(g, 0)) for g in set(w_new) | set(w_cur)) / 2.0
                if turn > 0.005:
                    r_p -= turn * cost * 2
                w_cur = w_new
            r_list.append(r_p)
        return pd.Series(r_list, index=sub_cal)

    base = run_sim(0.8, 0.2, 120, 20)
    print("=== 板块轮动策略（主线 Top1 + 细分 Top2 60/40）===")
    print("当前回测口径（周五收盘调仓吃次日全天收益，万五）:", stat(base))
    for cost, lab in [(0.0005, "万五"), (0.001, "千一"), (0.002, "千二")]:
        print(f"  成本单边 {lab}: {stat(run_sim(0.8, 0.2, 120, 20, cost=cost))}")

    # 精确重算：信号周五收盘后，下周一开盘成交（旧仓吃周一开盘前隔夜跳空，新仓吃开盘→收盘日内收益）
    # 用当日组收益与代表 ETF 的隔夜跳空比例近似拆分
    ed = pd.read_csv(S.ETF_DAILY_CSV, usecols=["ts_code", "trade_date", "open", "pre_close"])
    ed["date"] = pd.to_datetime(ed["trade_date"].astype(str))
    eb = pd.read_csv(S.ETF_BASIC_CSV)
    code2grp = {}
    for _, r in eb.iterrows():
        nm = str(r["name"])
        if "ETF" not in nm or "联接" in nm or r["fund_type"] != "股票型": continue
        if any(x in nm for x in ["港股", "香港", "中韩", "QDII", "恒生", "H股", "中概", "纳斯达克", "标普", "日经", "债", "黄金", "白银", "原油", "期货", "REIT"]): continue
        for grp, pat in S.SECTOR_GROUPS:
            if grp in S.GROUP_TO_IND and pd.Series([nm]).str.contains(pat, regex=True).iloc[0]:
                code2grp[r["ts_code"]] = grp; break
    ed = ed[ed.ts_code.isin(code2grp)].copy()
    ed["grp"] = ed.ts_code.map(code2grp)
    ed["gap"] = ed["open"].astype(float) / ed["pre_close"].astype(float) - 1.0
    ggap = ed.groupby(["date", "grp"])["gap"].median().unstack().reindex(sub_cal).reindex(columns=list(hyb_ret.columns)).fillna(0.0)

    w_cur, pend_w, r_open = {}, None, []
    for dt in sub_cal:
        is_exec = pend_w is not None
        if is_exec:
            old_on = sum(wt * float(ggap.loc[dt].get(g, 0.0)) for g, wt in w_cur.items())
            new_intra = sum(wt * ((1 + float(hyb_ret.loc[dt, g])) / (1 + float(ggap.loc[dt].get(g, 0.0))) - 1.0) for g, wt in pend_w.items())
            turn = sum(abs(pend_w.get(g, 0) - w_cur.get(g, 0)) for g in set(pend_w) | set(w_cur)) / 2.0
            r_p = old_on * (1 - turn) + new_intra - turn * 0.0005 * 2
            w_cur = pend_w
            pend_w = None
            r_open.append(r_p)
        else:
            r_open.append(sum(wt * float(hyb_ret.loc[dt, g]) for g, wt in w_cur.items()) if w_cur else 0.0)
        if dt in fri_set:
            mt = sig_t.loc[dt].dropna().idxmax()
            cand = [g for g, th_name in S.SUB_TO_THEME.items() if th_name == mt]
            s = sig_g.loc[dt, cand].dropna().nlargest(2)
            pend_w = {g: float(wt) for g, wt in zip(s.index, S.SUB_WEIGHTS)}
    r_open = pd.Series(r_open, index=sub_cal)
    print("修正为下周一开盘成交后（信号完全不变）:", stat(r_open))

    print("  -- 动量窗口 (win_l, win_s) 邻域（权重 80/20）--")
    for wl, ws in [(90, 20), (100, 20), (120, 20), (140, 20), (150, 20), (120, 10), (120, 30), (120, 40)]:
        print(f"    {wl}/{ws} 日 → {stat(run_sim(0.8, 0.2, wl, ws))}")
    print("  -- 长短动量权重邻域（120/20 日）--")
    for a1, b1 in [(1.0, 0.0), (0.9, 0.1), (0.8, 0.2), (0.7, 0.3), (0.6, 0.4)]:
        print(f"    {a1:.1f}/{b1:.1f} → {stat(run_sim(a1, b1, 120, 20))}")
    yr_ret = (1 + base).groupby(base.index.year).prod() - 1
    best_y = int(yr_ret.idxmax())
    print(f"  前段 2017-2021: {stat(base.loc[:'2021-12-31'])} ｜ 后段 2022至今: {stat(base.loc['2022-01-01':])}")
    print(f"  最佳年份 {best_y}（{yr_ret.max()*100:+.1f}%）剔除后 → {stat(base[base.index.year != best_y])}")
    print("  各年度收益:", {int(k): round(float(v*100),1) for k, v in yr_ret.items()})

if __name__ == "__main__":
    main()
