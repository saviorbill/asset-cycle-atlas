# -*- coding: utf-8 -*-
"""板块轮动：业绩预告 / 业绩快报「超预期」信号测试。"""
import os
import sys
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from theme_map import INDUSTRY_TO_THEME  # noqa: E402
from config import STOCK_BASIC_CSV  # noqa: E402

NF = "/Users/kunrongcai/Desktop/资产数据/A股数据/应用数据/cache/new_factors"
TONE = {"预增": 2, "略增": 1, "续盈": 0.5, "扭亏": 1.5, "略减": -1, "预减": -2,
        "续亏": -2, "首亏": -2.5, "增亏": -2, "减亏": 0.5, "不确定": 0, "其他": 0}


def load():
    sb = pd.read_csv(STOCK_BASIC_CSV, usecols=["ts_code", "industry"])
    sb["theme"] = sb["industry"].map(INDUSTRY_TO_THEME)
    fc = pd.read_parquet(os.path.join(NF, "forecast_vip.parquet"))
    fc["ann_date"] = pd.to_datetime(fc["ann_date"], errors="coerce")
    fc["tone"] = fc["type"].map(TONE)
    fc["gmid"] = (pd.to_numeric(fc["p_change_min"], errors="coerce")
                  + pd.to_numeric(fc["p_change_max"], errors="coerce")) / 2
    fc = fc.merge(sb[["ts_code", "theme"]], on="ts_code", how="left")
    fc = fc[fc["theme"].notna() & fc["ann_date"].notna()]
    ex = pd.read_parquet(os.path.join(NF, "express_vip.parquet"))
    ex["ann_date"] = pd.to_datetime(ex["ann_date"], errors="coerce")
    ex["g"] = ex["n_income"] / ex["yoy_net_profit"].replace(0, np.nan) - 1
    ex = ex.merge(sb[["ts_code", "theme"]], on="ts_code", how="left")
    ex = ex[ex["theme"].notna() & ex["ann_date"].notna()]
    return fc, ex


def theme_window(df, dt, col, days=90, how="mean"):
    w = df[(df["ann_date"] <= dt) & (df["ann_date"] > dt - pd.Timedelta(days=days))]
    if not len(w):
        return pd.Series(dtype=float)
    return getattr(w.groupby("theme")[col], how)()


def main():
    import exp_sector_attack as X
    d = X.prep()
    fri = pd.DatetimeIndex(d["fri"])
    fc, ex = load()
    cols = d["sig_t"].columns
    sig = d["sig_t"]; srank = sig.rank(axis=1, pct=True)

    def build(fn):
        out = {}
        for dt in fri:
            s = fn(dt)
            if len(s):
                out[dt] = s
        return pd.DataFrame(out).T.reindex(columns=cols).reindex(d["sub_cal"])

    fc_tone = build(lambda dt: theme_window(fc, dt, "tone", 90))
    fc_g = build(lambda dt: theme_window(fc, dt, "gmid", 90, "median"))
    ex_g = build(lambda dt: theme_window(ex, dt, "g", 120, "median"))

    # 超预期：快报实际 n_income vs 之前预告中值
    fs = fc[fc["net_profit_min"].notna() & fc["net_profit_max"].notna()].copy()
    fs["mid"] = (fs["net_profit_min"] + fs["net_profit_max"]) / 2
    fs = fs.sort_values("ann_date").drop_duplicates(["ts_code", "end_date"], keep="last")
    m = ex.merge(fs[["ts_code", "end_date", "mid"]], on=["ts_code", "end_date"], how="inner")
    m["surp"] = (m["n_income"] - m["mid"]) / m["mid"].abs().replace(0, np.nan)
    m = m[np.isfinite(m["surp"])]
    surp = build(lambda dt: theme_window(m, dt, "surp", 120, "mean"))

    print("=== 业绩预告 / 快报 ===")
    X.report(d, X.run(d)[0], "B0 基准")
    for nm, s in [("Y1 预告 tone", fc_tone), ("Y2 预告净利增速(中值)", fc_g), ("Y3 快报净利同比", ex_g), ("Y4 快报vs预告 超预期", surp)]:
        X.report(d, X.run(d, s)[0], nm + " 单独")
        X.report(d, X.run(d, srank * 100 + s.rank(axis=1, pct=True).fillna(.5) * 10)[0], nm + " +0.1 rank")


if __name__ == "__main__":
    main()
