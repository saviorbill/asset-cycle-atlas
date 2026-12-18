# -*- coding: utf-8 -*-
"""黄金 / 白银简洁新规则 vs 原六维择时 vs 买入持有 回测对比

窗口：2009-01 ~ 2026-12（央行购金因子自 2009 年起可比）+ 近 10 年（2017–2026）
统一执行口径：周五收盘出信号、下周生效（pos = signal.shift(1)），单边万五成本，空仓按 0 收益（不加短融利息）。
新规则均先验设定，无 ML、无状态自适应样本内拟合：
  黄金 G1（趋势+实际利率）：价格 > 40 周均线 且 非(实际利率13周急升>0.5% 且 价格<40周线*1.02)
  黄金 G2（G1 + 央行购金）：中国央行近 26 周黄金储备净增 > 0 时，允许价格在 40 周线 ±5% 内持有（防牛市回调震下车）；
                           央行净减持或持平则退回 G1。
  白银 S1（趋势+工业）：价格 > 40 周均线 且 铜价 13 周变化 > 0
  白银 S2（趋势+金银比）：价格 > 40 周均线 且 金银比 ≥ 65（白银仍便宜）
  白银 S3（趋势+工业/金银比）：价格 > 40 周均线 且 (金银比 ≥ 70 或 铜价 13 周变化 > 0)
"""
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import APP_DATA  # noqa: E402
import fred  # noqa: E402

COST = 0.0005


def fred_w(sid, wd, shift_w=0):
    d = fred.series(sid)
    s = pd.Series({pd.Timestamp(k): float(v) for k, v in d.items() if v not in (".", "")}).sort_index()
    w = s.resample("W-FRI").last().reindex(wd).ffill()
    return w.shift(shift_w) if shift_w else w


def load_pboc_w(wd):
    """中国央行月度黄金储备（万盎司），缓存至应用数据；按公布滞后 2 周对齐周频，计算 26 周变化。"""
    fp = os.path.join(APP_DATA, "pboc_gold_reserves.csv")
    df = None
    if os.path.exists(fp):
        df = pd.read_csv(fp, parse_dates=["date"])
    if df is None:
        try:
            import akshare as ak
            raw = ak.macro_china_foreign_exchange_gold()
            dt = pd.to_datetime(raw["统计时间"].astype(str), format="%Y.%m") + pd.offsets.MonthEnd(0)
            df = pd.DataFrame({"date": dt, "gold_10koz": pd.to_numeric(raw["黄金储备"], errors="coerce")}).dropna()
            df.to_csv(fp, index=False)
        except Exception as e:  # noqa: BLE001
            print("[warn] 央行购金拉取失败：%s" % str(e)[:60])
            return pd.Series(np.nan, index=wd)
    s = df.set_index("date")["gold_10koz"].sort_index()
    # 月末数据次月 7 日左右公布 → 统一滞后 2 周使用
    w = s.resample("W-FRI").last().reindex(wd).ffill().shift(2)
    return w


def perf(nav, pos, bench_nav, start, end):
    sub = nav.loc[start:end]
    bs = bench_nav.loc[start:end]
    if len(sub) < 52:
        return None
    yrs = (sub.index[-1] - sub.index[0]).days / 365.25
    cagr = ((sub.iloc[-1] / sub.iloc[0]) ** (1 / yrs) - 1) * 100
    bcagr = ((bs.iloc[-1] / bs.iloc[0]) ** (1 / yrs) - 1) * 100
    mdd = (sub / sub.cummax() - 1).min() * 100
    bmdd = (bs / bs.cummax() - 1).min() * 100
    r = sub.pct_change(fill_method=None).dropna()
    rf = 0.015
    sh = (cagr / 100 - rf) / (r.std() * np.sqrt(52)) if r.std() > 0 else 0
    b_r = bs.pct_change(fill_method=None).dropna()
    bsh = (bcagr / 100 - rf) / (b_r.std() * np.sqrt(52)) if b_r.std() > 0 else 0
    switches = int(pos.loc[start:end].diff().abs().sum())
    hold_pct = float(pos.loc[start:end].mean() * 100)
    return dict(cagr=round(cagr, 1), mdd=round(mdd, 1), sharpe=round(sh, 2),
                hold=round(hold_pct), sw=switches, bcagr=round(bcagr, 1), bmdd=round(bmdd, 1), bsharpe=round(bsh, 2))


def run_metal(kind):
    if kind == "gold":
        g = pd.read_csv(os.path.join(APP_DATA, "gold_brent.csv"), parse_dates=["date"]).set_index("date")["gold"]
        s_d = pd.to_numeric(g, errors="coerce").dropna().sort_index()
        old_js = json.loads(open(os.path.join(ROOT, "web", "gold.js"), encoding="utf-8").read().split("window.WAW.gold=", 1)[1].rstrip(";\n"))
    else:
        sv = pd.read_csv(os.path.join(APP_DATA, "silver_daily.csv"), parse_dates=["date"]).set_index("date")["close"]
        sv = pd.to_numeric(sv, errors="coerce").dropna()
        wb = pd.read_csv(os.path.join(APP_DATA, "wb_metals_monthly.csv"), parse_dates=["date"]).set_index("date")["silver_wb"].dropna()
        fm = sv.index[0].replace(day=1)
        pre = wb[wb.index < fm] * float(sv.iloc[0]) / float(wb.asof(fm))
        s_d = pd.concat([pre, sv]).sort_index()
        old_js = json.loads(open(os.path.join(ROOT, "web", "silver.js"), encoding="utf-8").read().split("window.WAW.silver=", 1)[1].rstrip(";\n"))

    wd = pd.Series(1, index=s_d.index).resample("W-FRI").last().index
    wd = wd[(wd >= "2007-06-01") & (wd <= s_d.index.max() + pd.Timedelta(days=6))]
    if wd[-1] > s_d.index.max():
        wd = wd[:-1].append(pd.DatetimeIndex([s_d.index.max()]))
    px = s_d.reindex(wd).ffill()
    ma40 = px.rolling(40).mean()
    ret = px.pct_change(fill_method=None).fillna(0)

    rules = {}
    rules["买入持有"] = pd.Series(1.0, index=wd)
    rules["40周均线趋势"] = (px > ma40).astype(float)
    # 2 周确认趋势（减少均线附近反复打脸）
    above2 = ((px > ma40) & (px.shift(1) > ma40.shift(1))).astype(float)
    rules["40周线(2周确认)"] = above2

    if kind == "gold":
        dfii = fred_w("DFII10", wd)
        rr_rise = dfii.diff(13) > 0.50   # 实际利率 13 周急升 >50bp
        g1 = ((px > ma40) & (~(rr_rise & (px < ma40 * 1.02)))).astype(float)
        rules["G1 趋势+实际利率"] = g1
        pboc = load_pboc_w(wd)
        cb_buy = pboc.diff(26) > 0       # 央行近 26 周净增持
        g2 = ((px > ma40 * 0.95) & (cb_buy | (px > ma40))).astype(float)
        g2 = g2.where(pboc.notna(), g1)
        rules["G2 趋势+利率+央行购金"] = g2
        ma20 = px.rolling(20).mean()
        cb_buy26 = pboc.diff(26) > 0
        rules["G3 20周线+央行购金"] = ((px > ma20 * 0.97) & (cb_buy26 | (px > ma20))).where(pboc.notna(), px > ma20).astype(float)
    else:
        gold = pd.read_csv(os.path.join(APP_DATA, "gold_brent.csv"), parse_dates=["date"]).set_index("date")["gold"]
        gw = gold.resample("W-FRI").last().reindex(wd).ffill()
        gsr = gw / px
        cu = fred_w("PCOPPUSDM", wd, shift_w=4)   # 月度铜价滞后 4 周
        cu_up = cu.pct_change(13) > 0
        rules["S1 趋势+铜价工业"] = ((px > ma40) & cu_up).astype(float)
        rules["S2 趋势+金银比≥65"] = ((px > ma40) & (gsr >= 65)).astype(float)
        rules["S3 趋势+(金银比≥70或铜涨)"] = ((px > ma40) & ((gsr >= 70) | cu_up)).astype(float)
        ma20 = px.rolling(20).mean()
        r26 = px / px.shift(26) - 1
        rules["S4 20周线+金银比≥60"] = ((px > ma20) & (gsr >= 60)).astype(float)
        rules["S5 20周线+铜价"] = ((px > ma20) & cu_up).astype(float)
        rules["S6 26周动量+(金银比≥60且铜涨)"] = ((r26 > 0) & (gsr >= 60) & cu_up).astype(float)

    navs, poss = {}, {}
    for nm, sig in rules.items():
        pos = sig.shift(1).fillna(0.0)
        r = pos * ret - pos.diff().abs().fillna(0) * COST
        navs[nm] = (1 + r).cumprod()
        poss[nm] = pos

    # 原六维择时（直接读线上净值，并按周度收益比还原真实仓位）
    och = old_js["chart"]
    odt = pd.to_datetime(och["dates"])
    onav = pd.Series(och["nav_s"], index=odt).reindex(wd).ffill()
    onav = onav / onav.iloc[0]
    oret = onav.pct_change(fill_method=None)
    opos = (oret / ret.replace(0, np.nan)).round().clip(0, 1).ffill().fillna(1.0)
    navs["原六维择时"] = onav
    poss["原六维择时"] = opos

    print("\n================ %s 回测对比（单边万五，空仓 0 收益）================" % ("黄金" if kind == "gold" else "白银"))
    for wlabel, a, b in [("2009~2026（约18年）", "2009-01-01", str(wd[-1].date())),
                         ("近10年 2017~2026", "2017-01-01", str(wd[-1].date()))]:
        print("\n【%s】" % wlabel)
        print("  %-22s | 年化收益 | 最大回撤 | 夏普  | 持仓占比 | 调仓次数 || 同期买入持有年化/回撤" % "策略")
        for nm in navs:
            p = perf(navs[nm], poss.get(nm, pd.Series(1.0, index=wd)), navs["买入持有"], a, b)
            if p:
                print("  %-22s | %+6.1f%% | %6.1f%% | %5.2f | %6d%% | %6d || %+.1f%% / %.1f%%" % (
                    nm, p["cagr"], p["mdd"], p["sharpe"], p["hold"], p["sw"], p["bcagr"], p["bmdd"]))


def main():
    run_metal("gold")
    run_metal("silver")


if __name__ == "__main__":
    main()
