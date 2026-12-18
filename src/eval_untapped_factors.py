# -*- coding: utf-8 -*-
"""未利用数据源因子化评估（指数择时 + 20大主题板块轮动），无未来函数。

候选数据源（本地已有多年沉淀、尚未进入评分体系）：
  1. 北向持股占比变化 hk_hold（2016-06 ~ 2026-12）
  2. 产业资本净减持 stk_holdertrade（2008 ~ 2026-11）
  3. 回购强度 repurchase（2008 ~ 2026-11）
  4. 未来 20 日解禁压力 share_float（2005 ~ 2026-11）
  5. 筹码获利比例 cyq_perf（2018 ~ 2026-11）
  6. 融资交易拥挤度 margin_detail（2010 ~ 2026-11）

输出：cache/new_factors/untapped_sector_panel.parquet / untapped_index_panel.parquet + IC 报告
"""
import glob
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR, CACHE_DIR, INDEX_CSV  # noqa: E402
from theme_map import industry_to_theme  # noqa: E402
import build_sector_strat as B  # noqa: E402

OUT_DIR = os.path.join(CACHE_DIR, "new_factors")
IDX_MAP = {"000300.SH": "沪深300", "000905.SH": "中证500", "000852.SH": "中证1000",
           "399006.SZ": "创业板指", "000688.SH": "科创50", "932000.CSI": "中证2000"}
FACTORS = {
    "hk_chg20": +1,       # 北向持股占比 20 日变化（外资增持）
    "hk_chg60": +1,       # 北向持股占比 60 日变化
    "insider20": +1,      # 产业资本 20 日净增持/自由流通市值（净减持为负）
    "buyback60": +1,      # 近 60 日回购金额/自由流通市值
    "unlock20": -1,       # 未来 20 日解禁股数/流通股本（解禁压力为负）
    "winner": -1,         # 筹码获利比例（高获利盘兑现压力）
    "winner_chg20": -1,   # 筹码获利比例 20 日变化
    "marg_buy20": -1,     # 20 日融资买入额/成交额（杠杆拥挤）
    "marg_bal20": -1,     # 20 日融资余额变化/自由流通市值
}


def parse_ymd(s):
    return pd.to_datetime(s.astype(str).str.replace(r"\.0$", "", regex=True), format="%Y%m%d", errors="coerce")


def fridays_from_cal(cal, start="2017-01-01"):
    s = pd.Series(cal, index=cal).resample("W-FRI").last().dropna()
    return pd.DatetimeIndex(s[s >= start])


def load_panel_mv(fri):
    """读取周五截面自由流通市值与流通股本。"""
    p = os.path.join(DATA_DIR, "panel_csi_all_full.parquet")
    df = pd.read_parquet(p, columns=["date", "ticker", "close_raw", "total_mv", "float_share", "free_share"])
    df["date"] = pd.to_datetime(df["date"])
    df = df[df["date"].isin(fri)].copy()
    df["theme"] = df["ticker"].map(THEME_OF)
    df["ff_val"] = df["free_share"].fillna(df["float_share"]) * 1e4 * df["close_raw"]
    return df


def eval_sector(F, cal, ret_t, mom_sc):
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")["沪深300"].dropna()
    px = px[px > 0].reindex(cal).ffill()
    b_ret = px.pct_change(fill_method=None).fillna(0)
    fri = sorted(F["date"].unique())
    fwd1, fwd4 = {}, {}
    for i, d in enumerate(fri[:-4]):
        i1, i4 = cal.get_loc(d), cal.get_loc(fri[i + 4])
        days1, days4 = cal[i1 + 1: cal.get_loc(fri[i + 1]) + 1], cal[i1 + 1: i4 + 1]
        b1, b4 = (1 + b_ret.loc[days1]).prod() - 1, (1 + b_ret.loc[days4]).prod() - 1
        fwd1[d] = ((1 + ret_t.loc[days1]).prod() - 1 - b1) * 100
        fwd4[d] = ((1 + ret_t.loc[days4]).prod() - 1 - b4) * 100

    print("\n=== 板块轮动（20 大主题，对沪深300超额收益）===")
    print("%-14s | %7s %5s | %7s | %7s %7s | %7s | %7s" % (
        "因子", "IC_1周", "样本", "IC_4周", "IC_17-21", "IC_22-26", "动量增量IC", "符号一致"))
    res = []
    for f, prior in FACTORS.items():
        sub = F[["date", "theme", f]].dropna()
        ics1, ics4, inc, pre, post = [], [], [], [], []
        for d, g in sub.groupby("date"):
            if d not in fwd1:
                continue
            g = g.set_index("theme")
            x = g[f]
            y1, y4 = fwd1[d].reindex(g.index), fwd4[d].reindex(g.index)
            m = x.notna() & y1.notna()
            if m.sum() < 10 or x[m].std() < 1e-12:
                continue
            ic1 = x[m].corr(y1[m], method="spearman")
            ics1.append((d, ic1))
            if y4.notna().sum() >= 10:
                ics4.append(x[m].corr(y4[m], method="spearman"))
            (pre if d.year <= 2021 else post).append(ic1)
            ms = mom_sc.loc[d].reindex(g.index)
            mm = m & ms.notna()
            if mm.sum() >= 10:
                rx = x[mm] - np.polyval(np.polyfit(ms[mm], x[mm], 1), ms[mm])
                ry = y1[mm] - np.polyval(np.polyfit(ms[mm], y1[mm], 1), ms[mm])
                if rx.std() > 1e-12:
                    inc.append(rx.corr(ry, method="spearman"))
        s = pd.Series(dict(ics1))
        if not len(s):
            continue
        m1, m4, mi = s.mean(), np.nanmean(ics4), np.nanmean(inc)
        consistent = (m1 > 0 and mi > 0) or (m1 < 0 and mi < 0)
        good = (m1 * prior > 0.03) and (mi * prior > 0.015)
        print("%-14s | %+7.3f %5d | %+7.3f | %+7.3f %+7.3f | %+7.3f | %s" % (
            f, m1, len(s), m4, np.nanmean(pre), np.nanmean(post), mi,
            "★达标" if good else ("同向" if consistent else "反向")))
        res.append(dict(factor=f, ic1=m1, ic4=m4, inc_ic=mi, prior=prior, good=good))
    return pd.DataFrame(res)


def eval_index(FI, px_idx):
    print("\n=== 指数择时（时序 Spearman IC，因子值 vs 未来收益；正号=同向有效）===")
    print("%-14s | %-24s | %-24s" % ("因子", "IC_4周(300/500/1000)", "IC_13周(300/500/1000)"))
    for f, prior in FACTORS.items():
        if f not in FI.columns:
            continue
        out4, out13, dirs = [], [], []
        for nm in ["沪深300", "中证500", "中证1000"]:
            s = px_idx[nm].dropna()
            s = s[s > 0]
            sub = FI[FI["index"] == nm].set_index("date")[f].dropna().reindex(s.index).ffill()
            f4 = (s.shift(-4) / s - 1).reindex(sub.index)
            f13 = (s.shift(-13) / s - 1).reindex(sub.index)
            m4 = sub.notna() & f4.notna()
            m13 = sub.notna() & f13.notna()
            ic4 = sub[m4].corr(f4[m4], method="spearman") if m4.sum() > 60 else np.nan
            ic13 = sub[m13].corr(f13[m13], method="spearman") if m13.sum() > 60 else np.nan
            out4.append(ic4); out13.append(ic13)
            dirs.append((not np.isnan(ic4)) and (ic4 * prior > 0.05))
        print("%-14s | %+7.3f / %+7.3f / %+7.3f | %+7.3f / %+7.3f / %+7.3f | 先验同向 %d/3" % (
            f, out4[0], out4[1], out4[2], out13[0], out13[1], out13[2], sum(dirs)))


def main():
    global THEME_OF
    sb = pd.read_csv(os.path.join(DATA_DIR, "stock_basic_all.csv"), usecols=["ts_code", "industry"])
    THEME_OF = sb.set_index("ts_code")["industry"].map(industry_to_theme).to_dict()
    cal, ret_t, amt_t, hyb_ret, is_etf, etf_c, sig_t, sig_g, rel_t, rel_g, b_nav = B.load_inputs()
    fri = fridays_from_cal(cal, "2017-01-01")

    print("1/6 读取周五市值面板...", flush=True)
    mv = load_panel_mv(fri)
    mv_idx = mv.set_index(["date", "ticker"])

    # 指数历史成分权重（月末权重前向填充到周五）
    w_frames = []
    for fp in sorted(glob.glob(os.path.join(DATA_DIR, "ml_data", "index_weight", "*.parquet"))):
        w_frames.append(pd.read_parquet(fp))
    iw = pd.concat(w_frames, ignore_index=True)
    iw["date"] = pd.to_datetime(iw["trade_date"].astype(str))
    iw = iw[iw["index_code"].isin(IDX_MAP)]
    iw_parts = []
    for icode, g in iw.groupby("index_code"):
        wide = g.pivot(index="date", columns="con_code", values="weight").sort_index()
        wide = wide.reindex(wide.index.union(fri)).ffill().reindex(fri)
        lg = wide.stack().rename("weight").reset_index()
        lg.columns = ["date", "con_code", "weight"]
        lg["index_code"] = icode
        iw_parts.append(lg)
    iw_fri = pd.concat(iw_parts, ignore_index=True)

    def agg_both(stk_ser, col_name):
        """stk_ser: DataFrame(date, ticker, val) → 主题市值加权均值 + 指数权重加权均值"""
        d = stk_ser.merge(mv[["date", "ticker", "theme", "ff_val"]], on=["date", "ticker"], how="inner")
        d = d.dropna(subset=["val"])
        d["ff_mv"] = d["ff_val"].fillna(0)
        th = d.groupby(["date", "theme"]).apply(
            lambda g: np.average(g["val"], weights=g["ff_mv"]) if g["ff_mv"].sum() > 0 else np.nan
        ).rename(col_name).reset_index().rename(columns={"theme": "group"})
        d2 = d.merge(iw_fri,
                     left_on=["date", "ticker"], right_on=["date", "con_code"], how="inner")
        ix = d2.groupby(["date", "index_code"]).apply(
            lambda g: np.average(g["val"], weights=g["weight"].fillna(0))
        ).rename(col_name).reset_index()
        ix["group"] = ix["index_code"].map(IDX_MAP)
        return th, ix[["date", "group", col_name]]

    panels_th, panels_ix = [], []

    print("2/6 北向持股 hk_hold ...", flush=True)
    hk = pd.read_csv(os.path.join(DATA_DIR, "alt_hk_hold_tushare.csv"), usecols=["ts_code", "trade_date", "ratio"])
    hk["date"] = parse_ymd(hk["trade_date"])
    hk = hk.dropna(subset=["date"]).sort_values(["ts_code", "date"])
    for lag, nm in [(20, "hk_chg20"), (60, "hk_chg60")]:
        hk["val"] = hk["ratio"] - hk.groupby("ts_code")["ratio"].shift(lag)
        th, ix = agg_both(hk[hk["date"].isin(fri)][["date", "ts_code", "val"]].rename(columns={"ts_code": "ticker"}), nm)
        panels_th.append(th); panels_ix.append(ix)

    print("3/6 产业资本增减持 + 回购 + 解禁 ...", flush=True)
    mv_sum = mv.groupby(["date", "theme"])["ff_val"].sum().unstack("theme")
    px_close = pd.read_parquet(os.path.join(DATA_DIR, "panel_csi_all_full.parquet"), columns=["date", "ticker", "close_raw"])
    px_close["date"] = pd.to_datetime(px_close["date"])
    ht = pd.read_parquet(os.path.join(DATA_DIR, "ml_data", "stk_holdertrade", "stk_holdertrade_all.parquet"))
    ht["date"] = parse_ymd(ht["ann_date"])
    ht["sign"] = ht["in_de"].map({"IN": 1, "DE": -1}).fillna(0)
    ht = ht.sort_values("date")
    pc_s = px_close.rename(columns={"ticker": "ts_code"}).sort_values("date")
    ht = pd.merge_asof(ht, pc_s, on="date", by="ts_code", direction="backward")
    ht["amt"] = ht["sign"] * pd.to_numeric(ht["change_vol"], errors="coerce").fillna(0) * ht["close_raw"].fillna(0)
    ht["theme"] = ht["ts_code"].map(THEME_OF)
    ht_d = ht.groupby(["date", "theme"])["amt"].sum().unstack("theme").reindex(fri)
    ht_d = ht_d.reindex(columns=mv_sum.columns).fillna(0).rolling(4, min_periods=1).sum()
    ins = (ht_d.div(mv_sum) * 100).stack().rename("insider20").reset_index()
    panels_th.append(ins.rename(columns={"level_0": "date", "level_1": "theme", "theme": "group"}))
    def wide_ix(df_wide, col_name):
        out = (df_wide.stack().rename(col_name).reset_index()
               .rename(columns={"level_0": "date", "level_1": "index_code", "index_code": "group"}))
        out["group"] = out["group"].map(IDX_MAP)
        return out

    idx_mv = mv.merge(iw_fri, left_on=["date", "ticker"], right_on=["date", "con_code"])
    idx_mv_sum = idx_mv.groupby(["date", "index_code"])["ff_val"].sum().unstack("index_code").reindex(fri)
    ht_idx = ht.merge(iw_fri, left_on=["date", "ts_code"], right_on=["date", "con_code"])
    ht_id = ht_idx.groupby(["date", "index_code"])["amt"].sum().unstack("index_code").reindex(fri).fillna(0).rolling(4, min_periods=1).sum()
    panels_ix.append(wide_ix(ht_id.div(idx_mv_sum) * 100, "insider20"))

    rp = pd.read_parquet(os.path.join(DATA_DIR, "ml_data", "repurchase", "repurchase_all.parquet"))
    rp = rp[rp["proc"] == "实施"].copy()
    rp["date"] = parse_ymd(rp["ann_date"])
    rp["amt"] = pd.to_numeric(rp["amount"], errors="coerce").fillna(0)
    rp["theme"] = rp["ts_code"].map(THEME_OF)
    rp_d = rp.groupby(["date", "theme"])["amt"].sum().unstack("theme").reindex(fri).rolling(12, min_periods=1).sum()
    bb = (rp_d.div(mv_sum) * 100).stack().rename("buyback60").reset_index()
    panels_th.append(bb.rename(columns={"level_0": "date", "level_1": "theme", "theme": "group"}))

    sf = pd.read_parquet(os.path.join(DATA_DIR, "ml_data", "share_float", "share_float_all.parquet"))
    sf["fdate"] = parse_ymd(sf["float_date"])
    sf["theme"] = sf["ts_code"].map(THEME_OF)
    rows = []
    mv_by_d = {d: g.groupby("theme")["float_share"].sum() for d, g in mv.groupby("date")}
    sf_valid = sf.dropna(subset=["fdate", "theme"])
    for d in fri:
        fut = sf_valid[(sf_valid["fdate"] > d) & (sf_valid["fdate"] <= d + pd.Timedelta(days=28))]
        if not len(fut):
            continue
        g = fut.groupby("theme")["float_share"].sum()
        denom = mv_by_d.get(d)
        if denom is None:
            continue
        for th, v in (g / denom).dropna().items():
            rows.append(dict(date=d, group=th, unlock20=v))
    panels_th.append(pd.DataFrame(rows, columns=["date", "group", "unlock20"]))

    print("4/6 筹码获利比例 cyq_perf ...", flush=True)
    cy = pd.read_csv(os.path.join(DATA_DIR, "alt_cyq_perf_tushare.csv"), usecols=["ts_code", "trade_date", "winner_rate"])
    cy["date"] = parse_ymd(cy["trade_date"])
    cy = cy.dropna(subset=["date"])
    cy_w = cy[cy["date"].isin(fri)].rename(columns={"ts_code": "ticker", "winner_rate": "val"})
    th, ix = agg_both(cy_w[["date", "ticker", "val"]], "winner")
    panels_th.append(th); panels_ix.append(ix)
    th_chg = th.sort_values(["group", "date"]).copy()
    th_chg["winner_chg20"] = th_chg.groupby("group")["winner"].diff(4)
    panels_th.append(th_chg[["date", "group", "winner_chg20"]])
    ix_chg = ix.sort_values(["group", "date"]).copy()
    ix_chg["winner_chg20"] = ix_chg.groupby("group")["winner"].diff(4)
    panels_ix.append(ix_chg[["date", "group", "winner_chg20"]])

    print("5/6 个股两融拥挤度 margin_detail ...", flush=True)
    mg_frames = []
    for fp in sorted(glob.glob(os.path.join(DATA_DIR, "ml_data", "margin_detail", "*.parquet"))):
        mg_frames.append(pd.read_parquet(fp, columns=["trade_date", "ts_code", "rzmre", "rzye"]))
    mg = pd.concat(mg_frames, ignore_index=True)
    mg["date"] = parse_ymd(mg["trade_date"])
    amt_d = pd.read_parquet(os.path.join(DATA_DIR, "panel_csi_all_full.parquet"), columns=["date", "ticker", "amount"])
    amt_d["date"] = pd.to_datetime(amt_d["date"])
    mg = mg.merge(amt_d, left_on=["date", "ts_code"], right_on=["date", "ticker"], how="left")
    mg["theme"] = mg["ts_code"].map(THEME_OF)
    g = mg.groupby(["date", "theme"])[["rzmre", "amount"]].sum()
    mb = (g["rzmre"].unstack("theme").reindex(fri).rolling(4).sum()
          / g["amount"].unstack("theme").reindex(fri).rolling(4).sum())
    panels_th.append(mb.stack().rename("marg_buy20").reset_index().rename(columns={"level_0": "date", "level_1": "theme", "theme": "group"}))
    rz = mg.groupby(["date", "theme"])["rzye"].sum().unstack("theme").reindex(fri)
    panels_th.append((rz.diff(4).div(mv_sum) * 100).stack().rename("marg_bal20").reset_index().rename(columns={"level_0": "date", "level_1": "theme", "theme": "group"}))
    mg_idx = mg.merge(iw_fri, left_on=["date", "ts_code"], right_on=["date", "con_code"])
    gi = mg_idx.groupby(["date", "index_code"])[["rzmre", "amount", "rzye"]].sum()
    mb_i = (gi["rzmre"].unstack("index_code").reindex(fri).rolling(4).sum()
            / gi["amount"].unstack("index_code").reindex(fri).rolling(4).sum())
    panels_ix.append(wide_ix(mb_i, "marg_buy20"))
    rz_i = gi["rzye"].unstack("index_code").reindex(fri)
    panels_ix.append(wide_ix(rz_i.diff(4).div(idx_mv_sum) * 100, "marg_bal20"))

    print("6/6 汇总评估 ...", flush=True)
    F = panels_th[0]
    for p in panels_th[1:]:
        assert "date" in p.columns and "group" in p.columns, p.columns.tolist()
        F = F.merge(p, on=["date", "group"], how="outer")
    F = F.rename(columns={"group": "theme"}).dropna(subset=["theme"])
    F.to_parquet(os.path.join(OUT_DIR, "untapped_sector_panel.parquet"), index=False)
    FI = panels_ix[0]
    for p in panels_ix[1:]:
        FI = FI.merge(p, on=["date", "group"], how="outer")
    FI = FI.rename(columns={"group": "index"}).dropna(subset=["index"])
    FI.to_parquet(os.path.join(OUT_DIR, "untapped_index_panel.parquet"), index=False)

    mom_sc = (0.8 * (rel_t / rel_t.shift(120) - 1).rank(axis=1, pct=True)
              + 0.2 * (rel_t / rel_t.shift(20) - 1).rank(axis=1, pct=True)) * 100
    eval_sector(F, cal, ret_t, mom_sc)
    px_idx = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date").resample("W-FRI").last()
    eval_index(FI, px_idx)


if __name__ == "__main__":
    main()
