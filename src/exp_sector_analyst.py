# -*- coding: utf-8 -*-
"""板块轮动：分析师预期（report_rc）进攻信号测试。

信号（月频快照，按周五日期取 as-of）：
  rev = 一致预期 EPS(近 90 天研报均值) / 2 个月前的一致预期 − 1
  → 主题层面：中学（median）或均值
变体：
  R1 用 rev 单独选主线
  R2 sig_t + rev 各 50% 排位
  R3 rev>0 过滤后用 sig_t 选
  R4 用次年（FY+1）的一致预期
"""
import os
import sys
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import build_sector_strat as S  # noqa: E402
from theme_map import INDUSTRY_TO_THEME  # noqa: E402
from config import STOCK_BASIC_CSV  # noqa: E402

NF = "/Users/kunrongcai/Desktop/资产数据/A股数据/应用数据/cache/new_factors"
RC_FP = os.path.join(NF, "report_rc_all.parquet")


def load_rc():
    rc = pd.read_parquet(RC_FP)
    rc["date"] = pd.to_datetime(rc["report_date"], errors="coerce")
    rc["quarter"] = rc["quarter"].astype(str)
    rc = rc[rc["quarter"].str.match(r"^\d{4}Q4$")].copy()
    rc["fy"] = rc["quarter"].str[:4].astype(int)
    rc["eps"] = pd.to_numeric(rc["eps"], errors="coerce")
    rc = rc[rc["eps"].notna() & (rc["eps"] > 0)]
    return rc[["ts_code", "date", "fy", "eps"]]


def consensus_rev(rc):
    """月频一致预期快照 + 2 个月变化率。返回 (month, ts_code, fy, cons, rev)。"""
    months = pd.date_range("2017-01-01", rc["date"].max(), freq="M")
    snap = []
    for m in months:
        w = rc[(rc["date"] > m - pd.Timedelta(days=100)) & (rc["date"] <= m)]
        g = w.groupby(["ts_code", "fy"])["eps"].median()
        g = g.reset_index()
        g["month"] = m
        snap.append(g)
    cons = pd.concat(snap, ignore_index=True)
    # 2 个月前（按快照月份）
    prev = cons[["ts_code", "fy", "month", "eps"]].copy()
    prev["month"] = prev["month"] + pd.DateOffset(months=2)
    mm = cons.merge(prev, on=["ts_code", "fy", "month"], suffixes=("", "_prev"))
    mm["rev"] = mm["eps"] / mm["eps_prev"] - 1.0
    return mm


def theme_scores(rev):
    sb = pd.read_csv(STOCK_BASIC_CSV, usecols=["ts_code", "industry"])
    sb["theme"] = sb["industry"].map(INDUSTRY_TO_THEME)
    d = rev.merge(sb[["ts_code", "theme"]], on="ts_code", how="inner")
    d = d[d["theme"].notna()]
    d["rev"] = d["rev"].clip(-1, 3)
    t = d.groupby(["month", "fy", "theme"])["rev"].median()
    return t


def main():
    rc = load_rc()
    print("report_rc 年度预测行:", len(rc), rc["date"].min().date(), "~", rc["date"].max().date())
    cons = consensus_rev(rc)
    print("一致预期快照:", cons.shape)
    ts = theme_scores(cons).reset_index()
    print("主题月频 rev 面板:", ts.shape, ts["month"].min(), ts["month"].max())
    ts.to_parquet(os.path.join(NF, "sector_theme_eps_rev.parquet"), index=False)
    cov = ts.groupby("month")["theme"].nunique()
    print("每月有 rev 的主题数: 中位 %d, 最小 %d" % (cov.median(), cov.min()))


if __name__ == "__main__":
    main()


# ---------------------------------------------------------------- 回测
def asof_theme(ts, fri, offset=0):
    """把月频主题 rev 面板映射到每个周五（as-of，只用已发布的月份）。"""
    rows = {}
    for dt in fri:
        fy = dt.year + offset
        sub = ts[(ts["fy"] == fy) & (ts["month"] <= dt)]
        if len(sub) == 0:
            continue
        last = sub["month"].max()
        rows[dt] = sub[sub["month"] == last].set_index("theme")["rev"]
    return pd.DataFrame(rows).T.sort_index()


def backtest():
    import exp_sector_attack as X
    d = X.prep()
    fri = pd.DatetimeIndex(d["fri"])
    ts = pd.read_parquet(os.path.join(NF, "sector_theme_eps_rev.parquet"))
    ts["month"] = pd.to_datetime(ts["month"])
    rc_cur = asof_theme(ts, fri, 0).reindex(columns=d["sig_t"].columns)
    rc_nxt = asof_theme(ts, fri, 1).reindex(columns=d["sig_t"].columns)
    sig_t = d["sig_t"]
    srank = sig_t.rank(axis=1, pct=True)

    print("  rev_cur 覆盖: %.1f%% 天 , rev_nxt 覆盖 %.1f%% 天" % (rc_cur.notna().any(axis=1).mean() * 100, rc_nxt.notna().any(axis=1).mean() * 100))
    print("  rev_cur 与 sig_t 秩相关: %.2f" % rc_cur.stack().corr(sig_t.reindex(rc_cur.index).stack()))

    def comb(a, b):
        return a.rank(axis=1, pct=True).fillna(0.5) + b.rank(axis=1, pct=True).fillna(0.5)

    print("\n=== 分析师一致预期 EPS 上修 信号 ===")
    X.report(d, X.run(d)[0], "B0 基准")
    X.report(d, X.run(d, rc_cur)[0], "R1 FY当年 rev 单独选主线")
    X.report(d, X.run(d, comb(sig_t, rc_cur))[0], "R2 sig_t + rev 各 50%")
    X.report(d, X.run(d, sig_t.where(rc_cur > 0))[0], "R3 rev>0 过滤（当年）")
    X.report(d, X.run(d, rc_nxt)[0], "R4 次年 rev 单独选主线")
    X.report(d, X.run(d, comb(sig_t, rc_nxt))[0], "R5 sig_t + 次年 rev 50/50")
    X.report(d, X.run(d, sig_t.where(rc_nxt > 0))[0], "R6 次年 rev>0 过滤")
    X.report(d, X.run(d, sig_t.where((rc_cur > 0) & (rc_nxt > 0)))[0], "R7 当年&次年 rev 都>0 过滤")


if __name__ == "__main__" and False:
    pass
