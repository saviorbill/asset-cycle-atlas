# -*- coding: utf-8 -*-
"""诊断：白银六维策略历史最大回撤区间的归因（只读分析）"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import APP_DATA  # noqa: E402
from build_silver_six import to_weekly, zp, fred_weekly, state_weights, DIM_LABEL  # noqa: E402


def main():
    sv = pd.read_csv(os.path.join(APP_DATA, "silver_daily.csv"), parse_dates=["date"]).set_index("date")["close"]
    sv = pd.to_numeric(sv, errors="coerce").dropna()
    wd = pd.Series(1, index=sv.index).resample("W-FRI").last().index
    wd = wd[wd >= "2007-01-01"]
    sw = to_weekly(sv, wd)
    ret = sw.pct_change()
    fwd13 = sw.shift(-13) / sw - 1

    gold = pd.read_csv(os.path.join(APP_DATA, "gold_brent.csv"), parse_dates=["date"]).set_index("date")["gold"]
    ratio = to_weekly(pd.to_numeric(gold, errors="coerce").dropna(), wd) / sw

    deficit = fred_weekly("MTSDS133FMS", wd, shift_w=4)
    int_exp = fred_weekly("A091RC1Q027SBEA", wd, shift_w=13)
    revenue = fred_weekly("FGRECPT", wd, shift_w=13)
    dfii = fred_weekly("DFII10", wd)
    dgs2 = fred_weekly("DGS2", wd)
    ff = fred_weekly("FEDFUNDS", wd)
    t10yie = fred_weekly("T10YIE", wd)
    usd = fred_weekly("DTWEXBGS", wd)
    jpy = fred_weekly("DEXJPUS", wd)
    chf = fred_weekly("DEXSZUS", wd)
    stl = fred_weekly("STLFSI4", wd)
    vix = fred_weekly("VIXCLS", wd)
    copper = fred_weekly("PCOPPUSDM", wd)

    feats = [
        ("deficit_yoy", "CRD", +1, deficit.rolling(52, min_periods=40).mean().pct_change(52)),
        ("int_exp_yoy", "CRD", +1, (int_exp / revenue).pct_change(52)),
        ("real_rate", "RAT", -1, dfii.diff(13)),
        ("ff_gap", "RAT", +1, -(dgs2 - ff)),
        ("be_infl", "RAT", +1, t10yie.diff(13)),
        ("usd_yoy", "FX", -1, usd.pct_change(52)),
        ("haven_fx", "FX", +1, -((jpy.pct_change(52) + chf.pct_change(52)) / 2)),
        ("copper_mom", "IND", +1, copper.pct_change(13)),
        ("fin_stress", "IND", +1, stl),
        ("vix_lvl", "IND", +1, vix),
        ("gs_ratio", "REL", +1, ratio),
        ("gs_ratio_chg", "REL", -1, ratio.diff(13)),
        ("mom13", "TEC", +1, sw / sw.shift(13) - 1),
        ("ma52", "TEC", +1, sw / sw.rolling(52).mean() - 1),
        ("dd156", "TEC", +1, sw / sw.rolling(156, min_periods=52).max() - 1),
        ("vol13", "TEC", -1, -(ret.rolling(13).std() * np.sqrt(52))),
    ]
    dim_of = {f[0]: f[1] for f in feats}
    zdf = pd.DataFrame({f[0]: zp(f[3]) * f[2] for f in feats})
    r13 = sw / sw.shift(13) - 1
    vol13 = ret.rolling(13).std() * np.sqrt(52)
    volp = vol13.rolling(156, min_periods=52).rank(pct=True)
    state = pd.Series("震荡", index=wd)
    state[volp > 0.8] = "高波动"
    state[(volp <= 0.8) & (r13 > 0.03)] = "上涨"
    state[(volp <= 0.8) & (r13 < -0.03)] = "下跌"
    W = state_weights(zdf, fwd13, state)
    dims = {}
    for dm in DIM_LABEL:
        cols = [c for c in zdf.columns if dim_of[c] == dm]
        wsum = W[cols].sum(axis=1)
        dims[dm] = ((zdf[cols] * W[cols]).sum(axis=1) / wsum.replace(0, np.nan)).fillna(zdf[cols].mean(axis=1))
    dims = pd.DataFrame(dims)
    score = dims.mean(axis=1)
    pos = (score >= 0).astype(float).shift(1)
    strat = (pos * ret).dropna()

    nav = (1 + strat).cumprod()
    dd = nav / nav.cummax() - 1
    trough = dd.idxmin()
    peak = nav[:trough].idxmax()
    rec = nav[trough:][nav[trough:] >= nav[:trough].max()]
    print("最大回撤区间：%s → %s（谷底 %s），策略回撤 %.1f%%" %
          (peak.date(), (rec.index[0].date() if len(rec) else "未修复"), trough.date(), dd.min() * 100))
    nb = (1 + ret.fillna(0)).cumprod()
    print("同期白银现货：%.1f%%（%s 顶 %.1f → 谷底 %.1f 美元）" %
          ((sw[trough] / sw[peak] - 1) * 100, peak.date(), sw[peak], sw[trough]))
    seg = slice(peak, trough)
    print("\n回撤段内策略持仓时间占比：%.0f%%（若=100%% 说明全程满仓硬扛）" % (pos[seg].mean() * 100))
    print("\n回撤段内各维度平均得分（−1~+1，正=看多）与平均权重覆盖率：")
    for dm in DIM_LABEL:
        d = dims[dm][seg]
        w = W[[c for c in zdf.columns if dim_of[c] == dm]].mean(axis=1)[seg]
        print("  %s %-14s 均分 %+.2f ｜ 平均权重 %.2f" % (dm, DIM_LABEL[dm].split(' · ')[0], d.mean(), w.mean()))
    print("\n综合分均值 %+.2f ｜ >0 的周占比 %.0f%%" % (score[seg].mean(), (score[seg] > 0).mean() * 100))
    # 分年度看策略 vs 现货
    print("\n分年度（策略 / 现货）：")
    for y in range(2011, 2017):
        s_y = strat[strat.index.year == y]
        b_y = ret[ret.index.year == y]
        if len(s_y) > 10:
            print("  %d：%+.1f%% / %+.1f%%（持仓 %.0f%%）" %
                  (y, ((1 + s_y).prod() - 1) * 100, ((1 + b_y.fillna(0)).prod() - 1) * 100, pos[pos.index.year == y].mean() * 100))


if __name__ == "__main__":
    main()
