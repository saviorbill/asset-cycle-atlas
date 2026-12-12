# -*- coding: utf-8 -*-
"""10 万小资金海龟策略（小合约单手版）

品种池：单手名义本金 ≤5 万元的 7 个高流动性商品（玉米/螺纹/PTA/豆粕/甲醇/沥青/塑料）
规则：
  - 55 日突破入场（多/空），20 日反向通道或 2×ATR 止损离场（昨日已确定的止损线）
  - 每个信号只做 1 手，不加仓；周五收盘出信号，下周一开盘成交
  - 总保证金占用 ≤ 25% 权益（超出则按综合分优先保留，不开新仓）
  - 闲置资金按 1.5%/年计息；成本：手续费万二 + 每手 1 跳滑点（双边）
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from exp_cta_enhance import load_continuous  # noqa: E402
from exp_turtle_improved import donchian_state  # noqa: E402
from exp_turtle_cta import perf  # noqa: E402

SMALL_POOL = {"农产_C.DCE": 10, "黑色_RB.SHF": 10, "能化_TA.ZCE": 5, "农产_M.DCE": 10,
              "能化_MA.ZCE": 10, "能化_BU.SHF": 10, "能化_L.DCE": 5}
MARGIN_RATE = 0.12


def main():
    all_data = load_continuous()
    data = {k: all_data[k] for k in SMALL_POOL}
    cal = pd.DatetimeIndex(sorted(set().union(*[set(d.index) for d in data.values()])))
    cal = cal[(cal >= "2011-06-01") & (cal <= "2026-11-30")]
    eq0 = 100_000.0
    eq = eq0
    peak = eq0
    states = {k: dict(dir=0, stop=0.0, peak=0.0, entry_px=0.0) for k in data}
    trades = []
    navs = []
    fridays = cal.dayofweek == 4

    for i in range(1, len(cal)):
        d_prev, d = cal[i - 1], cal[i]
        day_pnl = 0.0
        margin_used = 0.0
        # 1) 已有 1 手持仓：隔夜收益 + 盘中止损检查
        for k, st in states.items():
            if st["dir"] == 0:
                continue
            df = data[k]
            if d_prev not in df.index or d not in df.index:
                continue
            mult = SMALL_POOL[k]
            p_row, c = df.loc[d_prev], df.loc[d]
            sc_prev = p_row.close / p_row.a_close  # 昨日复权比例（换月安全）
            # 持仓收益：复权价变动换算为昨日真实点数 × 乘数
            day_pnl += st["dir"] * (c.a_close - p_row.a_close) * sc_prev * mult
            margin_used += c.close * mult * MARGIN_RATE
            stopped = (st["dir"] > 0 and c.a_low <= st["stop"]) or (st["dir"] < 0 and c.a_high >= st["stop"])
            ch_exit = (st["dir"] > 0 and p_row.a_close < p_row.ll20) or \
                      (st["dir"] < 0 and p_row.a_close > p_row.hh20)
            if stopped or ch_exit:
                exit_a = st["stop"] if stopped else c.a_close
                pnl = st["dir"] * (exit_a - st["entry_px"]) * sc_prev * mult - 2.0 - mult
                eq += pnl
                day_pnl += pnl - st["dir"] * (c.a_close - p_row.a_close) * sc_prev * mult
                trades.append(dict(sym=k, open=st["open_d"].strftime("%Y-%m-%d"), close=d.strftime("%Y-%m-%d"),
                                   dir="多" if st["dir"] > 0 else "空", pnl=round(pnl, 1),
                                   weeks=(d - st["open_d"]).days / 7.0))
                st.update(dir=0)
        # 2) 周五收盘后生成信号（下周一开盘近似用周五收盘成交，含滑点）
        if fridays[i]:
            # 当前保证金占用
            for k, st in states.items():
                if st["dir"] != 0:
                    pass
            for k, st in states.items():
                if st["dir"] == 0:
                    df = data[k]
                    if d not in df.index:
                        continue
                    p = df.loc[d]
                    if not np.isfinite(p.hh55) or not np.isfinite(p.atr_pct):
                        continue
                    sig = 1 if p.a_close > p.hh55 else (-1 if p.a_close < p.ll55 else 0)
                    if sig != 0:
                        lot_m = p.close * SMALL_POOL[k] * MARGIN_RATE
                        # 保证金上限 25% + 单手止损风险 ≤ 3% 权益（10万账户可放宽到2%）
                        risk_lot = 2 * p.atr * SMALL_POOL[k]
                        if margin_used + lot_m <= eq * 0.25 and risk_lot <= eq * 0.03:
                            entry_real = p.a_close + sig * 0.5  # 复权价入场（含0.5点滑点），平仓时统一按复权比例换算
                            states[k].update(dir=sig, entry_px=entry_real, peak=p.a_close,
                                             stop=p.a_close - sig * 2 * p.atr, open_d=d)
                            margin_used += lot_m
        # 收盘后更新止损线（供次日盘中使用）
        for k, st in states.items():
            if st["dir"] == 0 or d not in data[k].index:
                continue
            c = data[k].loc[d]
            if st["dir"] > 0:
                st["peak"] = max(st["peak"], c.a_high)
                st["stop"] = max(st["stop"], st["peak"] - 2 * data[k].loc[d_prev].atr)
            else:
                st["peak"] = min(st["peak"], c.a_low)
                st["stop"] = min(st["stop"], st["peak"] + 2 * data[k].loc[d_prev].atr)
        day_pnl += max(0.0, eq - margin_used) * 0.015 / 244.0
        eq += day_pnl
        peak = max(peak, eq)
        navs.append((d, eq))

    s = pd.Series(dict(navs)).sort_index()
    ret = s.pct_change(fill_method=None).fillna(0)
    r_sub = ret.loc["2012-01-01":"2026-11-30"]
    p = perf(r_sub)
    tr = pd.DataFrame(trades)
    print("== 10 万小资金海龟（7 个小合约、每信号 1 手、不加仓、保证金≤25%）==")
    print("  2012-2026：%s | 期末权益 %.0f 元" % (p, eq))
    print("  2016-2026：%s" % perf(ret.loc["2016-01-01":"2026-11-30"]))
    if len(tr):
        print("  总交易 %d 笔，胜率 %.1f%%，平均每笔盈亏 %.0f 元，中位持有 %.1f 周"
              % (len(tr), (tr.pnl > 0).mean() * 100, tr.pnl.mean(), tr.weeks.median()))
        yr = tr.groupby(tr.close.str[:4])["pnl"].sum().to_dict()
        print("  分年度已平仓盈亏:", {k: round(v, 0) for k, v in yr.items()})


if __name__ == "__main__":
    main()
