# -*- coding: utf-8 -*-
"""CTA 品种池筛选器 → 应用数据/cta_universe.csv

规则（最近 3 年滚动窗口，每半年重筛一次）：
  - ER120 >= 0.09   （120 日趋势效率比中位数，|净涨跌|/路径总长，剔除原地震荡）
  - 假突破率 <= 0.50 （55 日突破后 10 日即反向亏损的比例）
  - ATR% >= 1.0%    （排除波动过低、滑点手续费吃利润的品种）
  - 样本 >= 244 交易日（上市满 1 年）；244–488 天标记为「观察」，满 488 天为「核心」
输出：品种、板块、样本起始、样本天数、ATR%、ER120、假突破率、单品种夏普、是否入池、分层。
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import APP_DATA  # noqa: E402
from exp_turtle_cta import load_continuous, SECTOR  # noqa: E402

OUT = os.path.join(APP_DATA, "cta_universe.csv")
MIN_ER = 0.09
MAX_FAKE = 0.50
MIN_ATR = 1.0


def screen_symbol(sym, df):
    df = df.dropna(subset=["atr_pct", "hh55", "ll55"])
    if df.empty:
        return None
    sub = df.loc[df.index.max() - pd.DateOffset(years=3):]
    er120 = (df.a_close.diff(120).abs() / df.a_close.diff().abs().rolling(120).sum()).loc[sub.index].median()
    c = sub[["a_close", "hh55", "ll55", "ll20", "hh20"]]
    pos, rets, fakes = 0, [], []
    for i in range(1, len(c)):
        p, cur = c.iloc[i - 1], c.iloc[i]
        rets.append(pos * (cur.a_close / p.a_close - 1))
        if pos == 0:
            if p.a_close > p.hh55:
                pos = 1
            elif p.a_close < p.ll55:
                pos = -1
            if pos != 0 and i + 10 < len(c):
                fakes.append(1 if (c.a_close.iloc[i + 10] / cur.a_close - 1) * pos < 0 else 0)
        elif (pos == 1 and p.a_close < p.ll20) or (pos == -1 and p.a_close > p.hh20):
            pos = 0
    s = pd.Series(rets)
    sharpe = s.mean() * 244 / (s.std() * np.sqrt(244)) if s.std() > 0 else 0.0
    fake_rate = float(np.mean(fakes)) if fakes else np.nan
    atr = float(sub.atr_pct.median() * 100)
    n = len(df)
    in_pool = (n >= 244) and (er120 >= MIN_ER) and (fake_rate <= MAX_FAKE) and (atr >= MIN_ATR)
    tier = "核心" if (in_pool and n >= 488) else ("观察" if in_pool else "剔除")
    return dict(sym=sym, sector=SECTOR.get(sym.split(".")[0], "?"),
                start=df.index.min().strftime("%Y-%m-%d"), n_days=n,
                atr_pct=round(atr, 2), er120=round(er120, 3),
                fake_rate=None if np.isnan(fake_rate) else round(fake_rate, 3),
                sharpe=round(sharpe, 2), in_pool=in_pool, tier=tier)


def main():
    data = load_continuous()
    rows = []
    for k, df in data.items():
        sym = k.split("_", 1)[1]
        r = screen_symbol(sym, df)
        if r:
            rows.append(r)
    res = pd.DataFrame(rows).sort_values(["in_pool", "er120"], ascending=[False, False])
    res.to_csv(OUT, index=False)
    print("CTA 品种池筛选（近 3 年窗口：ER≥%.2f，假突破率≤%.0f%%，ATR≥%.1f%%）→ %s"
          % (MIN_ER, MAX_FAKE * 100, MIN_ATR, OUT))
    print(res.to_string(index=False))
    core = res[res.tier == "核心"].sym.tolist()
    watch = res[res.tier == "观察"].sym.tolist()
    print("\n核心池（%d）：%s" % (len(core), "、".join(core)))
    print("观察池（%d）：%s" % (len(watch), "、".join(watch)))


if __name__ == "__main__":
    main()
