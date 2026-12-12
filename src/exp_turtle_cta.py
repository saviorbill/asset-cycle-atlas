# -*- coding: utf-8 -*-
"""经典海龟策略在商品期货上的回测（2012-01 ~ 2026-11）

品种池：22 个流动性较好的商品期货（金属 6 + 黑色 3 + 能化 5 + 农产品 8），主力映射连续复权。
规则（原版海龟 S2，日线信号、次日开盘成交）：
  - 入场：前收盘突破 55 日最高/最低 → 次日开盘做多/做空 1 个单位
  - 加仓：每顺向移动 0.5×ATR20 加 1 个单位，单品种最多 4 个单位（金字塔）
  - 离场：前收盘反向突破 20 日通道，或触及 2×ATR 移动止损 → 次日开盘/止损价全平
  - 仓位：1 单位名义本金 = 组合权益 × 1% / ATR%；组合总名义敞口 ≤ 3 倍权益（约 35% 保证金上限）
  - 组合风控：同板块同向 ≤ 6 单位，全组合同向 ≤ 12 单位
  - 成本：双边万二 + 0.02% 滑点；闲置资金按年化 1.5% 计息
"""
import glob
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR, CMDTY_DIR  # noqa: E402

CMD_DIR = os.path.join(CMDTY_DIR, "fut_cmdty")
SECTOR = {"CU": "金属", "AL": "金属", "ZN": "金属", "AU": "金属", "AG": "金属", "RB": "黑色",
          "I": "黑色", "J": "黑色", "JM": "黑色", "SC": "能化", "RU": "能化", "BU": "能化",
          "TA": "能化", "MA": "能化", "L": "能化", "M": "农产", "Y": "农产", "P": "农产",
          "SR": "农产", "CF": "农产", "C": "农产", "A": "农产", "LH": "农产", "LC": "新能源", "PS": "新能源"}
COST = 0.0002 + 0.0002  # 双边万二 + 滑点万二


def load_continuous():
    out = {}
    for mp_fp in sorted(glob.glob(os.path.join(CMD_DIR, "map_*.parquet"))):
        sym = os.path.basename(mp_fp)[4:-8]
        mp = pd.read_parquet(mp_fp)
        mp["dt"] = pd.to_datetime(mp.trade_date.astype(str))
        mp = mp.sort_values("dt").set_index("dt")["mapping_ts_code"]
        rows = []
        for c, grp in mp.groupby(mp):
            fp = os.path.join(CMD_DIR, "bar_%s.parquet" % c)
            if not os.path.exists(fp):
                continue
            b = pd.read_parquet(fp)
            b["dt"] = pd.to_datetime(b.trade_date.astype(str))
            b = b.set_index("dt").reindex(grp.index)
            for col in ["open", "high", "low", "close", "pre_close"]:
                b[col] = pd.to_numeric(b[col], errors="coerce")
            b["ret"] = b.close / b.pre_close - 1.0
            rows.append(b[["open", "high", "low", "close", "pre_close", "ret"]])
        if not rows:
            continue
        df = pd.concat(rows).sort_index()
        df = df[~df.index.duplicated(keep="last")].dropna(subset=["close", "pre_close"])
        df = df[df.ret.abs() < 0.25]  # 剔除异常报价
        adj = 1000.0 * (1.0 + df.ret.fillna(0)).cumprod()
        scale = adj / df.close
        df["a_close"] = adj
        df["a_open"] = df.open * scale
        df["a_high"] = df.high * scale
        df["a_low"] = df.low * scale
        prev = df.a_close.shift(1)
        tr = np.maximum.reduce([(df.a_high - df.a_low).values,
                                (df.a_high - prev).abs().values,
                                (df.a_low - prev).abs().values])
        df["atr"] = pd.Series(tr, index=df.index).rolling(20).mean()
        df["atr_pct"] = df.atr / df.a_close
        df["hh55"] = df.a_high.shift(1).rolling(55).max()
        df["ll55"] = df.a_low.shift(1).rolling(55).min()
        df["hh20"] = df.a_high.shift(1).rolling(20).max()
        df["ll20"] = df.a_low.shift(1).rolling(20).min()
        out[SECTOR[sym.split(".")[0]] + "_" + sym] = df
    return out


def perf(x):
    x = x.dropna()
    nav = (1 + x).cumprod()
    yrs = len(x) / 244.0
    cagr = nav.iloc[-1] ** (1 / yrs) - 1
    vol = x.std() * np.sqrt(244)
    dn = x[x < 0]
    dvol = dn.std() * np.sqrt(244)
    return dict(cagr=round(cagr * 100, 2), sharpe=round(x.mean() * 244 / vol, 2),
                sortino=round(x.mean() * 244 / dvol, 2) if dvol > 0 else np.nan,
                mdd=round((nav / nav.cummax() - 1).min() * 100, 2),
                vol=round(vol * 100, 2), win=round((x > 0).mean() * 100, 1))


def run_turtle(data, pyramid=True, long_short=True):
    # 公共交易日历（2011 起预热）
    cal = sorted(set().union(*[set(d.index) for d in data.values()]))
    cal = pd.DatetimeIndex(cal)
    cal = cal[cal >= "2011-06-01"]
    keys = list(data.keys())
    equity, peak_eq = 1.0, 1.0
    nav_series, pos_records = [], []
    st = {k: dict(dir=0, units=0, last_add=0.0, stop=0.0, peak=0.0) for k in keys}
    cost_total = 0.0

    for t in range(1, len(cal)):
        d_prev, d = cal[t - 1], cal[t]
        day_pnl = 0.0
        gross_notional = 0.0
        long_u = sum(st[k]["units"] for k in keys if st[k]["dir"] > 0)
        short_u = sum(st[k]["units"] for k in keys if st[k]["dir"] < 0)
        sec_l, sec_s = {}, {}
        for k in keys:
            s = k.split("_")[0]
            if st[k]["dir"] > 0:
                sec_l[s] = sec_l.get(s, 0) + st[k]["units"]
            elif st[k]["dir"] < 0:
                sec_s[s] = sec_s.get(s, 0) + st[k]["units"]

        for k in keys:
            df = data[k]
            sname = k.split("_")[0]
            sec = SECTOR.get(sname, sname)
            if d_prev not in df.index or d not in df.index:
                continue
            p, c = df.loc[d_prev], df.loc[d]
            if not np.isfinite(p.atr_pct) or p.atr_pct <= 0:
                continue
            s = st[k]
            o, h, l, cl = c.a_open, c.a_high, c.a_low, c.a_close
            scale_ratio = o / p.a_close if p.a_close > 0 else 1.0
            unit_frac = min(0.01 / p.atr_pct, 0.25)  # 单单位名义本金 ≤ 25% 权益
            if s["units"] > 0:
                day_pnl += s["dir"] * s["units"] * unit_frac * (cl / p.a_close - 1.0)
                # 止损 / 反向通道离场：盘中止损只用昨日已确定的 stop（避免同一根K线高低点时序穿帮）
                stopped = (s["dir"] > 0 and l <= s["stop"]) or (s["dir"] < 0 and h >= s["stop"])
                ch_exit = (s["dir"] > 0 and p.a_close < p.ll20) or (s["dir"] < 0 and p.a_close > p.hh20)
                if stopped:
                    # 盘中止损：按止损价（跳空则按开盘价）修正当日已实现收益
                    fill = o if (s["dir"] > 0 and o < s["stop"]) or (s["dir"] < 0 and o > s["stop"]) else s["stop"]
                    day_pnl -= s["dir"] * s["units"] * unit_frac * (cl / fill - 1.0)
                    day_pnl -= s["units"] * unit_frac * COST
                    cost_total += s["units"] * unit_frac * COST
                    s.update(dir=0, units=0)
                elif ch_exit:
                    day_pnl -= s["units"] * unit_frac * COST
                    cost_total += s["units"] * unit_frac * COST
                    s.update(dir=0, units=0)
                else:
                    # 金字塔加仓（最多 4 单位）
                    max_u = 4 if pyramid else 1
                    dir_u = long_u if s["dir"] > 0 else short_u
                    dir_sec = sec_l if s["dir"] > 0 else sec_s
                    if s["units"] < max_u and dir_u < 12 and dir_sec.get(sec, 0) < 6 and \
                       gross_notional + unit_frac <= 3.0:
                        step = 0.5 * p.atr
                        trig = s["last_add"] + s["dir"] * step
                        if (s["dir"] > 0 and cl >= trig) or (s["dir"] < 0 and cl <= trig):
                            s["units"] += 1
                            s["last_add"] = cl
                            if s["dir"] > 0:
                                long_u += 1; sec_l[sec] = sec_l.get(sec, 0) + 1
                            else:
                                short_u += 1; sec_s[sec] = sec_s.get(sec, 0) + 1
                            gross_notional += unit_frac * equity
                            day_pnl -= unit_frac * COST
                            cost_total += unit_frac * COST
                if s["units"] > 0:
                    notional = s["units"] * unit_frac * equity
                    gross_notional += notional
                    # 收盘后更新峰值与 2×ATR 止损线，供次日使用
                    if s["dir"] > 0:
                        s["peak"] = max(s["peak"], h)
                        s["stop"] = max(s["stop"], s["peak"] - 2 * p.atr)
                    else:
                        s["peak"] = min(s["peak"], l)
                        s["stop"] = min(s["stop"], s["peak"] + 2 * p.atr)
            # 空仓开仓（次日开盘）
            if s["units"] == 0:
                sig = 0
                if p.a_close > p.hh55:
                    sig = 1
                elif p.a_close < p.ll55 and long_short:
                    sig = -1
                if sig != 0 and gross_notional + unit_frac <= 3.0:
                    if (sig > 0 and long_u + 1 <= 12 and sec_l.get(sec, 0) + 1 <= 6) or \
                       (sig < 0 and short_u + 1 <= 12 and sec_s.get(sec, 0) + 1 <= 6):
                        s.update(dir=sig, units=1, last_add=o, peak=o, stop=o - sig * 2 * p.atr)
                        if sig > 0:
                            long_u += 1; sec_l[sec] = sec_l.get(sec, 0) + 1
                        else:
                            short_u += 1; sec_s[sec] = sec_s.get(sec, 0) + 1
                        day_pnl -= unit_frac * COST
                        cost_total += unit_frac * COST
            pos_records.append((d, k, s["dir"] * s["units"]))
        # 闲置现金收益（敞口 ≤ 3 倍，保证金按 15% 估算占用）
        margin_used = min(gross_notional, 3.0) * 0.15
        day_pnl += max(0.0, 1.0 - margin_used) * 0.015 / 244.0
        equity *= (1.0 + day_pnl)
        nav_series.append((d, day_pnl))
    res = pd.Series(dict(nav_series)).sort_index()
    return res, pd.DataFrame(pos_records, columns=["date", "sym", "units"]), cost_total


def main():
    data = load_continuous()
    print("加载连续复权品种 %d 个" % len(data))
    for pyr, ls, tag in [(False, False, "基础版（单单位·仅做多）"),
                         (False, True, "经典海龟·不加仓（多空双向）"),
                         (True, True, "完整海龟·4次金字塔加仓（多空双向）")]:
        r, pos, cost = run_turtle(data, pyramid=pyr, long_short=ls)
        print("\n== %s ==" % tag)
        for lbl, sub in [("2012-01~2026-11", r.loc["2012-01-01":]),
                         ("2016-01~2026-11", r.loc["2016-01-01":]),
                         ("2020-01~2026-11", r.loc["2020-01-01":])]:
            print("  %-16s %s" % (lbl, perf(sub)))
        if pyr:
            yr = ((1 + r).resample("YE").prod() - 1) * 100
            print("  分年度收益(%):", {k.year: round(float(v), 1) for k, v in yr.items()})
            long_ratio = (pos[pos.units > 0].groupby("date").size() /
                          (pos[pos.units != 0].groupby("date").size()).replace(0, np.nan)).mean()
            print("  多头持仓占比均值 %.0f%%，累计交易成本拖累约 %.1f%%" % (long_ratio * 100, cost))


if __name__ == "__main__":
    main()
