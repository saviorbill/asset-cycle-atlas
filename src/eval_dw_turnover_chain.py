# -*- coding: utf-8 -*-
"""离线复现评估：东吴换手率演化链 STR / STR_deVol / STR_deTurn / GTR / SCR / UTR1.0 / UTR2.0（及 TPS 对照）。
不改线上策略、不更新缓存。
信号：月末收盘计算因子（市值中性化），次月首个交易日开盘买入持有至下月调仓日开盘；单边成本千1.5（双边千3）另列。
区间分段：A 报告重叠期 ~2021-04，B 样本外 2021-05~2023-12，C 近段 2024-01 起。
"""
import os
import sys
import time

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import PANEL_PARQUET, STOCK_BASIC_CSV, INDEX_CSV  # noqa: E402
from eval_dw_tech_factors import cs_z, neut_size, m_ret_stats  # noqa: E402

COST_SIDE = 0.0015


def seg_stats(sub):
    ric = sub["ric"]
    ricir = ric.mean() / ric.std() * np.sqrt(12) if ric.std() > 0 else 0
    ls = m_ret_stats(sub["ls_gross"])
    ex_g = m_ret_stats(sub["top_gross"] - sub["bench"])
    ex_n = m_ret_stats(sub["top_net"] - sub["bench"])
    ex_300 = m_ret_stats(sub["top_gross"] - sub["hs300_r"])
    t10 = m_ret_stats(sub["top10_gross"])
    t10_ex = m_ret_stats(sub["top10_gross"] - sub["bench"])
    return dict(n=len(sub), ric=ric.mean() * 100, ricir=ricir,
                ls_cagr=ls["cagr"], ls_ir=ls["ir"], ls_mdd=ls["mdd"],
                ex_g=ex_g["cagr"], ex_g_ir=ex_g["ir"], ex_g_mdd=ex_g["mdd"],
                ex_n=ex_n["cagr"], ex_n_ir=ex_n["ir"], ex300_g=ex_300["cagr"],
                t10_cagr=t10["cagr"], t10_ex=t10_ex["cagr"], t10_mdd=t10["mdd"],
                turn=float(sub["turn"].mean()))


def run_factor(f_me, U_me, r_open_mat, bench_r, hs300_r):
    f = f_me.where(U_me)
    rows = []
    prev_w = None
    for i, dt in enumerate(f.index):
        row = f.loc[dt].dropna()
        fwd = r_open_mat.iloc[i]
        common = row.index.intersection(fwd.dropna().index)
        if len(common) < 100:
            continue
        rv, fv = row.loc[common], fwd.loc[common]
        k10 = max(1, int(len(rv) * 0.10))
        g1 = rv.sort_values().index[:k10]
        g10 = rv.sort_values().index[-k10:]
        w_top = pd.Series(1.0 / k10, index=g1)
        if prev_w is not None:
            u = prev_w.index.union(w_top.index)
            turn = (w_top.reindex(u).fillna(0.0) - prev_w.reindex(u).fillna(0.0)).abs().sum() / 2.0
        else:
            turn = 1.0
        prev_w = w_top
        top10_idx = rv.sort_values().index[:10]
        rows.append(dict(dt=dt, ric=rv.rank().corr(fv.rank()),
                         top_gross=float((w_top * fv.loc[g1]).sum()),
                         bot_gross=float(fv.loc[g10].mean()),
                         top10_gross=float(fv.loc[top10_idx].mean()),
                         turn=turn, bench=float(bench_r.loc[dt]), hs300_r=float(hs300_r.loc[dt])))
    dfm = pd.DataFrame(rows).set_index("dt")
    dfm["ls_gross"] = dfm["top_gross"] - dfm["bot_gross"]
    dfm["top_net"] = dfm["top_gross"] - dfm["turn"] * COST_SIDE * 2
    segs = {
        "A重叠(~21.4)": dfm[dfm.index <= "2021-04-30"],
        "B样本外21.5-23": dfm[(dfm.index >= "2021-05-01") & (dfm.index <= "2023-12-31")],
        "C近段24+": dfm[dfm.index >= "2024-01-01"],
        "全段": dfm,
    }
    return {k: seg_stats(v.dropna(subset=["top_gross"])) for k, v in segs.items()}, dfm


def main():
    t0 = time.time()
    sb = pd.read_csv(STOCK_BASIC_CSV)
    bad_names = set(sb[sb["name"].astype(str).str.contains("ST|退", regex=True)]["ts_code"])
    tbl = pq.read_table(PANEL_PARQUET, columns=["date", "ticker", "open", "close", "total_mv", "turnover_rate"])
    df = tbl.to_pandas()
    del tbl
    df = df[~df["ticker"].str.endswith(".BJ")]
    df["date"] = pd.to_datetime(df["date"])
    dates = pd.DatetimeIndex(sorted(df["date"].unique()))
    O = df.pivot(index="date", columns="ticker", values="open").reindex(dates).astype(np.float64)
    C = df.pivot(index="date", columns="ticker", values="close").reindex(dates).astype(np.float64)
    MV = df.pivot(index="date", columns="ticker", values="total_mv").reindex(dates).astype(np.float64)
    T = df.pivot(index="date", columns="ticker", values="turnover_rate").reindex(dates).astype(np.float64)
    del df
    keep_cols = [c for c in C.columns if c not in bad_names]
    O, C, MV, T = (m[keep_cols] for m in (O, C, MV, T))

    _m = pd.Series(dates, index=dates).resample("ME").last().dropna()
    me = pd.DatetimeIndex(sorted(set(pd.Timestamp(v) for v in _m.values)))
    valid_me = me[dates.get_indexer(me) + 1 < len(dates)]
    entry_dates_all = dates[dates.get_indexer(valid_me) + 1]
    n_per = len(valid_me) - 1
    sig_dates = valid_me[:n_per]
    entry_dates = entry_dates_all[:n_per + 1]
    O_val = O.ffill(limit=15)
    P_in = O_val.reindex(entry_dates)
    r_open_mat = pd.DataFrame(P_in.iloc[1:].values / P_in.iloc[:-1].values - 1.0, index=sig_dates, columns=C.columns)
    bar_n = C.notna().cumsum()
    U_me = ((bar_n >= 60) & T.gt(0) & C.notna()).loc[sig_dates]
    lmv = np.log(MV.where(MV > 0))
    lmv_me = lmv.loc[sig_dates]
    bench_r = pd.Series([float(r_open_mat.loc[dt].dropna().mean()) for dt in sig_dates], index=sig_dates)

    px_idx = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")["沪深300"]
    hs_o = px_idx.reindex(entry_dates).ffill()
    hs300_r = pd.Series(hs_o.iloc[1:].values / hs_o.iloc[:-1].values - 1.0, index=sig_dates)

    Turn20_d = T.rolling(20, min_periods=20).mean()
    STR_d = T.rolling(20, min_periods=20).std()
    Vol20_d = (C / C.shift(1) - 1.0).rolling(20, min_periods=20).std()
    dT = (T / T.shift(1) - 1.0).replace([np.inf, -np.inf], np.nan).clip(-1, 10)
    GTR_d = dT.rolling(20, min_periods=20).std()
    # SCR：20日换手率 std / 40日换手率 std − 1（与 10月更新口径一致）
    SCR_d = STR_d / T.rolling(40, min_periods=40).std() - 1.0

    Turn20_me = neut_size(Turn20_d, lmv).loc[sig_dates]
    STR_me = neut_size(STR_d, lmv).loc[sig_dates]

    # STR_deVol20 / STR_deTurn20（在市值中性化后的因子上截面正交取残差）
    v_me = cs_z(neut_size(Vol20_d, lmv).loc[sig_dates])
    s_me = cs_z(STR_me)
    t_me = cs_z(Turn20_me)
    STR_deVol = s_me.sub(v_me.mul((s_me * v_me).mean(axis=1) / (v_me * v_me).mean(axis=1), axis=0))
    STR_deTurn = s_me.sub(t_me.mul((s_me * t_me).mean(axis=1) / (t_me * t_me).mean(axis=1), axis=0))

    # UTR1.0 分段秩优加
    UTR1_list = []
    for dt in sig_dates:
        s_row = STR_me.loc[dt]
        t_row = Turn20_me.loc[dt]
        valid = s_row.dropna().index.intersection(t_row.dropna().index)
        sv = s_row.loc[valid]
        tv = t_row.loc[valid]
        n = len(sv)
        if n < 100:
            UTR1_list.append(pd.Series(np.nan, index=C.columns))
            continue
        rk_s = sv.rank(ascending=True, method="first")  # 1..n 得分1
        half = n // 2
        low_half = rk_s <= half
        out_v = pd.Series(np.nan, index=valid)
        out_v.loc[low_half] = rk_s.loc[low_half] + tv.loc[low_half].rank(ascending=False, method="first")
        out_v.loc[~low_half] = rk_s.loc[~low_half] + tv.loc[~low_half].rank(ascending=True, method="first")
        UTR1_list.append(out_v.reindex(C.columns))
    UTR1_me = pd.DataFrame(UTR1_list, index=sig_dates, columns=C.columns)

    # UTR2.0：STR_z + softsign(STR_z) * Turn20_z
    UTR2_me = s_me + (s_me / (1.0 + s_me.abs())) * t_me
    UTR_lin_me = s_me + t_me  # 简单线性相加对照

    # TPS 对照（影线差双向回归残差，非负相乘）
    facs = {
        "Turn20(量小)": Turn20_me,
        "STR(量稳)": STR_me,
        "STR_deTurn(正交量小)": STR_deTurn,
        "STR_deVol(正交波动率)": STR_deVol,
        "GTR(变化率std)": neut_size(GTR_d, lmv).loc[sig_dates],
        "SCR(波动率变化率)": neut_size(SCR_d, lmv).loc[sig_dates],
        "量小+量稳(线性)": UTR_lin_me,
        "UTR1.0(分段秩优加)": UTR1_me,
        "UTR2.0(softsign)": UTR2_me,
    }

    print("因子分段回测（成本：单边千1.5；超额毛=对全A等权；ex300毛=对沪深300）", round(time.time() - t0, 1), "s", flush=True)
    for name, f_me in facs.items():
        segs, dfm = run_factor(f_me, U_me, r_open_mat, bench_r, hs300_r)
        print("\n=== %s ===" % name, flush=True)
        for sname in ("A重叠(~21.4)", "B样本外21.5-23", "C近段24+", "全段"):
            s = segs[sname]
            print("  %-15s n=%3d RankIC %6.2f%% (IR %5.2f) | 毛多空 %5.1f%%(IR %.2f,回撤%.1f%%) | 多头超额毛 %5.2f%%(IR %.2f,回撤%.1f%%) 对300毛 %5.2f%% 扣费后 %5.2f%%(IR %.2f) | Top10只年化 %.1f%%(超额 %.1f%%,回撤 %.1f%%) 换手 %.2f" % (
                sname, s["n"], s["ric"], s["ricir"], s["ls_cagr"], s["ls_ir"], s["ls_mdd"],
                s["ex_g"], s["ex_g_ir"], s["ex_g_mdd"], s["ex300_g"], s["ex_n"], s["ex_n_ir"],
                s["t10_cagr"], s["t10_ex"], s["t10_mdd"], s["turn"]), flush=True)

    # 截面 Rank 相关矩阵（月末）
    fnames = list(facs.keys())
    cm = pd.DataFrame(np.eye(len(fnames)), index=fnames, columns=fnames)
    for i in range(len(fnames)):
        for j in range(i + 1, len(fnames)):
            fi = facs[fnames[i]].where(U_me)
            fj = facs[fnames[j]].where(U_me)
            cm.iloc[i, j] = cm.iloc[j, i] = round(fi.corrwith(fj, axis=1, method="spearman").mean(), 2)
    print("\n月末截面 Rank 相关均值：", flush=True)
    print(cm.to_string(), flush=True)

    # TPS 合成检验：UTR2.0 / SCR 与 TPS 是否互补（低相关下可形成增量）
    # 重算 TPS（与上一轮脚本同口径）
    tbl2 = pq.read_table(PANEL_PARQUET, columns=["date", "ticker", "high", "low"])
    hdf = tbl2.to_pandas()
    hdf = hdf[~hdf["ticker"].str.endswith(".BJ")]
    hdf["date"] = pd.to_datetime(hdf["date"])
    H = hdf.pivot(index="date", columns="ticker", values="high").reindex(dates)[keep_cols].astype(np.float64)
    L = hdf.pivot(index="date", columns="ticker", values="low").reindex(dates)[keep_cols].astype(np.float64)
    PLUS_d = (2 * C - H - L) / C.shift(1)
    Tz, Pz = cs_z(T), cs_z(PLUS_d)
    Turn_dePLUS = Tz.sub(Pz.mul((Tz * Pz).mean(axis=1) / Pz.pow(2).mean(axis=1).replace(0, np.nan), axis=0))
    PLUS_deTurn = Pz.sub(Tz.mul((Tz * Pz).mean(axis=1) / Tz.pow(2).mean(axis=1).replace(0, np.nan), axis=0))
    a = cs_z(Turn_dePLUS.rolling(20, min_periods=20).mean().loc[sig_dates])
    b = cs_z(PLUS_deTurn.rolling(20, min_periods=20).mean().loc[sig_dates])
    ap = a.sub(a.min(axis=1), axis=0)
    bp = b.sub(b.min(axis=1), axis=0)
    TPS_me = neut_size(ap.div(ap.sum(axis=1).replace(0, np.nan), axis=0).mul(bp.div(bp.sum(axis=1).replace(0, np.nan), axis=0)), lmv).loc[sig_dates]
    combos = {
        "TPS(对照最佳)": TPS_me,
        "TPS+UTR2.0等权": cs_z(TPS_me) + cs_z(UTR2_me),
        "TPS+SCR等权": cs_z(TPS_me) + cs_z(neut_size(SCR_d, lmv).loc[sig_dates]),
        "UTR2.0+KPLUS?跳过_改测SCR+STR": cs_z(neut_size(SCR_d, lmv).loc[sig_dates]) + cs_z(STR_me),
    }
    print("\n=== TPS 与本轮换手率改进的组合检验 ===", flush=True)
    for name, f_me in combos.items():
        segs, _ = run_factor(f_me, U_me, r_open_mat, bench_r, hs300_r)
        for sname in ("A重叠(~21.4)", "C近段24+", "全段"):
            s = segs[sname]
            print("  %-28s %-14s 毛多空 %5.1f%% | 多头超额毛 %5.2f%% 扣费 %5.2f%%(IR %.2f,回撤 %.1f%%) 换手 %.2f" % (
                name, sname, s["ls_cagr"], s["ex_g"], s["ex_n"], s["ex_n_ir"], s["ex_g_mdd"], s["turn"]), flush=True)


if __name__ == "__main__":
    main()
