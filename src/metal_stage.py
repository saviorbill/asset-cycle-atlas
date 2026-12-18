# -*- coding: utf-8 -*-
"""黄金 / 白银阶段划分（区别于 A 股牛熊相位，采用贵金属长期周期位置 + 当前驱动双层框架）

第一层 · 长期周期位置（main）：
  10 年（520 周）价格分位 + 40 周均线（≈200 日均线）+ 52 周收益 + 距 10 年高点回撤
  - 高位深调（白银）：分位 ≥60% 且距高点回撤 ≤−40%
  - 高位调整：分位 ≥70% 且距高点回撤 ≤−15%
  - 牛市上行：价格 > 40 周均线 且 52 周收益 > 0 且 分位 ≥50%
  - 底部修复：分位 ≤40% 且 价格 > 40 周均线 且 13 周收益 > 0
  - 长期熊市：分位 ≤35% 且 价格 < 40 周均线 且 52 周收益 < 0
  - 震荡整理：其余

第二层 · 当前驱动（sub，离散桶，直接用于同阶段历史 13 周统计）：
  黄金：货币信用（利率/信用/美元）、避险、价格趋势三者的强弱组合
  白银：金银比区间（≥80 深度低估 / 65–80 中性 / <65 趋于均衡）× 工业需求强弱
"""
import numpy as np
import pandas as pd

from build_phase import confirm_labels

GOLD_SUBS = {
    "easing_trend": "货币宽松 · 趋势共振",
    "haven_vs_rate": "避险信用托底 · 利率压制",
    "rate_hawk": "美国实际利率压制 · 避险退潮",
    "weak_trend": "趋势走弱 · 等待催化",
    "balanced": "多空均衡",
}


def metal_stage_series(s, dims, kind="gold", ratio=None):
    ma40 = s.rolling(40, min_periods=30).mean()
    r13 = s / s.shift(13) - 1
    r52 = s / s.shift(52) - 1
    dd520 = s / s.rolling(520, min_periods=156).max() - 1
    vp520 = s.rolling(520, min_periods=156).rank(pct=True)

    raw_main, raw_sub = [], []
    for i in range(len(s)):
        vp, ma, r5, r1, dd = vp520.iloc[i], ma40.iloc[i], r52.iloc[i], r13.iloc[i], dd520.iloc[i]
        if pd.isna(vp) or pd.isna(ma) or pd.isna(r5) or pd.isna(r1):
            raw_main.append(None)
            raw_sub.append(None)
            continue
        px = s.iloc[i]
        if kind == "silver" and vp >= 0.60 and pd.notna(dd) and dd <= -0.40:
            mn = "高位深调"
        elif vp >= 0.70 and pd.notna(dd) and dd <= -0.15:
            mn = "高位调整"
        elif px > ma and r5 > 0 and vp >= 0.50:
            mn = "牛市上行"
        elif vp <= 0.40 and px > ma and r1 > 0:
            mn = "底部修复"
        elif vp <= 0.35 and px < ma and r5 < 0:
            mn = "长期熊市"
        else:
            mn = "震荡整理"
        raw_main.append(mn)

        if kind == "gold":
            macro = float(dims[["RAT", "CRD", "FX"]].iloc[i].mean())
            risk = float(dims["RSK"].iloc[i])
            trend = float(dims["TEC"].iloc[i])
            if pd.isna(macro) or pd.isna(risk) or pd.isna(trend):
                raw_sub.append(None)
            elif macro > 0.15 and trend > 0:
                raw_sub.append(GOLD_SUBS["easing_trend"])
            elif risk > 0.15 and (macro < 0 or trend < 0):
                raw_sub.append(GOLD_SUBS["haven_vs_rate"])
            elif macro < -0.15 and risk < 0:
                raw_sub.append(GOLD_SUBS["rate_hawk"])
            elif trend < -0.15:
                raw_sub.append(GOLD_SUBS["weak_trend"])
            else:
                raw_sub.append(GOLD_SUBS["balanced"])
        else:
            gsr = float(ratio.iloc[i]) if ratio is not None else np.nan
            ind = float(dims["IND"].iloc[i])
            if pd.isna(gsr) or pd.isna(ind):
                raw_sub.append(None)
            elif gsr >= 80:
                raw_sub.append("金银比深度低估 · 工业需求改善" if ind > 0.15 else "金银比深度低估 · 工业需求偏弱")
            elif gsr >= 65:
                raw_sub.append("金银比中性 · 跟随贵金属周期")
            else:
                raw_sub.append("金银比趋于均衡 · 注意补涨兑现")

    lab_main = pd.Series(confirm_labels(raw_main, need=2), index=s.index)
    lab_sub = pd.Series(confirm_labels(raw_sub, need=2), index=s.index)
    combined = pd.Series(
        [(a + " · " + b) if (isinstance(a, str) and isinstance(b, str)) else None
         for a, b in zip(lab_main, lab_sub)],
        index=s.index,
    )
    return combined, lab_main, lab_sub
