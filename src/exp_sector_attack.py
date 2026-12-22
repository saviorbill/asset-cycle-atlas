# -*- coding: utf-8 -*-
"""板块轮动：进攻型改进测试（量能确认 / 52周新高 / 加速度 / 龙头股动量）。
离线、只读，不改 web/。基准 = 现状（Top1 主线 + 细分 Top2 60/40，周五收盘换仓，单边万五）。
"""
import os
import sys
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import build_sector_strat as S  # noqa: E402
from theme_map import INDUSTRY_TO_THEME  # noqa: E402
from config import PANEL_PARQUET, STOCK_BASIC_CSV  # noqa: E402

COST = S.COST
LEADER_FP = os.path.join(ROOT, "src", "_cache_sector_leader.parquet")


def prep():
    cal, ret_t, amt_t, hyb_ret, is_etf, etf_c, sig_t, sig_g, rel_t, rel_g, b_nav = S.load_inputs()
    sub_cal = cal[cal >= "2017-01-06"]
    fri = [d for d in pd.Series(sub_cal, index=sub_cal).resample("W-FRI").last().dropna()]
    return dict(cal=cal, sub_cal=sub_cal, fri=fri, fri_set=set(fri), ret_t=ret_t, amt_t=amt_t,
                hyb_ret=hyb_ret, sig_t=sig_t, sig_g=sig_g, rel_t=rel_t, rel_g=rel_g, b_nav=b_nav)


def run(d, score_t=None, score_g=None, tag=None):
    """按给定 theme 分数矩阵选主线；细分仍用 sig_g 选 Top2 60/40。"""
    sub_cal, fri_set, hyb = d["sub_cal"], d["fri_set"], d["hyb_ret"]
    st = score_t if score_t is not None else d["sig_t"]
    sg = score_g if score_g is not None else d["sig_g"]
    w_cur, r_l, turns = {}, [], []
    for dt in sub_cal:
        rp = sum(wt * float(hyb.loc[dt, g]) for g, wt in w_cur.items()) if w_cur else 0.0
        if dt in fri_set:
            row = st.loc[dt].dropna() if dt in st.index else pd.Series(dtype=float)
            if len(row) == 0:
                w_new = {}
            else:
                mt = row.idxmax()
                cand = [g for g, th in S.SUB_TO_THEME.items() if th == mt]
                s = sg.loc[dt, cand].dropna().nlargest(2)
                w_new = {g: float(w) for g, w in zip(s.index, S.SUB_WEIGHTS)}
            turn = sum(abs(w_new.get(g, 0) - w_cur.get(g, 0)) for g in set(w_new) | set(w_cur)) / 2.0
            if turn > 0.005:
                rp -= turn * COST * 2
            turns.append(turn)
            w_cur = w_new
        r_l.append(rp)
    return pd.Series(r_l, index=sub_cal), float(np.sum(turns))


def report(d, r, label, store=None):
    nav = (1 + r).cumprod()
    st = S.perf_detail(nav, r, d["sub_cal"])
    yrs = (d["sub_cal"][-1] - d["sub_cal"][0]).days / 365.25
    print("  %-30s 年化 %+6.2f%% vol %5.2f%% 夏普 %5.2f 回撤 %6.2f%% 卡玛 %5.2f 最长水下 %3d 天" %
          (label, st["cagr"], st["vol"], st["sharpe"], st["mdd"], st["calmar"], st["max_uw"]))
    if store is not None:
        store.append(dict(label=label, **st))
    return st


def build_leader() -> pd.DataFrame:
    """各主题「龙头股」日收益：每日按成交额排序，累计成交额前 60% 为龙头（开源证券口径）。"""
    if os.path.exists(LEADER_FP):
        return pd.read_parquet(LEADER_FP)
    sb = pd.read_csv(STOCK_BASIC_CSV, usecols=["ts_code", "industry"])
    sb["theme"] = sb["industry"].map(INDUSTRY_TO_THEME)
    sb = sb.dropna(subset=["theme"])
    tbl = pd.read_parquet(PANEL_PARQUET, columns=["date", "ticker", "close", "amount"],
                          filters=[("date", ">=", pd.Timestamp("2016-06-01").to_pydatetime())])
    df = tbl.merge(sb[["ts_code", "theme"]], left_on="ticker", right_on="ts_code", how="inner")
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values(["ticker", "date"])
    df["ret"] = df.groupby("ticker")["close"].pct_change(fill_method=None)
    # 用「昨日为止的 20 日均成交额」选龙头，避免用当日成交额挑当日强势股（前视）
    df["amt20"] = df.groupby("ticker")["amount"].transform(lambda s: s.rolling(20, min_periods=10).mean())
    df["amt20"] = df.groupby("ticker")["amt20"].shift(1)
    df = df.sort_values(["date", "theme", "amt20"], ascending=[True, True, False])
    g = df.groupby(["date", "theme"])
    df["cum"] = g["amt20"].cumsum() / g["amt20"].transform("sum")
    df["lead"] = df.groupby(["date", "theme"])["cum"].shift(1).fillna(0) < 0.6
    ld = df[df["lead"] & df["ret"].notna()].copy()
    ld["wr"] = ld["ret"] * ld["amt20"]
    out = ld.groupby(["date", "theme"]).agg(wr=("wr", "sum"), amt=("amt20", "sum")).reset_index()
    out["lret"] = out["wr"] / out["amt"]
    out = out.pivot(index="date", columns="theme", values="lret").sort_index()
    out.to_parquet(LEADER_FP)
    return out


def main():
    d = prep()
    sub_cal = d["sub_cal"]; ret_t = d["ret_t"]; amt_t = d["amt_t"]
    store = []
    print("  区间: %s ~ %s" % (sub_cal[0].date(), sub_cal[-1].date()))
    print("\n=== 基准 ===")
    r0, _ = run(d)
    report(d, r0, "B0 基准", store)

    # ---------- 1) 量能确认 ----------
    print("\n=== 1 量能确认 ===")
    share = amt_t.div(amt_t.sum(axis=1), axis=0)
    vr = share.rolling(5).mean() / share.rolling(20).mean()          # 5日均占比 / 20日均占比（量能放大）
    vr2 = amt_t.rolling(5).mean() / amt_t.rolling(20).mean()        # 绝对值口径
    rv_rank = vr.rank(axis=1, pct=True)
    st_rank = d["sig_t"].rank(axis=1, pct=True)

    # M1: 只在量能放大(>1)的主题里选 sig_t 第 1
    s_m1 = d["sig_t"].where(vr > 1.0)
    r_m1, _ = run(d, s_m1); report(d, r_m1, "M1 量能过滤(vr>1)", store)
    # M2: 打分叠加（rank 50/50）
    s_m2 = st_rank * 0.5 + rv_rank * 0.5
    r_m2, _ = run(d, s_m2); report(d, r_m2, "M2 sig_t + 量能 rank 50/50", store)
    # M3: 量能单独做主线
    r_m3, _ = run(d, vr)
    report(d, r_m3, "M3 量能单独选主线", store)
    # M4: 绝对成交额放大口径过滤
    s_m4 = d["sig_t"].where(vr2 > 1.0)
    r_m4, _ = run(d, s_m4); report(d, r_m4, "M4 额放大(5/20>1)过滤", store)

    # ---------- 2) 52 周新高 ----------
    print("\n=== 2 52 周新高接近度 ===")
    nav_t = (1 + ret_t).cumprod()
    hi = nav_t.rolling(252, min_periods=120).max()
    prox = nav_t / hi
    prox_rank = prox.rank(axis=1, pct=True)
    r_p1, _ = run(d, prox); report(d, r_p1, "P1 52周新高接近度单独", store)
    r_p2, _ = run(d, st_rank * 0.5 + prox_rank * 0.5); report(d, r_p2, "P2 sig_t + 新高接近度 50/50", store)
    r_p3, _ = run(d, d["sig_t"].where(prox > 0.9)); report(d, r_p3, "P3 新高附近(>0.9)过滤", store)
    print("      prox 分布: %.2f ~ %.2f" % (prox.stack().min(), prox.stack().max()))

    # ---------- 3) 加速度 / 短周期 ----------
    print("\n=== 3 加速度 / 短周期 ===")
    ex20 = d["rel_t"] / d["rel_t"].shift(20) - 1
    ex120 = d["rel_t"] / d["rel_t"].shift(120) - 1
    pma20 = nav_t / nav_t.rolling(20).mean() - 1
    r_a1, _ = run(d, d["sig_t"] * 0 + ex120.rank(axis=1, pct=True)); report(d, r_a1, "A1 只按 120 日超额", store)
    r_a2, _ = run(d, ex20.rank(axis=1, pct=True)); report(d, r_a2, "A2 只按 20 日超额", store)
    r_a3, _ = run(d, ex20.rank(axis=1, pct=True) * 0.4 + ex120.rank(axis=1, pct=True) * 0.6)
    report(d, r_a3, "A3 权重改 60/40 (120/20)", store)
    r_a4, _ = run(d, st_rank * 0.6 + pma20.rank(axis=1, pct=True) * 0.4)
    report(d, r_a4, "A4 sig_t + 相对MA20 60/40", store)
    acc = ex20.rank(axis=1, pct=True) - ex120.rank(axis=1, pct=True)
    r_a5, _ = run(d, acc); report(d, r_a5, "A5 加速度(20d − 120d rank)", store)

    # ---------- 4) 龙头股动量 ----------
    print("\n=== 4 龙头股动量（成交额前 60% 龙头）===")
    lret = build_leader()
    print("     leader 面板:", lret.shape, lret.index.min().date(), "~", lret.index.max().date())
    lnav = (1 + lret.reindex(sub_cal).fillna(0)).cumprod()
    lmom120 = lnav / lnav.shift(120) - 1
    r_l1, _ = run(d, lmom120); report(d, r_l1, "L1 龙头股 120 日动量选主线", store)
    r_l2, _ = run(d, st_rank * 0.5 + lmom120.rank(axis=1, pct=True) * 0.5)
    report(d, r_l2, "L2 sig_t + 龙头动量 50/50", store)

    print("\n  已完成 %d 个变体" % len(store))


if __name__ == "__main__":
    main()
