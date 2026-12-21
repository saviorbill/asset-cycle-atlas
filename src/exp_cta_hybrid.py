# -*- coding: utf-8 -*-
"""CTA：方向周度 + 风控日频 的混合方案测试（离线，只读，不改 web/）。

对照：
  A 日频（现状）
  B 周度（周五收盘信号 → 下一交易日开始持有，周内不变；= 模拟盘口径）
  C 混合：方向/单位周度（同样取周五收盘信号），板块预算/总敞口/目标波动日频
成本统一用「实际暴露变化」计：COST=0.0004 × Σ|Δ exposure|。
"""
import os
import sys
import inspect
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import build_cta as B  # noqa: E402
from exp_cta_daily_vs_weekly import perf  # noqa: E402

COST = 0.0004


def parts():
    data = B.load_continuous()
    carry = B.load_carry_panel()
    src = inspect.getsource(B.compute_cta)
    src = src.replace("return daily_ret, sig_rows, weights_now, latest_day, fri_pools[-3:]",
                      "return daily_ret, sig_rows, weights_now, latest_day, fri_pools[-3:], signed_units, raw_w, cal, is_fri, sec_scale, scale_cap, vol_scale, port_raw")
    ns = dict(B.__dict__)
    exec(src, ns)
    out = ns["compute_cta"](data, carry, B.TARGET_VOL)
    return data, out


def main():
    data, out = parts()
    (daily_ret, sig_rows, weights_now, latest_day, ph, su, rw, cal, is_fri, ss, cap, vs, praw) = out
    n = len(cal)
    r_asset = pd.DataFrame({k: df.a_close.pct_change(fill_method=None).reindex(cal).fillna(0) for k, df in data.items()})
    sec_map = {k: k.split("_")[0] for k in data}
    secs = ["金属", "黑色", "能化", "农产", "新能源"]

    # 周五信号 → 下一交易日（周一）快照
    lev2 = np.zeros(n, dtype=int)
    last = -1
    for i in range(n):
        lev2[i] = (last + 1) if last >= 0 else 0
        if is_fri[i]:
            last = i
    lev2 = np.clip(lev2, 0, n - 1)

    def sec_scale_of(rwm):
        sec = pd.DataFrame(0.0, index=cal, columns=secs)
        for k in data:
            sec[sec_map[k]] = sec[sec_map[k]] + rwm[k]
        tot = sec.sum(axis=1).replace(0, np.nan)
        sc = sec.copy()
        for c in secs:
            ex = sec[c] > tot / 3.0
            sc.loc[ex, c] = (tot[ex] / 3.0 / sec.loc[ex, c]).values
        return sc.fillna(1.0)

    def exposure(su_m, rwm, ssv, capv, vsv):
        rets = pd.DataFrame({k: su_m[k] * ssv[sec_map[k]] * r_asset[k] for k in data})
        praw_x = rets.mul(capv, axis=0).sum(axis=1)
        w = pd.DataFrame({k: su_m[k] * ssv[sec_map[k]] * capv * vsv for k in data})
        return praw_x, w

    def finish(praw_x, w, label, wstart="2012-01-01"):
        cost = w.diff().abs().sum(axis=1) * COST
        ret = praw_x * 1 - cost + 0.015 / 244.0 if False else None
        return praw_x, cost

    def summarize(ret, label, windows):
        out = {}
        for nm, s in windows:
            x = ret.loc[s:].dropna()
            p = perf(x)
            out[nm] = p
            print("  %-34s %-8s 年化 %+6.2f%% vol %5.2f%% 夏普 %5.2f 回撤 %6.2f%% 卡玛 %5.2f" %
                  (label, nm, p["cagr"], p["vol"], p["sharpe"], p["mdd"], p["calmar"]))
        return out

    windows = [("全样本", "2012-01-01"), ("近5年", "2021-12-21"), ("近3年", "2023-12-21")]
    print("=== CTA 三种调仓口径（成本统一按实际暴露变化 × 0.0004）===")

    # A 日频（现状）—— 用原始 daily_ret（原始成本口径）
    summarize(daily_ret, "A 日频（原始成本口径）", windows)

    # 统一成本口径：先算暴露
    # A: su * ss * cap * vs
    praw_d, w_d = exposure(su, rw, ss, cap, vs)
    turn_d = w_d.diff().abs().sum(axis=1) * COST
    ret_d = praw_d * vs - turn_d + 0.015 / 244.0
    summarize(ret_d, "A 日频（统一成本）", windows)

    # B 周度：su_w、rw_w 周度冻结；ss/cap/vs 用周度重算
    suw = su.iloc[lev2].set_axis(cal)
    rww = rw.iloc[lev2].set_axis(cal)
    ssw = sec_scale_of(rww)
    gw = rww.sum(axis=1)
    capw = np.where(gw > 3.5, 3.5 / gw.replace(0, np.nan), 1.0)
    praw_w, _ = exposure(suw, rww, ssw, capw, 1.0)
    rvw = praw_w.ewm(halflife=20).std().shift(1) * np.sqrt(244)
    vsw = (B.TARGET_VOL / rvw.replace(0, np.nan)).clip(upper=2.5).fillna(1.0)
    _, w_w = exposure(suw, rww, ssw, capw, vsw)
    turn_w = w_w.diff().abs().sum(axis=1) * COST
    ret_w = praw_w * vsw - turn_w + 0.015 / 244.0
    summarize(ret_w, "B 周度（周五信号→周一）", windows)

    # C 混合：方向/单位周度（同 suw），板块/总敞口/目标波动日频（用日频 rw 的 ss、cap）
    #   vol_scale 用混合自身的 EWM
    praw_c, _ = exposure(suw, rw, ss, cap, 1.0)
    rvc = praw_c.ewm(halflife=20).std().shift(1) * np.sqrt(244)
    vsc = (B.TARGET_VOL / rvc.replace(0, np.nan)).clip(upper=2.5).fillna(1.0)
    _, w_c = exposure(suw, rw, ss, cap, vsc)
    turn_c = w_c.diff().abs().sum(axis=1) * COST
    ret_c = praw_c * vsc - turn_c + 0.015 / 244.0
    summarize(ret_c, "C 混合：方向周度+风控日频", windows)

    print("\n  年化换手（Σ|Δ暴露| / 年，2012 起）:")
    for lab, wm in [("A 日频", w_d), ("B 周度", w_w), ("C 混合", w_c)]:
        tv = wm.diff().abs().sum(axis=1).loc["2012-01-01":]
        print("   %-8s %.1f ｜ 成本拖累 %.2f%%/年" % (lab, tv.sum() / 14.9, tv.sum() * COST / 14.9 * 100))

    print("\n=== 分年度（A 日频 / B 周度 / C 混合）===")
    for y in range(2012, 2027):
        a = daily_ret[daily_ret.index.year == y]
        b = ret_w[ret_w.index.year == y]
        c = ret_c[ret_c.index.year == y]
        if len(a) < 20:
            continue
        print("  %d: A %+7.1f%%  B %+7.1f%%  C %+7.1f%%" %
              (y, ((1 + a).prod() - 1) * 100, ((1 + b).prod() - 1) * 100, ((1 + c).prod() - 1) * 100))


if __name__ == "__main__":
    main()
