# -*- coding: utf-8 -*-
"""板块轮动（主板 Top1 主线 + 细分 Top2 60/40）回撤改进方向测试（离线，只读）。

对照：
  B0 基准（现状）
  V1 波动率目标缩放（20% / 25%）
  V2 市场状态闸门（沪深300 六维快频分：三级 / 二值）
  V3 绝对动量过滤（主线 120 日动量为负 → 换下一个为正的主线 / 空仓）
  V4 Top2 主线分散（两条主线各 50%，各自细分 60/40）
  V5 核心-卫星（50% 板块策略 + 50% 沪深300）
  V6 基准 + 闸门 + 波动率目标（组合）
成本同 build_sector_strat：单边万五按换手双边扣除。
"""
import os
import sys
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import build_sector_strat as S  # noqa: E402

COST = S.COST
CACHE = "/Users/kunrongcai/Desktop/资产数据/A股数据/应用数据/cache/"


def prep():
    cal, ret_t, amt_t, hyb_ret, is_etf, etf_c, sig_t, sig_g, rel_t, rel_g, b_nav = S.load_inputs()
    sub_cal = cal[cal >= "2017-01-06"]
    fri = [d for d in pd.Series(sub_cal, index=sub_cal).resample("W-FRI").last().dropna()]
    return dict(sub_cal=sub_cal, fri=fri, fri_set=set(fri), hyb_ret=hyb_ret, sig_t=sig_t,
                sig_g=sig_g, ret_t=ret_t, b_nav=b_nav, cal=cal)


def picker_base(d):
    def f(dt):
        mt = d["sig_t"].loc[dt].dropna().idxmax()
        cand = [g for g, th in S.SUB_TO_THEME.items() if th == mt]
        s = d["sig_g"].loc[dt, cand].dropna().nlargest(2)
        return {g: float(w) for g, w in zip(s.index, S.SUB_WEIGHTS)}
    return f


def run(d, picker):
    sub_cal, fri_set, hyb = d["sub_cal"], d["fri_set"], d["hyb_ret"]
    w_cur, r_l, turns = {}, [], []
    for dt in sub_cal:
        rp = sum(wt * float(hyb.loc[dt, g]) for g, wt in w_cur.items()) if w_cur else 0.0
        if dt in fri_set:
            w_new = picker(dt)
            turn = sum(abs(w_new.get(g, 0) - w_cur.get(g, 0)) for g in set(w_new) | set(w_cur)) / 2.0
            if turn > 0.005:
                rp -= turn * COST * 2
            turns.append(turn)
            w_cur = w_new
        r_l.append(rp)
    return pd.Series(r_l, index=sub_cal), float(np.sum(turns))


def overlay(d, r, gate=None, vol_target=None, cap=1.5):
    """gate / 目标波动缩放（周度采样，平滑到日）→ 乘数 × 收益；再扣乘数变化的换手成本。"""
    s = pd.Series(1.0, index=r.index)
    if gate is not None:
        s = s * gate
    if vol_target is not None:
        rv = r.rolling(20).std() * np.sqrt(252)
        vs = (vol_target / rv).clip(upper=cap)
        # 用当周周五的缩放，下周生效
        vs_w = vs.shift(1).reindex(d["fri"]).ffill()
        s = s * vs_w.reindex(r.index).ffill().fillna(1.0)
    cost = s.diff().abs().fillna(0) * COST * 2
    return r * s - cost


def gate_series(d, levels="3"):
    f = pd.read_parquet(CACHE + "fast_hs300.parquet")["fast"]
    fw = f.reindex(d["fri"]).shift(1)          # 周五收盘的评分 → 下一周生效
    if levels == "3":
        g = pd.Series(np.where(fw >= 0, 1.0, np.where(fw >= -0.5, 0.5, 0.0)), index=fw.index)
    else:
        g = (fw >= 0).astype(float)
    return g.reindex(d["sub_cal"]).ffill().fillna(1.0)


def report(d, r, label):
    nav = (1 + r).cumprod()
    st = S.perf_detail(nav, r, d["sub_cal"])
    yrs = (d["sub_cal"][-1] - d["sub_cal"][0]).days / 365.25
    print("  %-30s 年化 %+6.2f%% vol %5.2f%% 夏普 %5.2f 回撤 %6.2f%% 卡玛 %5.2f 最长水下 %3d 天" %
          (label, st["cagr"], st["vol"], st["sharpe"], st["mdd"], st["calmar"], st["max_uw"]))
    return st


def main():
    d = prep()
    print("  区间: %s ~ %s" % (d["sub_cal"][0].date(), d["sub_cal"][-1].date()))
    print("\n=== 板块轮动：改进方向对照 ===")
    base_r, base_turn = run(d, picker_base(d))
    report(d, base_r, "B0 基准（现状）")

    # V1 波动率目标
    r20 = overlay(d, base_r, vol_target=0.20)
    r25 = overlay(d, base_r, vol_target=0.25)
    report(d, r20, "V1 波动率目标 20%")
    report(d, r25, "V1 波动率目标 25%")

    # V2 闸门
    g3 = gate_series(d, "3")
    g2 = gate_series(d, "2")
    report(d, overlay(d, base_r, gate=g3), "V2 闸门 三级(≥0满/−0.5半/清)")
    report(d, overlay(d, base_r, gate=g2), "V2 闸门 二值(≥0)")

    # V3 绝对动量过滤
    th_nav = (1 + d["ret_t"]).cumprod()
    mom120 = th_nav / th_nav.shift(120) - 1.0

    def picker_mom(dt):
        order = d["sig_t"].loc[dt].dropna().sort_values(ascending=False).index
        mt = None
        for m in order:
            if pd.notna(mom120.loc[dt, m]) and mom120.loc[dt, m] > 0:
                mt = m
                break
        if mt is None:
            return {}
        cand = [g for g, th in S.SUB_TO_THEME.items() if th == mt]
        s = d["sig_g"].loc[dt, cand].dropna().nlargest(2)
        return {g: float(w) for g, w in zip(s.index, S.SUB_WEIGHTS)}
    r_mom, _ = run(d, picker_mom)
    report(d, r_mom, "V3 绝对动量过滤(120日)")

    # V4 Top2 主线
    def picker_top2(dt):
        mts = d["sig_t"].loc[dt].dropna().nlargest(2).index
        w = {}
        for mt in mts:
            cand = [g for g, th in S.SUB_TO_THEME.items() if th == mt]
            s = d["sig_g"].loc[dt, cand].dropna().nlargest(2)
            for g, wt in zip(s.index, S.SUB_WEIGHTS):
                w[g] = w.get(g, 0.0) + 0.5 * float(wt)
        return w
    r_top2, _ = run(d, picker_top2)
    report(d, r_top2, "V4 Top2 主线分散")

    # V5 核心-卫星 50/50
    hs = d["b_nav"].pct_change(fill_method=None).fillna(0).reindex(d["sub_cal"])
    report(d, 0.5 * base_r + 0.5 * hs, "V5 核心-卫星 50%板块+50%沪深300")

    # V6 组合：闸门三级 + 波动率目标 20%
    report(d, overlay(d, base_r, gate=g3, vol_target=0.20), "V6 闸门三级 + 波动率目标20%")
    report(d, overlay(d, base_r, gate=g2, vol_target=0.20), "V6 闸门二值 + 波动率目标20%")

    print("\n  年化换手（Σturn / 年，基准）: %.1f" % (base_turn / ((d["sub_cal"][-1] - d["sub_cal"][0]).days / 365.25)))

    print("\n=== 子样本：年化 / 夏普 / 回撤 ===")
    sub = [("2017-2021", "2017-01-01", "2021-12-31"), ("2022 至今", "2022-01-01", None),
           ("近5年", "2021-12-21", None), ("近3年", "2023-12-21", None)]
    variants = [("B0 基准", base_r), ("V1 波动率20%", r20), ("V2 闸门三级", overlay(d, base_r, gate=g3)),
                ("V6 闸门三级+波动20%", overlay(d, base_r, gate=g3, vol_target=0.20))]
    for label, r in variants:
        row = []
        for nm, s0, e1 in sub:
            x = r.loc[s0:(e1 if e1 else None)].dropna()
            st = S.perf_detail((1 + x).cumprod(), x, x.index)
            row.append("%s %+.1f%%/%.2f/%.1f%%" % (nm, st["cagr"], st["sharpe"], st["mdd"]))
        print("  %-22s | %s" % (label, " ｜ ".join(row)))


if __name__ == "__main__":
    main()
