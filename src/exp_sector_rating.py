# -*- coding: utf-8 -*-
"""板块轮动：评级 / 研报覆盖度 / 分析师预期之外的 report_rc 信号测试。"""
import os
import sys
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from theme_map import INDUSTRY_TO_THEME  # noqa: E402
from config import STOCK_BASIC_CSV  # noqa: E402

NF = "/Users/kunrongcai/Desktop/资产数据/A股数据/应用数据/cache/new_factors"
RC_FP = os.path.join(NF, "report_rc_all.parquet")


def rating_score(s):
    s = str(s).strip()
    if not s or s in ("无", "未评级"):
        return np.nan
    t = s.lower()
    if "卖出" in s or "sell" in t or "回避" in s or "沽出" in s:
        return 1.0
    if "减持" in s or "reduce" in t or "underweight" in t or "underperform" in t or "弱于" in s or "跑输" in s:
        return 2.0
    if any(k in s for k in ["中性", "持有", "区间", "观望", "中立"]) or any(k in t for k in ["hold", "neutral", "market-perform"]):
        return 3.0
    if any(k in s for k in ["增持", "推荐", "优于", "跑赢", "强于", "审慎"]) or any(k in t for k in ["overweight", "outperform", "accumulate", "add", "increase"]):
        return 4.0
    if "买入" in s or "强烈" in s or "强推" in s or "确信" in s or "强力" in s or "长线" in s or "买进" in s or "buy" in t:
        return 5.0
    return np.nan


def build_monthly():
    rc = pd.read_parquet(RC_FP, columns=["ts_code", "report_date", "rating"])
    rc["date"] = pd.to_datetime(rc["report_date"])
    rc["rscore"] = rc["rating"].map(rating_score)
    sb = pd.read_csv(STOCK_BASIC_CSV, usecols=["ts_code", "industry"])
    sb["theme"] = sb["industry"].map(INDUSTRY_TO_THEME)
    rc = rc.merge(sb[["ts_code", "theme"]], on="ts_code", how="left")
    rc = rc[rc["theme"].notna()].copy()
    months = pd.date_range("2017-01-01", rc["date"].max(), freq="ME")
    out = []
    for m in months:
        w = rc[(rc["date"] > m - pd.Timedelta(days=60)) & (rc["date"] <= m)]
        g = w.groupby(["theme"])
        row = g.agg(score=("rscore", "mean"), n=("rscore", "size"), nrated=("rscore", "count"),
                    nstock=("ts_code", "nunique")).reset_index()
        row["month"] = m
        out.append(row)
    return pd.concat(out, ignore_index=True)


def main():
    mm = build_monthly()
    mm.to_parquet(os.path.join(NF, "sector_theme_rating.parquet"), index=False)
    print(mm.shape, mm["month"].min(), mm["month"].max())
    print(mm.head())


if __name__ == "__main__":
    main()
