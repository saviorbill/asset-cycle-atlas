# -*- coding: utf-8 -*-
"""离线评估：浙商证券《贝塔配置：风格行业轮动体系化方案》(2026-03-09) 与
《量化轮动：锁定高胜率交易池》(2025-09-15) 对板块/指数策略的可迁移价值。
不改线上策略、不更新数据缓存（load_clean_inputs(update=False)）。

两报告均未披露：具体因子公式与权重、调仓频率、交易成本（仅在正文要求"调仓频率应给出准确定义"）。
故不复现其黑箱组合，仅测试其可验证的三条结构主张：
  A. 行业×大小盘交叉池扩充标的广度（本地 110 行业 → 220 交叉篮子）：相关性是否低、动量轮动是否更好；
  B. 行业约束内的风格二次筛选（大小盘动量/反转、股息高/低动量）：行业权重与 20 主题等权完全一致，纯看主题内部选股暴露；
  C. 多主线 Top2/Top3 等权分散 vs 现有 Top1 主线（同一信号、闸门、余仓国债规则）。
"""
import os
import sys

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import PANEL_PARQUET, CACHE_DIR, STOCK_BASIC_CSV  # noqa: E402
from theme_map import industry_to_theme  # noqa: E402
from sector_clean_data import load_clean_inputs, ORIG_MAP, HK_GROUPS, load_bond_series, load_fed_signal  # noqa: E402
from build_sector_strat import W_LONG, W_SHORT, SUB_WEIGHTS, MAIN_BUF, BOND_MA_N, GATE_FULL_TH, GATE_HALF_TH, _emp_pct  # noqa: E402

COST = 0.0005


def perf_daily(r):
    r = r.dropna()
    nav = (1 + r).cumprod()
    yrs = len(r) / 244.0
    cagr = nav.iloc[-1] ** (1 / yrs) - 1
    mdd = (nav / nav.cummax() - 1).min()
    vol = r.std() * np.sqrt(244)
    return round(cagr * 100, 2), round(mdd * 100, 2), round(cagr / vol if vol > 0 else 0, 2)


def topn_momentum_port(score, ret_mat, topn, dedup_ind=None, buffer_top=None):
    # score/ret_mat: 日频宽表；每周最后一个交易日信号，次日生效（pos.shift(1)），按权重变动扣双边万五
    cal = score.index
    sub_cal = cal[cal >= "2017-01-03"]
    _wk = pd.Series(sub_cal, index=sub_cal).resample("W-FRI").last().dropna()
    fris = set(pd.Timestamp(v) for v in _wk.values if pd.Timestamp(v) <= sub_cal[-1])
    w_cur = pd.Series(0.0, index=score.columns)
    w_list = []
    for dt in sub_cal:
        w_list.append(w_cur.values)
        if dt in fris:
            row = score.loc[dt].dropna().sort_values(ascending=False)
            chosen = []
            if buffer_top is not None and len(w_cur[w_cur > 0]) > 0:
                held = [c for c in w_cur[w_cur > 0].index if c in row.index and int(row.rank(ascending=False)[c]) <= buffer_top]
                chosen.extend(held)
            for c in row.index:
                if len(chosen) >= topn:
                    break
                if c in chosen:
                    continue
                if dedup_ind is not None:
                    ind = dedup_ind[c]
                    if any(dedup_ind[x] == ind for x in chosen):
                        continue
                chosen.append(c)
            w_new = pd.Series(0.0, index=score.columns)
            for c in chosen:
                w_new[c] = 1.0 / len(chosen)
            w_cur = w_new
    w_d = pd.DataFrame(w_list, index=sub_cal, columns=score.columns)
    w_exec = w_d.shift(1).fillna(0.0)
    turn = (w_exec - w_exec.shift(1)).abs().sum(axis=1) / 2.0
    r = (w_exec * ret_mat.loc[sub_cal].fillna(0.0)).sum(axis=1) - turn * COST * 2
    return r, float(turn.mean() * 52)


def main():
    d = load_clean_inputs(update=False)
    cal = d["cal"]

    # ---------- 构建个股 → 行业/主题 的市值加权风格切分日收益 ----------
    sb = pd.read_csv(STOCK_BASIC_CSV, usecols=["ts_code", "industry"])
    sb["theme"] = sb["industry"].map(industry_to_theme)
    tbl = pq.read_table(PANEL_PARQUET, columns=["date", "ticker", "close", "total_mv", "dv_ttm"])
    df = tbl.to_pandas()
    del tbl
    df["date"] = pd.to_datetime(df["date"])
    df = df.merge(sb, left_on="ticker", right_on="ts_code", how="inner")
    df = df.sort_values(["ticker", "date"]).reset_index(drop=True)
    g = df.groupby("ticker")
    df["pct"] = g["close"].pct_change()
    df["prev_mv"] = g["total_mv"].shift(1)
    df["mv_rank_ind"] = df.groupby(["date", "industry"])["total_mv"].rank(pct=True)
    df["mv_rank_th"] = df.groupby(["date", "theme"])["total_mv"].rank(pct=True)
    df["dv_rank_th"] = df.groupby(["date", "theme"])["dv_ttm"].rank(pct=True)
    # 分组标签滞后 1 天：第 t 日收益只用 t-1 日已知的分组标签，无未来函数
    df["big_ind"] = g["mv_rank_ind"].shift(1)
    df["big_th"] = g["mv_rank_th"].shift(1)
    df["divhi_th"] = g["dv_rank_th"].shift(1)

    df_sub = df[df["date"].isin(cal) & df["prev_mv"].gt(0) & df["pct"].notna()].copy()
    df_sub["w_x_r"] = df_sub["prev_mv"] * df_sub["pct"]

    # 110 行业×大小盘 220 篮子
    ind_all = pd.read_parquet(os.path.join(CACHE_DIR, "sub_industry_mv_daily.parquet"))
    R110 = ind_all.pivot(index="date", columns="industry", values="ret_mv").reindex(cal)
    cal_p = cal[cal >= "2016-01-04"]
    R110 = R110.loc[cal_p]
    ind_pool_cols = [c for c in R110.columns if R110[c].notna().mean() > 0.95]
    R110 = R110[ind_pool_cols]
    print("行业列数:", len(ind_pool_cols))

    R220_dict = {}
    for side, cond in [("L", df_sub["big_ind"] > 0.5), ("S", df_sub["big_ind"] <= 0.5)]:
        sub = df_sub[cond]
        agg = sub.groupby(["date", "industry"]).agg(wr=("w_x_r", "sum"), w=("prev_mv", "sum"))
        r_mv = (agg["wr"] / agg["w"]).unstack("industry").reindex(cal)
        for col in ind_pool_cols:
            R220_dict["%s_%s" % (col, side)] = r_mv[col] if col in r_mv.columns else pd.Series(np.nan, index=cal)
    R220 = pd.DataFrame(R220_dict, index=cal).loc[cal_p][list(R220_dict.keys())]
    col_to_ind = {c: c.rsplit("_", 1)[0] for c in R220.columns}

    # 行业自身相对收益序列（与各主题/行业池同 universe）
    rel220 = (1 + R220.fillna(0.0)).cumprod().div((1 + d["hs_ser"].pct_change().fillna(0.0)).cumprod(), axis=0)
    score220 = (W_LONG * (rel220 / rel220.shift(120) - 1).rank(axis=1, pct=True)
                + W_SHORT * (rel220 / rel220.shift(20) - 1).rank(axis=1, pct=True)) * 100
    rel110 = (1 + R110.fillna(0.0)).cumprod().div((1 + d["hs_ser"].pct_change().fillna(0.0)).cumprod(), axis=0)
    score110 = (W_LONG * (rel110 / rel110.shift(120) - 1).rank(axis=1, pct=True)
                + W_SHORT * (rel110 / rel110.shift(20) - 1).rank(axis=1, pct=True)) * 100

    c110 = R110[ind_pool_cols].loc["2017-01-01":].corr()
    c220 = R220.loc["2017-01-01":].corr()
    iu = np.triu_indices(len(ind_pool_cols), 1)
    iu220 = np.triu_indices(len(R220.columns), 1)
    mean_c110 = float(np.nanmean(c110.values[iu]))
    mean_c220 = float(np.nanmean(c220.values[iu220]))
    # 同行业切半后的股票只数中位数（检验是否退化成几只股票的伪指数）
    cnt_l = df_sub[df_sub["big_ind"] > 0.5].groupby(["date", "industry"])["ticker"].nunique()
    cnt_s = df_sub[df_sub["big_ind"] <= 0.5].groupby(["date", "industry"])["ticker"].nunique()
    print("行业切半后 L 组日均持股中位数 %.1f 只、S 组 %.1f 只（<10 只的占比：L %.1f%%、S %.1f%%）" % (
        cnt_l.groupby("industry").mean().median(), cnt_s.groupby("industry").mean().median(),
        (cnt_l.groupby("industry").mean() < 10).mean() * 100, (cnt_s.groupby("industry").mean() < 10).mean() * 100))
    # 20 主题×大小盘 = 40 交叉池
    th = pd.read_parquet(os.path.join(CACHE_DIR, "theme_daily.parquet"))
    th["date"] = pd.to_datetime(th["date"])
    ret_t_all = th.pivot(index="date", columns="theme", values="ret_mv").reindex(cal)
    tnames = sorted(t for t in ret_t_all.columns if t != "其他" and t in set(theme_pool_valid(d)))
    R40_dict = {}
    for side, cond in [("L", df_sub["big_th"] > 0.5), ("S", df_sub["big_th"] <= 0.5)]:
        sub = df_sub[cond]
        agg = sub.groupby(["date", "theme"]).agg(wr=("w_x_r", "sum"), w=("prev_mv", "sum"))
        r_mv = (agg["wr"] / agg["w"]).unstack("theme").reindex(cal)
        for t in tnames:
            R40_dict["%s_%s" % (t, side)] = r_mv[t]
    R40 = pd.DataFrame(R40_dict, index=cal)
    rel40 = (1 + R40.fillna(0.0)).cumprod().div(d["hs_ser"], axis=0)
    score40 = (W_LONG * (rel40 / rel40.shift(120) - 1).rank(axis=1, pct=True)
               + W_SHORT * (rel40 / rel40.shift(20) - 1).rank(axis=1, pct=True)) * 100
    c40 = R40.loc["2017-01-01":].corr().values
    print("40 主题交叉池平均两两相关 %.3f" % float(np.nanmean(c40[np.triu_indices(len(R40.columns), 1)])))
    for topn in (5, 10):
        r40, t40 = topn_momentum_port(score40, R40, topn)
        cagr, mdd, sh = perf_daily(r40)
        print("  40主题交叉池 Top%d(纯股票满仓无闸门)：年化 %.2f%% 回撤 %.2f%% 收益/波动 %.2f 年单边换手 %.2f" % (topn, cagr, mdd, sh, t40))

    # 同行业大小盘内部相关
    ls_corr = []
    for ind in ind_pool_cols:
        a, b = ind + "_L", ind + "_S"
        if a in R220.columns and b in R220.columns:
            ls_corr.append(R220.loc["2017-01-01":, a].corr(R220.loc["2017-01-01":, b]))
    print("=== A. 行业×大小盘交叉池（110 行业 → 220 交叉篮子） ===")
    print("池内日收益平均两两相关：110 行业池 %.3f | 220 交叉池 %.3f | 同行业大小盘平均相关 %.3f" % (
        mean_c110, mean_c220, np.mean(ls_corr)))

    for topn in (10, 5):
        r1, t1 = topn_momentum_port(score110, R110, topn)
        r2, t2 = topn_momentum_port(score220, R220, topn, dedup_ind=None)
        r3, t3 = topn_momentum_port(score220, R220, topn, dedup_ind=col_to_ind)
        # 等权基准（全池每日等权）
        rb110 = R110[ind_pool_cols].loc[r1.index].mean(axis=1)
        for name, r, tt in [("110行业池 Top%d" % topn, r1, t1), ("220交叉池 Top%d(不去重)" % topn, r2, t2), ("220交叉池 Top%d(同行业限1只)" % topn, r3, t3)]:
            cagr, mdd, sh = perf_daily(r)
            ann_ex_arith = (r - rb110).mean() * 244 * 100
            print("  %-30s 年化 %6.2f%% 最大回撤 %6.2f%% 收益/波动 %4.2f 年单边换手 %.2f | 相对110行业等权算术年化超额 %+.2f%%" % (
                name, cagr, mdd, sh, tt, ann_ex_arith))
    rb_all = R110[ind_pool_cols].mean(axis=1)
    cagr_b, mdd_b, sh_b = perf_daily(rb_all.loc[r1.index])
    print("  110 行业等权基准：年化 %.2f%% 最大回撤 %.2f%%" % (cagr_b, mdd_b))

    # ---------- B. 行业（20 主题）内部风格二次筛选（严格保持 20 主题各 5% 权重） ----------
    print("\n=== B. 20 主题内部大小盘/股息二次筛选（跨主题权重恒为 1/20，纯测主题内部风格 alpha） ===")
    themes = sorted(t for t in df_sub["theme"].dropna().unique() if t != "其他" and t in theme_pool_valid(d))
    def theme_style_ret(mask):
        sub = df_sub[mask & df_sub["theme"].isin(themes)]
        agg = sub.groupby(["date", "theme"]).agg(wr=("w_x_r", "sum"), w=("prev_mv", "sum"))
        return (agg["wr"] / agg["w"]).unstack("theme").reindex(cal)[themes]

    r_big = theme_style_ret(df_sub["big_th"] > 0.5)
    r_sml = theme_style_ret(df_sub["big_th"] <= 0.5)
    r_dhi = theme_style_ret(df_sub["divhi_th"] > 0.5)
    r_dlo = theme_style_ret(df_sub["divhi_th"] <= 0.5)
    # 主题整体收益（用本地缓存 theme_daily 的 ret_mv 对齐）
    th = pd.read_parquet(os.path.join(CACHE_DIR, "theme_daily.parquet"))
    th["date"] = pd.to_datetime(th["date"])
    ret_t0 = th.pivot(index="date", columns="theme", values="ret_mv").reindex(cal)[themes]

    sub_cal = cal[cal >= "2017-01-06"]
    _wk = pd.Series(sub_cal, index=sub_cal).resample("W-FRI").last().dropna()
    fri_set = set(pd.Timestamp(v) for v in _wk.values if pd.Timestamp(v) <= sub_cal[-1])

    def run_within_theme(r_a, r_b, reverse=False):
        rel_ab = (1 + r_a.fillna(0)).cumprod() / (1 + r_b.fillna(0)).cumprod()
        mom_ab = rel_ab / rel_ab.shift(20) - 1
        want_a = (mom_ab < 0) if reverse else (mom_ab > 0)
        w_a = want_a.astype(float).where(~mom_ab.isna(), 0.5)
        w_a_daily = w_a.loc[sub_cal].reindex(sub_cal).ffill().shift(1).fillna(0.5)
        turn_t = w_a_daily.diff().abs().fillna(0.0)
        ra_s = r_a.loc[sub_cal].fillna(0.0)
        rb_s = r_b.loc[sub_cal].fillna(0.0)
        return (w_a_daily * ra_s + (1 - w_a_daily) * rb_s - turn_t * COST * 2).mean(axis=1)

    for label, ra, rb in [("大小盘", r_big, r_sml), ("股息高低", r_dhi, r_dlo)]:
        r_m = run_within_theme(ra, rb)
        # 反转版复用同函数（临时交换 ra, rb 即等价于反转信号！）注意对称关系：交换后动量选强 = 原信号反转选弱，成本一致
        r_rev = run_within_theme(ra, rb, reverse=True)
        r_mix = 0.5 * (ra.loc[sub_cal].fillna(0.0) + rb.loc[sub_cal].fillna(0.0)).mean(axis=1)  # 50/50 静态风格混合对照
        for nm, rr in [("内选动量选强", r_m), ("内选反转选弱", r_rev), ("主题内50/50风格混合(免调仓对照)", r_mix)]:
            cagr, mdd, sh = perf_daily(rr)
            print("  主题内[%s] %-26s 年化 %.2f%% 回撤 %.2f%% 夏普 %.2f" % (label, nm, cagr, mdd, sh))
        rb_t = ret_t0.loc[sub_cal].mean(axis=1)
        cagr, mdd, sh = perf_daily(rb_t)
        print("  对照：20 主题等权原组合             年化 %.2f%% 回撤 %.2f%% 夏普 %.2f" % (cagr, mdd, sh))

    # ---------- C. 多主线 TopM 等权分散 vs Top1（当前线上完整规则） ----------
    print("\n=== C. 当前板块策略多主线 TopM 分散（M=1/2/3，主线内仍选前2赛道60/40，其余规则全不动） ===")
    run_multimain(d, cal, themes, ret_t0)


def theme_pool_valid(d):
    th = pd.read_parquet(os.path.join(CACHE_DIR, "theme_daily.parquet"))
    return set(th["theme"].unique())


def run_multimain(d, cal, themes, ret_t0):
    sub_cal = cal[cal >= "2017-01-06"]
    _wk = pd.Series(sub_cal, index=sub_cal).resample("W-FRI").last().dropna()
    fri = [pd.Timestamp(v) for k, v in _wk.items() if k <= sub_cal[-1]]
    fri_set = set(fri)
    th = pd.read_parquet(os.path.join(CACHE_DIR, "theme_daily.parquet"))
    th["date"] = pd.to_datetime(th["date"])
    ret_t_all = th.pivot(index="date", columns="theme", values="ret_mv").reindex(cal).fillna(0.0)
    theme_pool = sorted(set(t for t in ret_t_all.columns if t != "其他" and any(ORIG_MAP.get(g) == t for g in ORIG_MAP)))
    rel_all = (1 + ret_t_all[theme_pool].loc[cal]).cumprod().div(d["hs_ser"], axis=0)
    base_sig_t = (W_LONG * (rel_all / rel_all.shift(120) - 1).rank(axis=1, pct=True)
                  + W_SHORT * (rel_all / rel_all.shift(20) - 1).rank(axis=1, pct=True)) * 100
    rs20_a_t, rs120_a_t = rel_all / rel_all.shift(20) - 1, rel_all / rel_all.shift(120) - 1

    a_tracks = sorted(t for t in d["tracks"] if d["mkt_of"][t] == "A股")
    hk_tracks = sorted(t for t in d["tracks"] if d["mkt_of"][t] == "港股")
    rel_sub_a = d["piv_sig"][a_tracks].div(d["hs_ser"], axis=0)
    sig_sub = (W_LONG * (rel_sub_a / rel_sub_a.shift(120) - 1).rank(axis=1, pct=True)
               + W_SHORT * (rel_sub_a / rel_sub_a.shift(20) - 1).rank(axis=1, pct=True)) * 100
    fed = load_fed_signal(cal)
    s1_daily = fed["s1_daily"] if fed is not None else pd.Series(False, index=cal)
    trk_ok = pd.DataFrame(False, index=cal, columns=hk_tracks)
    mdf_idx = d["mdf"].set_index("track")
    for t in hk_tracks:
        ld = pd.to_datetime(str(mdf_idx.loc[t, "list_date"]))
        t_start = cal[min(cal.searchsorted(ld) + 60, len(cal) - 1)]
        trk_ok[t] = s1_daily & (cal >= t_start)
    rs120_a_s, rs20_a_s = rel_sub_a / rel_sub_a.shift(120) - 1, rel_sub_a / rel_sub_a.shift(20) - 1
    hk_grp_ret = pd.DataFrame({g: d["sig_ret"][gs].loc[cal].mean(axis=1) for g, gs in HK_GROUPS.items()}, index=cal)
    rel_hk_g = (1 + hk_grp_ret).cumprod().div(d["hs_ser"], axis=0)
    rs120_hg, rs20_hg = rel_hk_g / rel_hk_g.shift(120) - 1, rel_hk_g / rel_hk_g.shift(20) - 1
    sig_hk_group = pd.DataFrame({g: (W_LONG * _emp_pct(rs120_hg[g], rs120_a_t) + W_SHORT * _emp_pct(rs20_hg[g], rs20_a_t)) * 100
                                 for g in HK_GROUPS}, index=cal)
    rs20_t_disp = pd.concat([rs20_a_t, rs20_hg], axis=1) * 100
    rs120_t_disp = pd.concat([rs120_a_t, rs120_hg], axis=1) * 100
    rel_sub_hk = d["piv_sig"][hk_tracks].div(d["hs_ser"], axis=0)
    rs120_hk, rs20_hk = rel_sub_hk / rel_sub_hk.shift(120) - 1, rel_sub_hk / rel_sub_hk.shift(20) - 1
    sig_hk_track = pd.DataFrame({t: (W_LONG * _emp_pct(rs120_hk[t], rs120_a_s) + W_SHORT * _emp_pct(rs20_hk[t], rs20_a_s)) * 100
                                 for t in hk_tracks}, index=cal).where(trk_ok)
    bond_ret, bond_gap, bond_close = load_bond_series(cal)
    bond_ret, bond_gap = bond_ret.fillna(0.0), bond_gap.fillna(0.0)
    bond_ma_ok = (bond_close.ffill() > bond_close.ffill().rolling(BOND_MA_N).mean()).fillna(False)
    hyb_ret, hyb_gap, cash_r, fast = d["hyb_ret"], d["hyb_gap"], d["cash_r"], d["fast"]
    COST = 0.0005

    for M in (1, 2, 3):
        w_cur, pend_w, cur_themes = {}, None, []
        r_list, turn_list = [], []
        for dt in sub_cal:
            if pend_w is not None:
                turn = sum(abs(pend_w.get(g, 0) - w_cur.get(g, 0)) for g in set(pend_w) | set(w_cur)) / 2.0
                old_on = sum(wt * (float(bond_gap.loc[dt]) if g == "_BOND_" else 0.0 if g == "_CASH_" else float(hyb_gap.loc[dt, g])) for g, wt in w_cur.items())
                new_in = 0.0
                for g, wt in pend_w.items():
                    if g == "_BOND_":
                        r_g, gp = float(bond_ret.loc[dt]), float(bond_gap.loc[dt])
                        new_in += wt * ((1 + r_g) / (1 + gp) - 1.0)
                    elif g == "_CASH_":
                        continue
                    else:
                        r_g, gp = float(hyb_ret.loc[dt, g]), float(hyb_gap.loc[dt, g])
                        new_in += wt * ((1 + r_g) / (1 + gp) - 1.0)
                rp = old_on + new_in + pend_w.get("_CASH_", 0.0) * float(cash_r.loc[dt]) - turn * COST * 2
                w_cur, pend_w = pend_w, None
                turn_list.append(turn)
            else:
                rp = sum(wt * (float(bond_ret.loc[dt]) if g == "_BOND_" else float(cash_r.loc[dt]) if g == "_CASH_" else float(hyb_ret.loc[dt, g]))
                         for g, wt in w_cur.items())
            r_list.append(rp)
            if dt in fri_set:
                row_t = base_sig_t.loc[dt].copy()
                for g, gs in HK_GROUPS.items():
                    if all(bool(trk_ok.loc[dt, t]) for t in gs):
                        row_t[g] = float(sig_hk_group.loc[dt, g])
                row_t = row_t.dropna()
                rk_t = row_t.rank(ascending=False)
                if M == 1:
                    mx_t = float(row_t.max())
                    tied_t = [t for t, v in row_t.items() if mx_t - float(v) <= 1e-6]
                    raw_top1 = tied_t[0] if len(tied_t) == 1 else sorted(
                        tied_t, key=lambda t: (-round(float(rs20_t_disp.loc[dt, t]), 8), -round(float(rs120_t_disp.loc[dt, t]), 8), t))[0]
                    mt1 = cur_themes[0] if (cur_themes and cur_themes[0] in row_t.index and float(row_t[raw_top1] - row_t[cur_themes[0]]) <= MAIN_BUF) else raw_top1
                    chosen = [mt1]
                else:
                    chosen = [t for t in cur_themes if t in row_t.index and rk_t[t] <= M + 1][:M]
                    for t in row_t.sort_values(ascending=False).index:
                        if len(chosen) >= M:
                            break
                        if t not in chosen:
                            chosen.append(t)
                cur_themes = chosen
                f_val = float(fast.loc[dt]) if pd.notna(fast.loc[dt]) else 0.0
                gm = 1.0 if f_val >= GATE_FULL_TH else (0.5 if f_val >= GATE_HALF_TH else 0.0)
                w_eq = {}
                for mt in chosen:
                    if mt in HK_GROUPS:
                        cand = [t for t in HK_GROUPS[mt] if bool(trk_ok.loc[dt, t])]
                        row_s = sig_hk_track.loc[dt, cand].dropna()
                    else:
                        cand = [g for g in a_tracks if ORIG_MAP.get(g) == mt]
                        row_s = sig_sub.loc[dt, cand].dropna()
                    if len(row_s) == 0:
                        continue
                    s = row_s.sort_values(ascending=False).head(2)
                    # 只有1个赛道时原策略配60%（总权益上限随M自然缩放）
                    for g, wt in zip(s.index, SUB_WEIGHTS[:len(s)]):
                        w_eq[g] = w_eq.get(g, 0.0) + wt * gm / M
                res_w = max(0.0, 1.0 - sum(w_eq.values()))
                w_new = dict(w_eq)
                if res_w > 1e-6:
                    w_new["_BOND_" if bool(bond_ma_ok.loc[dt]) else "_CASH_"] = res_w
                pend_w = w_new
        r_s = pd.Series(r_list, index=sub_cal)
        nav = (1 + r_s).cumprod()
        yrs = (sub_cal[-1] - sub_cal[0]).days / 365.25
        cagr = nav.iloc[-1] ** (1 / yrs) - 1
        mdd = (nav / nav.cummax() - 1).min()
        vol = r_s.std() * np.sqrt(252)
        print("  Top%d 主线等权：年化 %.2f%% 回撤 %.2f%% 夏普(cagr/vol) %.2f 卡玛 %.2f 年单边换手 %.2f" % (
            M, cagr * 100, mdd * 100, cagr / vol, cagr / abs(mdd), float(np.mean(turn_list) * 52)))


if __name__ == "__main__":
    main()
