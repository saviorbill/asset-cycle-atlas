# -*- coding: utf-8 -*-
"""前沿文献改进版海龟回测（P0 + P1） vs 原版海龟

对比变体：
  V0 原版海龟：55/20 单信号 + 2×ATR 盘中止损 + 4 次金字塔（复用 exp_turtle_cta，夏普 0.79）
  V1 多周期集成：20/10、55/20、120/60 三通道投票（3/3 一致=1 单位，2/3=0.5 单位），
                  纯收盘通道离场（取消盘中紧止损），不做金字塔
  V2 P0 完整版：V1 + 组合目标波动 12%（20 日 EWMA 已实现波动缩放，上限 2.5 倍，总敞口≤3 倍）
  V3 P0+P1：V2 + ER120 过滤（近 120 日趋势效率比 <0.08 不开新仓，已有持仓按通道离场）
  V4 P0+P1+放宽止损：V3 + 3.5×ATR 收盘止损（检验灾难保险是否有增量）
执行口径：信号滞后 1 日（close[t-1] 生成，t 日持有），成本双边万二+滑点万二，闲置资金 1.5%/年。
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR  # noqa: E402
from exp_turtle_cta import load_continuous, run_turtle, perf, COST  # noqa: E402

WINDOWS = [(20, 10), (55, 20), (120, 60)]


def donchian_state(df, win_in, win_out):
    hi_in = df.a_high.shift(1).rolling(win_in).max()
    lo_in = df.a_low.shift(1).rolling(win_in).min()
    hi_out = df.a_high.shift(1).rolling(win_out).max()
    lo_out = df.a_low.shift(1).rolling(win_out).min()
    cv = df.a_close.values
    hi_in_v, lo_in_v = hi_in.values, lo_in.values
    hi_out_v, lo_out_v = hi_out.values, lo_out.values
    st = np.zeros(len(df))
    p = 0
    for i in range(len(df)):
        if np.isfinite(hi_in_v[i]) and np.isfinite(lo_out_v[i]):
            # 先离场：多单跌破 win_out 日低点，空单突破 win_out 日高点
            if p == 1 and cv[i] < lo_out_v[i]:
                p = 0
            elif p == -1 and cv[i] > hi_out_v[i]:
                p = 0
            # 再入场：空仓时突破 win_in 日通道
            if p == 0:
                if cv[i] > hi_in_v[i]:
                    p = 1
                elif cv[i] < lo_in_v[i]:
                    p = -1
        st[i] = p
    return pd.Series(st, index=df.index)


def eval_ensemble(data, target_vol=None, er_min=None, atr_stop_mult=None):
    # 公共日历
    cal = pd.DatetimeIndex(sorted(set().union(*[set(d.index) for d in data.values()])))
    cal = cal[(cal >= "2011-06-01") & (cal <= "2026-11-30")]
    rets = pd.DataFrame(0.0, index=cal, columns=data.keys())
    traded = pd.DataFrame(False, index=cal, columns=data.keys())
    units_df = pd.DataFrame(0.0, index=cal, columns=data.keys())
    allowed = pd.Series(True, index=cal)

    for k, df in data.items():
        ens = sum(donchian_state(df, wi, wo) for wi, wo in WINDOWS)
        # 3 通道一致 = 1 单位，2 通道一致 = 0.5 单位
        conv = ens / 3.0
        conv = conv.where(conv.abs() >= 0.5, 0.0)
        atr_pct = df.atr_pct.fillna(0.02)
        unit_frac = (0.01 / atr_pct).clip(upper=0.25)
        u = (conv.abs() * unit_frac).clip(upper=1.0)
        er120 = (df.a_close.diff(120).abs() / df.a_close.diff().abs().rolling(120).sum())
        if er_min is not None:
            ok = er120 >= er_min
            prev_sign = np.sign(u.shift(1).fillna(0))
            u = u.where(ok | (np.sign(u) == prev_sign), 0.0)
        if atr_stop_mult is not None:
            # 简化收盘止损：当日反向跌幅超过 atr_stop_mult × ATR 则平仓
            ret_d = df.a_close.pct_change(fill_method=None)
            stop_hit = (np.sign(u) * ret_d < -atr_stop_mult * atr_pct)
            u = u.where(~stop_hit, 0.0)
        # 信号滞后 1 日执行
        pos_signed = (np.sign(conv) * u).shift(1).fillna(0.0)
        r_d = df.a_close.pct_change(fill_method=None).fillna(0.0)
        rets[k] = pos_signed.reindex(cal).fillna(0.0) * r_d.reindex(cal).fillna(0.0)
        u_cal = u.abs().reindex(cal).ffill().fillna(0.0)
        u_cal.loc[cal > df.index.max()] = 0.0
        units_df[k] = u_cal
        traded[k] = pd.Series(cal.isin(df.index), index=cal)

    # 总敞口上限 3 倍（按当日目标单位缩放）
    gross = units_df.sum(axis=1)
    scale_cap = np.where(gross > 3.0, 3.0 / gross.replace(0, np.nan), 1.0)
    port_raw = (rets.mul(scale_cap, axis=0)).sum(axis=1)
    # 组合目标波动：用截至昨日的 20 日 EWMA 波动缩放（无未来函数）
    if target_vol is not None:
        rv = port_raw.ewm(halflife=20).std().shift(1) * np.sqrt(244)
        vol_scale = (target_vol / rv.replace(0, np.nan)).clip(upper=2.5).fillna(1.0)
        port_ret = port_raw * vol_scale
    else:
        port_ret = port_raw
    turnover = (units_df.diff().abs().where(traded, 0.0).sum(axis=1) * COST)  # 双边万二+滑点万二
    port_ret = port_ret - turnover + 0.015 / 244.0
    return port_ret


def main():
    data = load_continuous()
    r0, _, _ = run_turtle(data, pyramid=True, long_short=True)
    variants = [
        ("V0 原版海龟（55/20+2ATR止损+4次加仓）", r0),
        ("V1 多周期集成（纯通道离场·无止损）", eval_ensemble(data)),
        ("V2 P0：多周期集成 + 组合目标波动12%", eval_ensemble(data, target_vol=0.12)),
        ("V3 P0+P1：+ ER120≥0.08 过滤", eval_ensemble(data, target_vol=0.12, er_min=0.08)),
        ("V4 P0+P1：+ 3.5×ATR 收盘止损", eval_ensemble(data, target_vol=0.12, er_min=0.08, atr_stop_mult=3.5)),
    ]
    for name, r in variants:
        r = r.loc["2012-01-01":"2026-11-30"]
        print("\n== %s ==" % name)
        for lbl, sub in [("2012-2026", r), ("2016-2026", r.loc["2016-01-01":]), ("2020-2026", r.loc["2020-01-01":])]:
            print("  %-10s %s" % (lbl, perf(sub)))
        if name.startswith(("V2", "V3")):
            yr = ((1 + r).resample("YE").prod() - 1) * 100
            print("  分年度:", {k.year: round(float(v), 1) for k, v in yr.items()})


if __name__ == "__main__":
    main()
