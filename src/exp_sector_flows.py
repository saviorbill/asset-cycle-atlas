# -*- coding: utf-8 -*-
"""板块轮动：北向持股 / ETF 份额 / 行业资金流（个股 moneyflow 聚合）信号测试。"""
import os
import sys
import glob
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import build_sector_strat as S  # noqa: E402
from theme_map import INDUSTRY_TO_THEME  # noqa: E402
from config import STOCK_BASIC_CSV, ETF_BASIC_CSV  # noqa: E402

DATA = "/Users/kunrongcai/Desktop/资产数据/A股数据"
CACHE = "/Users/kunrongcai/Desktop/资产数据/A股数据/应用数据/cache"
NF = os.path.join(CACHE, "new_factors")

sb = pd.read_csv(STOCK_BASIC_CSV, usecols=["ts_code", "industry"])
sb["theme"] = sb["industry"].map(INDUSTRY_TO_THEME)


def _theme_map_codes(df, code_col="ts_code"):
    m = df.merge(sb[["ts_code", "theme"]], left_on=code_col, right_on="ts_code", how="left")
    return m[m["theme"].notna()]


# ---------- 北向 ----------
def northbound():
    hk = pd.read_csv(os.path.join(DATA, "alt_hk_hold_tushare.csv"),
                     usecols=["ts_code", "trade_date", "vol", "ratio"],
                     dtype={"trade_date": str})
    hk["date"] = pd.to_datetime(hk["trade_date"], format="%Y%m%d")
    hk = _theme_map_codes(hk)
    g = hk.groupby(["date", "theme"]).agg(vol=("vol", "sum"), ratio=("ratio", "mean"),
                                          n=("ts_code", "nunique")).reset_index()
    vol = g.pivot(index="date", columns="theme", values="vol").sort_index()
    rat = g.pivot(index="date", columns="theme", values="ratio").sort_index()
    return vol, rat


# ---------- ETF 份额 ----------
def etf_share():
    eb = pd.read_csv(ETF_BASIC_CSV)
    code2grp = {}
    for _, r in eb.iterrows():
        nm = str(r["name"])
        if "ETF" not in nm or "联接" in nm or r.get("fund_type") != "股票型":
            continue
        if any(x in nm for x in ["港股", "香港", "中韩", "QDII", "恒生", "H股", "中概", "纳斯达克", "标普", "日经", "债", "黄金", "白银", "原油", "期货", "REIT"]):
            continue
        for grp, pat in S.SECTOR_GROUPS:
            if grp in S.GROUP_TO_IND and pd.Series([nm]).str.contains(pat, regex=True).iloc[0]:
                code2grp[r["ts_code"]] = grp
                break
    parts = []
    for fp in sorted(glob.glob(os.path.join(DATA, "ml_data/fund_share/*.parquet"))):
        d = pd.read_parquet(fp)
        d = d[d["ts_code"].isin(code2grp)]
        if len(d):
            parts.append(d[["ts_code", "trade_date", "fd_share"]])
    fs = pd.concat(parts, ignore_index=True)
    fs["date"] = pd.to_datetime(fs["trade_date"], format="%Y%m%d", errors="coerce")
    fs["grp"] = fs["ts_code"].map(code2grp)
    g = fs.groupby(["date", "grp"])["fd_share"].sum().reset_index()
    g["theme"] = g["grp"].map(S.SUB_TO_THEME)
    t = g.groupby(["date", "theme"])["fd_share"].sum().unstack().sort_index()
    return t


# ---------- 个股资金流 ----------
def moneyflow():
    d = pd.read_csv(os.path.join(DATA, "alt_moneyflow_tushare.csv"),
                    usecols=["ts_code", "trade_date", "net_mf_amount",
                             "buy_sm_amount", "buy_md_amount", "buy_lg_amount", "buy_elg_amount"],
                    dtype={"trade_date": str})
    d["date"] = pd.to_datetime(d["trade_date"], format="%Y%m%d")
    d["amt"] = d[["buy_sm_amount", "buy_md_amount", "buy_lg_amount", "buy_elg_amount"]].sum(axis=1)
    d = d.merge(sb[["ts_code", "theme"]], on="ts_code", how="left")
    d = d[d["theme"].notna()]
    g = d.groupby(["date", "theme"]).agg(net=("net_mf_amount", "sum"), amt=("amt", "sum")).reset_index()
    g["ratio"] = g["net"] / g["amt"].replace(0, np.nan)
    return g.pivot(index="date", columns="theme", values="net").sort_index(), \
           g.pivot(index="date", columns="theme", values="ratio").sort_index()


if __name__ == "__main__":
    import exp_sector_attack as X
    d = X.prep()
    sub = d["sub_cal"]
    sig = d["sig_t"]
    srank = sig.rank(axis=1, pct=True)

    print("loading northbound ...", flush=True)
    vol, rat = northbound()
    print(vol.shape, vol.index.min(), vol.index.max())
    vol = vol.reindex(columns=sig.columns)
    rat = rat.reindex(columns=sig.columns)
    v20 = vol / vol.shift(20) - 1
    r20 = rat - rat.shift(20)

    print("loading etf share ...", flush=True)
    es = etf_share()
    print(es.shape, es.index.min(), es.index.max())
    es = es.reindex(columns=sig.columns)
    e20 = es / es.shift(20) - 1

    print("loading moneyflow ...", flush=True)
    mnet, mrat = moneyflow()
    print(mnet.shape, mnet.index.min(), mnet.index.max())
    mrat = mrat.reindex(columns=sig.columns)
    mrat20 = mrat.rolling(20).mean()

    def af(s):
        return s.reindex(sub).ffill()

    print("\n=== 北向 / ETF / 资金流 ===")
    X.report(d, X.run(d)[0], "B0 基准")
    for nm, s in [("N1 北向持股量20日变化", af(v20)), ("N2 北向持股占比20日变化", af(r20)),
                  ("E1 ETF份额20日变化", af(e20)),
                  ("M1 资金流净流入占比(20日均)", af(mrat20))]:
        X.report(d, X.run(d, s)[0], nm + " 单独")
        X.report(d, X.run(d, srank * 100 + s.rank(axis=1, pct=True).fillna(.5) * 10)[0], nm + " +0.1 rank")
