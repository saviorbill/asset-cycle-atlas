# -*- coding: utf-8 -*-
"""离线复现评估：东吴证券“技术分析拥抱选股因子”6 篇报告的因子改进方案。
不改线上策略、不更新缓存（load_clean_inputs(update=False)）。

本地数据边界：
- 有全 A 日频 OHLC、换手率、总市值（2015-12 ~ 2026-12），可精确复现 UBL、KPLUS、PLUS20、DRet20、
  STR、GTR、STR_Turbo、TPS（PLUS 双向回归残差法）；
- 无分钟成交量长历史 → 无法复现 UTD（换手率均匀度）、CPV 分时版（PV_corr_std_1430）、mom_1430_smart、RCP；
- 无开盘集合竞价换手率单独序列 → CTR 无法精确复现（日内/隔夜换手率依赖集合竞价）。
执行口径：月末收盘出信号、次月首个交易日开盘买入并持有至下月调仓日开盘（O.ffill 估值停牌股），双边成本另列扣费前后。
股票池：剔除北交所、当前名称含 ST/退（静态过滤局限）、上市未满 60 交易日、当日无成交股票；月度因子市值中性化（对数市值一元回归残差）。
"""
import os
import sys
import time

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import PANEL_PARQUET, CACHE_DIR, STOCK_BASIC_CSV  # noqa: E402
from theme_map import industry_to_theme  # noqa: E402
from eval_ky_gv_style import run_sector_variant  # noqa: E402
from sector_clean_data import load_clean_inputs, ORIG_MAP, HK_GROUPS, load_bond_series, load_fed_signal  # noqa: E402
from build_sector_strat import W_LONG, W_SHORT, BOND_MA_N, _emp_pct  # noqa: E402

COST_SIDE = 0.0015  # 个股单边千1.5（含佣金、卖出印花税与滑点简化）


def cs_z(df):
    return df.sub(df.mean(axis=1), axis=0).div(df.std(axis=1).replace(0, np.nan), axis=0)


def cs_rank_z(df):
    r = df.rank(axis=1, pct=True)
    return cs_z(r)


def neut_size(fac, lmv):
    """逐行（日期截面）对 lmv 一元线性回归取残差"""
    y = fac.where(fac.notna() & lmv.notna())
    x = lmv.where(y.notna())
    xm = x.mean(axis=1)
    ym = y.mean(axis=1)
    cov = x.sub(xm, axis=0).mul(y.sub(ym, axis=0)).mean(axis=1)
    var = x.sub(xm, axis=0).pow(2).mean(axis=1).replace(0, np.nan)
    b = cov / var
    return y.sub(ym, axis=0).sub(x.sub(xm, axis=0).mul(b, axis=0))


def roll_corr(x, y, w=20):
    mx, my = x.rolling(w, min_periods=w).mean(), y.rolling(w, min_periods=w).mean()
    cov = x.mul(y).rolling(w, min_periods=w).mean() - mx.mul(my)
    vx = x.pow(2).rolling(w, min_periods=w).mean() - mx.pow(2)
    vy = y.pow(2).rolling(w, min_periods=w).mean() - my.pow(2)
    return cov / np.sqrt(vx.clip(lower=0) * vy.clip(lower=0)).replace(0, np.nan)


def m_ret_stats(r):
    r = r.dropna()
    if len(r) == 0:
        return dict(cagr=np.nan, vol=np.nan, ir=np.nan, win=np.nan, mdd=np.nan, n=0)
    nav = (1 + r).cumprod()
    yrs = len(r) / 12.0
    mdd = (nav / nav.cummax() - 1).min()
    return dict(cagr=(nav.iloc[-1] ** (1 / yrs) - 1) * 100, vol=r.std() * np.sqrt(12) * 100,
                ir=r.mean() / r.std() * np.sqrt(12) if r.std() > 0 else 0,
                win=(r > 0).mean() * 100, mdd=mdd * 100, n=len(r))


def eval_factor_m(name, fac_d, U_me, lmv_me, r_open_mat, bench_r, turn_prev_w, ex_mask_dates=None):
    # fac_d 已为月末信号日的截面因子值（低值好，已调整方向统一为「值越小越好」）；仅算有效样本
    f = fac_d.loc[U_me.index].where(U_me)
    ic_list, rank_ic_list = [], []
    r_top_list, r_bot_list, r_top10_list = [], [], []
    prev_w_top = None
    turns = []
    cols = r_open_mat.columns
    for i, dt in enumerate(f.index):
        row = f.loc[dt].dropna()
        fwd = r_open_mat.iloc[i]
        common = row.index.intersection(fwd.dropna().index)
        if len(common) < 100:
            r_top_list.append(np.nan); r_bot_list.append(np.nan); r_top10_list.append(np.nan)
            ic_list.append(np.nan); rank_ic_list.append(np.nan)
            turns.append(0.0)
            prev_w_top = None
            continue
        rv = row.loc[common]
        fv = fwd.loc[common]
        ic_list.append(rv.corr(fv))
        rank_ic_list.append(rv.rank().corr(fv.rank()))
        k10 = max(1, int(len(rv) * 0.10))
        g1 = rv.sort_values().index[:k10]
        g10 = rv.sort_values().index[-k10:]
        w_top = pd.Series(1.0 / k10, index=g1)
        if prev_w_top is not None:
            union = prev_w_top.index.union(w_top.index)
            turn = (w_top.reindex(union).fillna(0.0) - prev_w_top.reindex(union).fillna(0.0)).abs().sum() / 2.0
        else:
            turn = 1.0
        turns.append(turn)
        prev_w_top = w_top
        r_top_list.append(float((w_top * fv.loc[g1]).sum()))
        r_bot_list.append(float(fv.loc[g10].mean()))
        top10_idx = rv.sort_values().index[:10]
        r_top10_list.append(float(fv.loc[top10_idx].mean()))

    s_idx = f.index
    dfm = pd.DataFrame(index=s_idx)
    dfm["ic"] = ic_list
    dfm["ric"] = rank_ic_list
    dfm["top_gross"] = r_top_list
    dfm["bot_gross"] = r_bot_list
    dfm["top10_gross"] = r_top10_list
    dfm["turn"] = turns
    dfm["bench"] = bench_r.values
    dfm = dfm.dropna(subset=["top_gross", "bench"])
    dfm["ls_gross"] = dfm["top_gross"] - dfm["bot_gross"]
    dfm["top_net"] = dfm["top_gross"] - dfm["turn"] * COST_SIDE * 2
    dfm["top_ex_gross"] = dfm["top_gross"] - dfm["bench"]
    dfm["top_ex_net"] = dfm["top_net"] - dfm["bench"]

    def summarize(sub):
        ic_m = sub["ic"].mean()
        ric_m = sub["ric"].mean()
        ricir = sub["ric"].mean() / sub["ric"].std() * np.sqrt(12) if sub["ric"].std() > 0 else 0
        ls = m_ret_stats(sub["ls_gross"])
        ex_g = m_ret_stats(sub["top_ex_gross"])
        ex_n = m_ret_stats(sub["top_ex_net"])
        t10 = m_ret_stats(sub["top10_gross"])
        t10_ex = m_ret_stats(sub["top10_gross"] - sub["bench"])
        return dict(months=int(len(sub)), ric=round(ric_m * 100, 2), ricir=round(ricir, 2),
                    ls_cagr=round(ls["cagr"], 2), ls_ir=round(ls["ir"], 2), ls_mdd=round(ls["mdd"], 1),
                    ex_g=round(ex_g["cagr"], 2), ex_g_ir=round(ex_g["ir"], 2), ex_g_mdd=round(ex_g["mdd"], 1),
                    ex_n=round(ex_n["cagr"], 2), ex_n_ir=round(ex_n["ir"], 2),
                    t10_cagr=round(t10["cagr"], 1), t10_ex=round(t10_ex["cagr"], 1), t10_mdd=round(t10["mdd"], 1),
                    turn=round(float(sub["turn"].mean()), 2))

    full = summarize(dfm)
    recent = summarize(dfm[dfm.index >= pd.Timestamp("2024-01-01")])
    return full, recent, dfm


def main():
    t0 = time.time()
    sb = pd.read_csv(STOCK_BASIC_CSV)
    bad_names = set(sb[sb["name"].astype(str).str.contains("ST|退", regex=True)]["ts_code"])
    ind_map = dict(zip(sb["ts_code"], sb["industry"]))

    tbl = pq.read_table(PANEL_PARQUET, columns=["date", "ticker", "open", "high", "low", "close", "total_mv", "turnover_rate"])
    df = tbl.to_pandas()
    del tbl
    df = df[~df["ticker"].str.endswith(".BJ")]
    df["date"] = pd.to_datetime(df["date"])
    dates = pd.DatetimeIndex(sorted(df["date"].unique()))
    print("交易日数", len(dates), dates[0].date(), "→", dates[-1].date(), flush=True)

    mats = {}
    for col in ["open", "high", "low", "close", "total_mv", "turnover_rate"]:
        mats[col] = df.pivot(index="date", columns="ticker", values=col).reindex(dates).astype(np.float64)
    del df
    O, H, L, C = mats["open"], mats["high"], mats["low"], mats["close"]
    MV, T = mats["total_mv"], mats["turnover_rate"]
    keep_cols = [c for c in C.columns if c not in bad_names]
    O, H, L, C, MV, T = (m[keep_cols] for m in (O, H, L, C, MV, T))

    # 月末日期与执行开盘日
    _m = pd.Series(dates, index=dates).resample("ME").last().dropna()
    me = pd.DatetimeIndex(sorted(set(pd.Timestamp(v) for v in _m.values)))
    me = me[me <= dates[-1]]
    # 每个信号月末对应的下一交易日索引
    pos_in_dates = dates[dates.get_indexer(me) + 1] if dates.get_indexer(me)[-1] + 1 < len(dates) else dates[dates.get_indexer(me)[:-1] + 1]
    valid_me = me[dates.get_indexer(me) + 1 < len(dates)]
    entry_dates = dates[dates.get_indexer(valid_me) + 1]
    # 完整持有期：entry_dates[i] → entry_dates[i+1]
    n_per = len(valid_me) - 1
    sig_dates = valid_me[:n_per]
    entry_dates = entry_dates[:n_per + 1]
    O_val = O.ffill(limit=15)
    P_in = O_val.reindex(entry_dates)
    r_open_full = P_in.iloc[1:].values / P_in.iloc[:-1].values - 1.0
    r_open_mat = pd.DataFrame(r_open_full, index=sig_dates, columns=C.columns)
    bar_n = C.notna().cumsum()
    U = (bar_n >= 60) & T.gt(0) & C.notna()
    U_me = U.loc[sig_dates]

    lmv = np.log(MV.where(MV > 0))
    lmv_me = lmv.loc[sig_dates]

    print("开始计算日度滚动因子...", round(time.time() - t0, 1), "s", flush=True)
    # 换手率族（负向：越小越好）
    Turn20 = T.rolling(20, min_periods=20).mean()
    STR = T.rolling(20, min_periods=20).std()
    dT = (T / T.shift(1) - 1.0).replace([np.inf, -np.inf], np.nan).clip(-1, 10)
    GTR = dT.rolling(20, min_periods=20).std()
    # GTR 缩尾后避免极端复牌噪声
    facs_raw = {
        "Turn20": neut_size(Turn20, lmv).loc[sig_dates],
        "STR": neut_size(STR, lmv).loc[sig_dates],
        "GTR": neut_size(GTR, lmv).loc[sig_dates],
    }
    # STR_Turbo：STR 与 GTR 市值中性化后标准化、减最小值归一后等权相加
    s_str = cs_z(facs_raw["STR"])
    s_gtr = cs_z(facs_raw["GTR"])
    str_pos = s_str.sub(s_str.min(axis=1), axis=0)
    gtr_pos = s_gtr.sub(s_gtr.min(axis=1), axis=0)
    STR_Turbo = cs_z(str_pos.div(str_pos.sum(axis=1).replace(0, np.nan), axis=0)
                     + gtr_pos.div(gtr_pos.sum(axis=1).replace(0, np.nan), axis=0))
    facs_raw["STR_Turbo"] = STR_Turbo

    # KPLUS 族（负向：越小越好）
    C_prev = C.shift(1)
    PLUS = (2 * C - H - L) / C_prev
    NRet = (O - C_prev) / C_prev
    DRet = (C - O) / C_prev
    PLUS20_d = PLUS.rolling(20, min_periods=20).mean()
    KPLUS_d = (PLUS - NRet).rolling(20, min_periods=20).mean()
    DRet20_d = DRet.rolling(20, min_periods=20).mean()
    Ret20_d = (C / C_prev - 1.0).rolling(20, min_periods=20).mean()
    facs_raw["PLUS20"] = neut_size(PLUS20_d, lmv).loc[sig_dates]
    facs_raw["KPLUS"] = neut_size(KPLUS_d, lmv).loc[sig_dates]
    facs_raw["DRet20"] = neut_size(DRet20_d, lmv).loc[sig_dates]
    Ret20_me = neut_size(Ret20_d, lmv).loc[sig_dates]
    # KPLUS 正交 Ret20（在市值中性化之后再对 Ret20 截面回归取残差）
    k_z = cs_z(facs_raw["KPLUS"])
    r_z = cs_z(Ret20_me)
    facs_raw["KPLUS_deRet20"] = k_z.sub(r_z.mul((k_z * r_z).mean(axis=1) / (r_z * r_z).mean(axis=1), axis=0))

    # UBL：蜡烛上_std（M=5 标准化后20日std）+ 威廉下_mean（M=5 标准化后20日均值），各自市值中性化 zscore 相加
    candle_u = (H - np.maximum(O, C)).clip(lower=0)
    will_low = (C - L).clip(lower=0)
    cu_std20 = (candle_u / candle_u.rolling(5, min_periods=5).mean()).rolling(20, min_periods=20).std()
    wl_mean20 = (will_low / will_low.rolling(5, min_periods=5).mean()).rolling(20, min_periods=20).mean()
    UBL = cs_z(neut_size(cu_std20, lmv).loc[sig_dates]) + cs_z(neut_size(wl_mean20, lmv).loc[sig_dates])
    facs_raw["UBL"] = UBL

    # TPS：日频截面双向回归残差（Turn 对 PLUS，PLUS 对 Turn），20 日均值，标准化非负相乘（负向因子）
    T_cs_z = cs_z(T)
    P_cs_z = cs_z(PLUS)
    beta_tp = (T_cs_z * P_cs_z).mean(axis=1) / P_cs_z.pow(2).mean(axis=1).replace(0, np.nan)
    beta_pt = (T_cs_z * P_cs_z).mean(axis=1) / T_cs_z.pow(2).mean(axis=1).replace(0, np.nan)
    Turn_dePLUS = T_cs_z.sub(P_cs_z.mul(beta_tp, axis=0))
    PLUS_deTurn = P_cs_z.sub(T_cs_z.mul(beta_pt, axis=0))
    a = cs_z(Turn_dePLUS.rolling(20, min_periods=20).mean().loc[sig_dates])
    b = cs_z(PLUS_deTurn.rolling(20, min_periods=20).mean().loc[sig_dates])
    a_pos = a.sub(a.min(axis=1), axis=0)
    b_pos = b.sub(b.min(axis=1), axis=0)
    TPS_raw = a_pos.div(a_pos.sum(axis=1).replace(0, np.nan), axis=0).mul(b_pos.div(b_pos.sum(axis=1).replace(0, np.nan), axis=0))
    facs_raw["TPS"] = neut_size(TPS_raw, lmv).loc[sig_dates] if TPS_raw.index.equals(sig_dates) else TPS_raw

    # RPV（日内换手近似全天换手率）：RPV = z(CCOIV) - z(COV)，负向（RPV 小= CCOIV 低、COV 高 → 多头）
    intra_ret = (C - O) / C_prev
    night_ret = (O - C_prev) / C_prev
    CCOIV = roll_corr(intra_ret, T, 20)
    COV = roll_corr(night_ret, T.shift(1), 20)
    RPV_d = cs_z(CCOIV) - cs_z(COV)
    facs_raw["RPV"] = neut_size(RPV_d, lmv).loc[sig_dates]

    # 基准：各月可投资全 A 等权月收益
    bench_r = pd.Series([float(r_open_mat.loc[dt].dropna().mean()) for dt in sig_dates], index=sig_dates)

    print("个股因子回测结果（低因子值=多头；未扣费多空、扣费前/后纯多头超额、Top10只）：", round(time.time() - t0, 1), "s", flush=True)
    summary_rows = []
    corr_store = {}
    for name, f_me in facs_raw.items():
        full, recent, dfm = eval_factor_m(name, f_me, U_me, lmv_me, r_open_mat, bench_r, None)
        summary_rows.append((name, "2016~2026全段", full))
        summary_rows.append((name, "2024~2026近段", recent))
        corr_store[name] = f_me
        print("[%s]" % name, flush=True)
        for tag, s in [("全段", full), ("近段24+", recent)]:
            print("  %s: 月数%d RankIC %.2f%% ICIR %.2f | 毛多空 %.1f%%(IR %.2f,回撤%.1f%%) | 纯多头超额毛 %.2f%%(IR %.2f,回撤%.1f%%) 扣费 %.2f%%(IR %.2f) | Top10只年化 %.1f%%(超额 %.1f%%,回撤 %.1f%%) 月单边换手 %.2f" % (
                tag, s["months"], s["ric"], s["ricir"], s["ls_cagr"], s["ls_ir"], s["ls_mdd"],
                s["ex_g"], s["ex_g_ir"], s["ex_g_mdd"], s["ex_n"], s["ex_n_ir"],
                s["t10_cagr"], s["t10_ex"], s["t10_mdd"], s["turn"]), flush=True)

    # 因子间月度截面 Rank 相关均值
    fnames = list(facs_raw.keys())
    corr_mat = pd.DataFrame(np.eye(len(fnames)), index=fnames, columns=fnames)
    for i in range(len(fnames)):
        for j in range(i + 1, len(fnames)):
            fi = facs_raw[fnames[i]].loc[sig_dates].where(U_me)
            fj = facs_raw[fnames[j]].loc[sig_dates].where(U_me)
            rc = fi.corrwith(fj, axis=1, method="spearman").mean()
            corr_mat.iloc[i, j] = corr_mat.iloc[j, i] = round(rc, 2)
    print("\n因子截面 Rank 相关均值矩阵：", flush=True)
    print(corr_mat.to_string(), flush=True)

    # ================= 板块层面迁移检验 =================
    print("\n=== 板块层面：20 主题自身技术因子对未来收益的截面预测力 + 板块策略叠加 ===", flush=True)
    d = load_clean_inputs(update=False)
    cal = d["cal"]
    th_daily = pd.read_parquet(os.path.join(CACHE_DIR, "theme_daily.parquet"))
    th_daily["date"] = pd.to_datetime(th_daily["date"])
    th_dates = pd.DatetimeIndex(sorted(th_daily["date"].unique()))
    # 用聚合的市值加权 O/H/L/C 相对涨跌构造主题 KPLUS 与主题换手率（换手用成分股等权均值）
    tick2theme = dict(zip(sb["ts_code"], sb["industry"].map(industry_to_theme)))
    themes = sorted(set(t for t in tick2theme.values() if t and t != "其他" and t != "nan" and not (isinstance(t, float) and np.isnan(t))))
    # 主题加权平均 O/C_prev - 1 等
    C_prev_d = C.shift(1)
    oh_d = (O / C_prev_d - 1.0)
    hh_d = (H / C_prev_d - 1.0)
    lh_d = (L / C_prev_d - 1.0)
    ch_d = (C / C_prev_d - 1.0)
    w_d = MV.div(MV.sum(axis=1).replace(0, np.nan), axis=0)
    # 按主题分权聚合（循环 20 主题很快）
    or_t, hr_t, lr_t, cr_t, to_t = {}, {}, {}, {}, {}
    for tname in themes:
        cols_t = [c for c, tt in tick2theme.items() if tt == tname and c in O.columns]
        if not cols_t:
            continue
        wt = MV[cols_t].div(MV[cols_t].sum(axis=1).replace(0, np.nan), axis=0)
        or_t[tname] = (oh_d[cols_t] * wt).sum(axis=1)
        hr_t[tname] = (hh_d[cols_t] * wt).sum(axis=1)
        lr_t[tname] = (lh_d[cols_t] * wt).sum(axis=1)
        cr_t[tname] = (ch_d[cols_t] * wt).sum(axis=1)
        to_t[tname] = T[cols_t].mean(axis=1)
    cols_ok = sorted(set(or_t) & set(hr_t))
    or_t, hr_t, lr_t, cr_t = (pd.DataFrame(x)[cols_ok].reindex(cal) for x in (or_t, hr_t, lr_t, cr_t))
    # 对齐 theme_daily 的 theme 名（20 主题名一致）
    ret_t_mv = th_daily.pivot(index="date", columns="theme", values="ret_mv").reindex(cal)[cols_ok]
    to_t = pd.DataFrame(to_t)[cols_ok].reindex(cal)
    kplus_t_d = ((2 * cr_t - hr_t - lr_t) - or_t).rolling(20, min_periods=20).mean()
    str_t_d = to_t.rolling(20, min_periods=20).std()
    gtr_t_d = (to_t / to_t.shift(1) - 1.0).rolling(20, min_periods=20).std()

    # 周频 RankIC（对未来 5 交易日主题收益）
    sub_cal = cal[cal >= "2017-01-06"]
    _wk = pd.Series(sub_cal, index=sub_cal).resample("W-FRI").last().dropna()
    fri = pd.DatetimeIndex(sorted(set(pd.Timestamp(v) for v in _wk.values if pd.Timestamp(v) <= sub_cal[-1]))).intersection(cal)
    fwd5_t = pd.DataFrame(index=cal, columns=cols_ok, dtype=float)
    for i in range(len(cal) - 5):
        fwd5_t.iloc[i] = (1 + ret_t_mv.iloc[i + 1:i + 6]).prod().values - 1.0
    for name, fs in [("主题KPLUS20(负向预期)", -kplus_t_d), ("主题STR20(负向预期)", -str_t_d), ("主题GTR20(负向预期)", -gtr_t_d),
                     ("对照_120日相对动量", ((1 + ret_t_mv).cumprod() / (1 + ret_t_mv).cumprod().shift(120) - 1))]:
        rk_ic = fs.loc[fri].corrwith(fwd5_t.loc[fri], axis=1, method="spearman").dropna()
        ic5_ann = rk_ic.mean() / rk_ic.std() * np.sqrt(52) if rk_ic.std() > 0 else 0
        print("  20主题周频截面 RankIC [%s]：均值 %.4f，年化ICIR %.2f，IC>0占比 %.1f%%（样本 %d 周）" % (
            name, rk_ic.mean(), ic5_ann, (rk_ic > 0).mean() * 100, len(rk_ic)), flush=True)

    # 接入板块策略：将第一层 sig_t 与 技术因子截面分位*100 凸组合（权重 w）
    from eval_ky_gv_style import run_sector_variant as rsv
    from sector_clean_data import load_bond_series
    ret_t_all = th_daily.pivot(index="date", columns="theme", values="ret_mv").reindex(cal).fillna(0.0)
    theme_pool = sorted(set(t for t in ret_t_all.columns if t != "其他" and any(ORIG_MAP.get(g) == t for g in ORIG_MAP)))
    rel_all = (1 + ret_t_all[theme_pool].loc[cal]).cumprod().div(d["hs_ser"], axis=0)
    base_sig_t = (W_LONG * (rel_all / rel_all.shift(120) - 1).rank(axis=1, pct=True)
                  + W_SHORT * (rel_all / rel_all.shift(20) - 1).rank(axis=1, pct=True)) * 100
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
    rs120_a_t, rs20_a_t = rel_all / rel_all.shift(120) - 1, rel_all / rel_all.shift(20) - 1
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
    fri_list = [d for d in fri if d in set(cal)]
    fri_set = set(fri_list)

    def sec_bt(tilt):
        return rsv(d, sub_cal, fri_set, base_sig_t, sig_sub, a_tracks, trk_ok, sig_hk_group, sig_hk_track,
                   rs20_t_disp, rs120_t_disp, d["hyb_ret"], d["hyb_gap"], d["cash_r"], d["fast"],
                   bond_ret, bond_gap, bond_ma_ok, tilt)

    print("  板块策略基线：", sec_bt(None), flush=True)
    # tilt 在 run_sector_variant 中是 row_t = base + tilt，因此用 w/(1-w) 形式换算凸组合：row_new = (1-w)*base + w*tech_rank*100 → tilt = w*(tech_rank*100 - base)
    tech_scores = {
        "KPLUS反向分位": (-kplus_t_d).rank(axis=1, pct=True) * 100,
        "STR量稳分位": (-str_t_d).rank(axis=1, pct=True) * 100,
    }
    for tname, tsc in tech_scores.items():
        tsc = tsc[theme_pool]
        for w in (0.15, 0.3):
            # row_t = base + tilt = (1-w)*base + w*tsc  =>  tilt = w*(tsc - base)
            tilt = (w * (tsc - base_sig_t)).fillna(0.0)
            r = sec_bt(tilt)
            print("  板块策略叠加 %s 权重 w=%.2f：年化 %.2f%% 回撤 %.2f%% 夏普 %.2f 年换手 %.2f" % (
                tname, w, r["cagr"], r["mdd"], r["sharpe"], r["turn"]), flush=True)


if __name__ == "__main__":
    main()
