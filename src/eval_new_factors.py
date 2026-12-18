# -*- coding: utf-8 -*-
"""评估新因子对 20 大主题轮动的独立 IC 与增量 IC（对进攻动量正交化），无未来函数。"""
import os
import sys
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import CACHE_DIR, STOCK_BASIC_CSV, INDEX_CSV  # noqa: E402
from theme_map import industry_to_theme  # noqa: E402
import build_sector_strat as B  # noqa: E402

NF_DIR = os.path.join(CACHE_DIR, "new_factors")
RATING_MAP = {
    "买入": 2, "强烈推荐": 2, "推荐": 2, "跑赢行业": 2, "优于大市": 2, "买进": 2,
    "增持": 1, "谨慎推荐": 1, "审慎增持": 1, "谨慎增持": 1, " outperform": 1,
    "中性": 0, "持有": 0, "同步大市": 0, "观望": 0, "标配": 0, "中性偏谨慎": 0,
    "减持": -1, "卖出": -1, "回避": -1, "underperform": -1,
}


def build_report_factors():
    rc = pd.read_parquet(os.path.join(NF_DIR, "report_rc.parquet"))
    sb = pd.read_csv(STOCK_BASIC_CSV, usecols=["ts_code", "industry"]).dropna(subset=["industry"])
    sb["theme"] = sb["industry"].map(industry_to_theme)
    rc = rc.merge(sb[["ts_code", "theme"]], on="ts_code", how="inner")
    rc["date"] = pd.to_datetime(rc["report_date"].astype(str).str.replace("-", "", regex=False), format="%Y%m%d")
    rc = rc[rc["date"] >= "2023-10-01"].copy()
    rc["eps"] = pd.to_numeric(rc["eps"], errors="coerce")
    rc["rating_num"] = rc["rating"].astype(str).str.strip().map(RATING_MAP)
    rc["tp_hi"] = pd.to_numeric(rc["max_price"], errors="coerce")
    rc["tp_lo"] = pd.to_numeric(rc["min_price"], errors="coerce")
    rc["tp_mid"] = rc[["tp_hi", "tp_lo"]].mean(axis=1)

    cal, ret_t, amt_t, hyb_ret, is_etf, etf_c, sig_t, sig_g, rel_t, rel_g, b_nav = B.load_inputs()
    fri = [d for d in pd.Series(cal, index=cal).resample("W-FRI").last().dropna() if d >= pd.Timestamp("2024-06-01")]

    # 个股日度收盘价（用于计算目标价空间）
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")["沪深300"].dropna()
    px = px[px > 0].reindex(cal).ffill()
    b_nav = (1 + px.pct_change(fill_method=None).fillna(0)).cumprod()
    rel_t = (1 + ret_t).cumprod().div(b_nav, axis=0)
    mom_sc = (0.8 * (rel_t / rel_t.shift(120) - 1).rank(axis=1, pct=True)
              + 0.2 * (rel_t / rel_t.shift(20) - 1).rank(axis=1, pct=True)) * 100

    rows = []
    for d in fri:
        d60 = d - pd.Timedelta(days=85)
        d20 = d - pd.Timedelta(days=28)
        d120 = d - pd.Timedelta(days=170)
        w60 = rc[(rc["date"] > d60) & (rc["date"] <= d)]
        w20 = rc[(rc["date"] > d20) & (rc["date"] <= d)]
        w120 = rc[(rc["date"] > d120) & (rc["date"] <= d)]
        if not len(w60):
            continue
        # 每只股票最新一条含 EPS 的预测（当前财年或次年 Q4）
        w_eps = w60[w60["eps"].notna() & (w60["eps"] > 0)].copy()
        w_eps["fy"] = w_eps["date"].dt.year.astype(str) + "Q4"
        w_eps["fy_next"] = (w_eps["date"].dt.year + 1).astype(str) + "Q4"
        w_eps = w_eps[w_eps["quarter"].isin(w_eps["fy"]) | w_eps["quarter"].isin(w_eps["fy_next"])]
        latest_eps = w_eps.sort_values("date").groupby("ts_code").last()
        prev_eps = w_eps[w_eps["date"] <= d20].sort_values("date").groupby("ts_code").last()
        # 每只股票最新评级（近 85 天 vs 之前 85~170 天）
        w_rt = w60[w60["rating_num"].notna()].sort_values("date").groupby("ts_code").last()
        w_rt_prev = w120[w120["rating_num"].notna() & (w120["date"] <= d20)].sort_values("date").groupby("ts_code").last()

        n20 = w20.groupby("ts_code").size()
        n120 = w120.groupby("ts_code").size()
        themes = w60.groupby("theme")["ts_code"].nunique()
        for th, g in w60.groupby("theme"):
            n_stk = g["ts_code"].nunique()
            if n_stk < 3:
                continue
            th_eps = latest_eps[latest_eps["theme"] == th]
            th_prev = prev_eps[prev_eps["theme"] == th]
            common = th_eps.index.intersection(th_prev.index)
            rev = (th_eps.loc[common, "eps"] / th_prev.loc[common, "eps"] - 1).replace([np.inf, -np.inf], np.nan).dropna()
            eps_breadth = float(((rev > 0.02).sum() - (rev < -0.02).sum()) / len(rev)) if len(rev) >= 3 else np.nan
            eps_mean = float(rev.clip(-0.3, 0.3).mean()) if len(rev) >= 3 else np.nan

            th_rt = w_rt[w_rt["theme"] == th]
            th_rt_p = w_rt_prev[w_rt_prev["theme"] == th]
            c_rt = th_rt.index.intersection(th_rt_p.index)
            if len(c_rt) >= 3:
                diff = th_rt.loc[c_rt, "rating_num"] - th_rt_p.loc[c_rt, "rating_num"]
                rating_up = float(((diff > 0).sum() - (diff < 0).sum()) / len(c_rt))
            else:
                rating_up = np.nan

            th_n20 = n20.reindex(g["ts_code"].unique()).fillna(0)
            th_n120 = n120.reindex(g["ts_code"].unique()).fillna(0)
            heat = float(np.log((th_n20.sum() + 1) / (th_n120.sum() / 6.0 + 1)))
            cov_chg = float(((th_n20 > 0).mean()) - ((th_n120 > 0).mean()))
            rows.append(dict(date=d, theme=th, eps_breadth=eps_breadth, eps_mean=eps_mean,
                             rating_up=rating_up, rc_heat=heat, cov_chg=cov_chg, n_cov=n_stk))
    F = pd.DataFrame(rows)
    return F, cal, ret_t, mom_sc


def eval_factors(F, cal, ret_t, mom_sc):
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")["沪深300"].dropna()
    px = px[px > 0].reindex(cal).ffill()
    b_ret = px.pct_change(fill_method=None).fillna(0)
    fri = sorted(F["date"].unique())
    fwd1, fwd4 = {}, {}
    for i, d in enumerate(fri[:-4]):
        i1 = cal.get_loc(d)
        nxt1 = fri[i + 1]
        nxt4 = fri[i + 4]
        days1 = cal[(cal > d) & (cal <= nxt1)]
        days4 = cal[(cal > d) & (cal <= nxt4)]
        b1 = (1 + b_ret.loc[days1]).prod() - 1
        b4 = (1 + b_ret.loc[days4]).prod() - 1
        fwd1[d] = ((1 + ret_t.loc[days1]).prod() - 1 - b1) * 100
        fwd4[d] = ((1 + ret_t.loc[days4]).prod() - 1 - b4) * 100

    factors = ["eps_breadth", "eps_mean", "rating_up", "rc_heat", "cov_chg"]
    print("\n=== 因子周度 Rank IC（2022-06 ~ 最新，对沪深300超额收益）===")
    print("%-13s | %14s %14s | %14s %14s | %s" % ("因子", "IC_1周(全)", "IC_4周(全)", "IC_1周(22-24)", "IC_1周(25-26)", "增量IC_1周(正交动量)"))
    for f in factors:
        sub = F[["date", "theme", f]].dropna()
        ics1, ics4, ics_tr, ics_te, inc_ics = [], [], [], [], []
        for d, g in sub.groupby("date"):
            if d not in fwd1 or len(g) < 8:
                continue
            g = g.set_index("theme")
            y1 = fwd1[d].reindex(g.index)
            y4 = fwd4[d].reindex(g.index)
            x = g[f]
            m = x.notna() & y1.notna()
            if m.sum() < 8 or x[m].std() < 1e-9:
                continue
            ic1 = x[m].corr(y1[m], method="spearman")
            ic4 = x[m].corr(y4[m], method="spearman") if y4.notna().sum() >= 8 else np.nan
            ics1.append((d, ic1)); ics4.append(ic4)
            if d.year <= 2024: ics_tr.append(ic1)
            else: ics_te.append(ic1)
            # 对动量得分做截面正交（残差增量 IC）
            m_sc = mom_sc.loc[d].reindex(g.index)
            mm = m & m_sc.notna()
            if mm.sum() >= 8:
                rx = x[mm] - np.polyval(np.polyfit(m_sc[mm], x[mm], 1), m_sc[mm])
                ry = y1[mm] - np.polyval(np.polyfit(m_sc[mm], y1[mm], 1), m_sc[mm])
                if rx.std() > 1e-9:
                    inc_ics.append(rx.corr(ry, method="spearman"))
        s1 = pd.Series(dict(ics1))
        print("%-13s | %+7.3f (n=%3d) %+7.3f       | %+7.3f       %+7.3f       | %+7.3f" % (
            f, s1.mean(), s1.notna().sum(), np.nanmean(ics4),
            np.mean(ics_tr) if ics_tr else np.nan, np.mean(ics_te) if ics_te else np.nan,
            np.nanmean(inc_ics)))
    F.to_parquet(os.path.join(NF_DIR, "sector_report_factors.parquet"), index=False)


if __name__ == "__main__":
    F, cal, ret_t, mom_sc = build_report_factors()
    eval_factors(F, cal, ret_t, mom_sc)
