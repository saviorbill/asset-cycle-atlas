# -*- coding: utf-8 -*-
"""离线评估：华安证券《成长因子的“节气表”：日历效应与动态增强》(2026-12-10) 对指数策略与板块策略的价值。
不改线上策略、不更新数据缓存（load_clean_inputs(update=False)）。

报告本身为个股截面选股因子（Growth = 单季归母/扣非/营业利润同比+预告快报，月末对低基数得分+行业+对数市值回归取残差，
再按月份加 ±z(LowBase)；固定日历 LHN：2/9/11 低基数、1/6 高基数、其余中性）。本地无归母净利润绝对额与扣非序列，无法 1:1 复现个股因子；
本脚本检验其核心可迁移假设——「2/9/11 成长弱、1/6 成长/高基数强」能否映射到风格指数、大类资产策略、板块轮动策略。
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import build_alloc as ba  # noqa: E402
from config import CACHE_DIR, APP_DATA, INDEX_CSV, PANEL_PARQUET  # noqa: E402
from sector_clean_data import load_clean_inputs, ORIG_MAP, HK_GROUPS, load_bond_series, load_fed_signal  # noqa: E402
from build_sector_strat import W_LONG, W_SHORT, SUB_WEIGHTS, MAIN_BUF, BOND_MA_N, GATE_FULL_TH as SEC_GATE_FULL, GATE_HALF_TH as SEC_GATE_HALF, _emp_pct  # noqa: E402
from eval_ky_gv_style import run_sector_variant  # noqa: E402


def monthly_excess_table(r_g, r_v, start="2013-01-01"):
    df = pd.DataFrame({"g": r_g, "v": r_v}).loc[start:].dropna()
    m = (1 + df).resample("ME").prod() - 1
    m["ex"] = (m["g"] - m["v"]) * 100
    m["yr"] = m.index.year
    m["mo"] = m.index.month
    out = []
    for mo in range(1, 13):
        s_all = m[m["mo"] == mo]["ex"]
        s_20 = m[(m["mo"] == mo) & (m["yr"] >= 2020)]["ex"]
        s_pre = m[(m["mo"] == mo) & (m["yr"] < 2020)]["ex"]
        t_stat = s_all.mean() / (s_all.std() / np.sqrt(len(s_all))) if s_all.std() > 0 else 0.0
        out.append(dict(mo=mo, all_m=round(s_all.mean(), 2), t=round(t_stat, 2),
                        pre20=round(s_pre.mean(), 2), post20=round(s_20.mean(), 2),
                        win_post=int((s_20 > 0).sum()), n_post=len(s_20)))
    return pd.DataFrame(out)


def build_alloc_inputs():
    panel = pd.read_parquet(PANEL_PARQUET, columns=["date", "ticker", "close"])
    # build_alloc 内部 PANEL 是透视后的宽表缓存，直接复用其模块常量
    pw_raw = pd.read_parquet(ba.PANEL)
    wd = pw_raw.index
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    px = px[px > 0]
    cols = {c: px[c].resample("W-FRI").last().reindex(wd).ffill() for c in ba.LOCAL_IDX + ["沪深300"]}
    DATA_DIR = ba.DATA_DIR
    etf = pd.read_csv(os.path.join(DATA_DIR, "alt_etf_daily.csv"), usecols=["ts_code", "trade_date", "open", "close", "pct_chg"])
    etf["trade_date"] = pd.to_datetime(etf["trade_date"].astype(str))
    extra_pq = os.path.join(CACHE_DIR, "selected_etf_daily.parquet")
    extra_etf = None
    if os.path.exists(extra_pq):
        extra_etf = pd.read_parquet(extra_pq, columns=["ts_code", "trade_date", "open", "close", "pct_chg"])
        extra_etf["trade_date"] = pd.to_datetime(extra_etf["trade_date"].astype(str))
    for n, code in ba.ALT.items():
        r = ba.load_etf_ret(etf, extra_etf, code, ba.FALLBACK_ALT[n])
        cols[n] = (1 + r.fillna(0)).cumprod().resample("W-FRI").last().reindex(wd).ffill()
    sv = pd.read_csv(os.path.join(APP_DATA, "silver_daily.csv"), parse_dates=["date"]).set_index("date")["close"]
    cols["白银"] = pd.to_numeric(sv, errors="coerce").resample("W-FRI").last().reindex(wd).ffill()
    for n, s in ba.load_style_weekly(wd, etf, extra_etf).items():
        cols[n] = s
    UNIVERSE = ba.EQ + list(ba.ALT) + ["白银"]
    prem_last, prem20 = ba.load_nasdaq_prem(wd)
    pw = pd.DataFrame(cols)
    ret = pw.pct_change()
    rps = pw[UNIVERSE].pct_change(ba.RPS_N).rank(axis=1, pct=True) - 0.5
    dd156 = pw[UNIVERSE] / pw[UNIVERSE].rolling(156, min_periods=52).max() - 1
    vol13 = pw[UNIVERSE].pct_change().rolling(13).std() * np.sqrt(52)
    parts = [ba.cs_z(rps), ba.cs_z(vol13) * -1, ba.cs_z(dd156)]
    tot = cnt = None
    for p in parts:
        tot = p.fillna(0) if tot is None else tot + p.fillna(0)
        cnt = p.notna().astype(int) if cnt is None else cnt + p.notna().astype(int)
    score = tot / cnt.replace(0, np.nan)
    score[cnt < 3] = np.nan
    score = score.where(score.notna().sum(axis=1) >= 5)
    qdii_blocked = (prem20.shift(1) > ba.QDII_PREM_TH).reindex(wd).fillna(False)
    score.loc[qdii_blocked, "纳指ETF"] = np.nan
    ov_w, in_w = ba.build_open_weekly_returns(wd, etf, extra_etf, UNIVERSE, ba.CASH_CODE, ret)
    gate = pd.read_parquet(os.path.join(CACHE_DIR, "fast_hs300.parquet"))["fast"].reindex(wd)
    return dict(wd=wd, score=score, ov_w=ov_w, in_w=in_w, gate=gate, UNIVERSE=UNIVERSE)


def run_alloc(score, ctx):
    wd, UNIVERSE = ctx["wd"], ctx["UNIVERSE"]
    TOP_N, BUFFER = 2, 4
    rank = score.rank(axis=1, ascending=False)
    holds_list, cur_holds = [], []
    for d in score.index:
        avail = rank.loc[d].dropna()
        if len(avail) >= 1:
            cur_holds = [c for c in cur_holds if c in avail.index and avail[c] <= BUFFER]
            for c in avail.sort_values().index:
                if len(cur_holds) >= TOP_N:
                    break
                if c not in cur_holds:
                    cur_holds.append(c)
        holds_list.append(list(cur_holds))
    hold = pd.DataFrame(0.0, index=score.index, columns=UNIVERSE)
    for d, hs in zip(score.index, holds_list):
        for c in hs:
            hold.loc[d, c] = 1.0
    w = hold.div(hold.sum(axis=1).replace(0, np.nan), axis=0)
    ov_w, in_w, gate = ctx["ov_w"], ctx["in_w"], ctx["gate"]

    def open_exec_port(w_target):
        new_w = w_target.shift(1).reindex(wd).fillna(0.0)
        old_w = w_target.shift(2).reindex(wd).fillna(0.0)
        new_cash = (1 - new_w.sum(axis=1)).clip(lower=0)
        return (old_w * ov_w[UNIVERSE]).sum(axis=1) + (new_w * in_w[UNIVERSE]).sum(axis=1) + new_cash * in_w["现金"], new_w

    port, _ = open_exec_port(w)
    start = max(port.dropna().index[0], port.dropna().index[-1] - pd.Timedelta(days=365 * 10))
    w_gated = w.copy()
    gvec = pd.Series(np.where(gate >= ba.GATE_FULL_TH, 1.0, np.where(gate >= ba.GATE_HALF_TH, ba.GATE_HALF_MULT, 0.0)), index=wd)
    w_gated[ba.EQ] = w[ba.EQ].mul(gvec, axis=0)
    port_g_raw, new_w_g = open_exec_port(w_gated)
    to_g = (new_w_g - new_w_g.shift(1)).abs().sum(axis=1) / 2
    pg = (port_g_raw - to_g * ba.COST * 2).dropna()
    pg = pg[pg.index >= start]
    st = ba.perf(pg)
    st["turn"] = round(float(to_g[pg.index].mean() * 52), 1)
    return st


def main():
    st_df = pd.read_parquet(os.path.join(CACHE_DIR, "style_indices_daily.parquet"))
    p = st_df.pivot(index="trade_date", columns="ts_code", values="close")
    p.index = pd.to_datetime(p.index.astype(str))
    p = p.sort_index()
    r = p.pct_change()

    print("=== 1. 风格/指数层面的日历超额检验（成长 − 对照，单位：月均 %） ===")
    for label, g_col, v_col in [
        ("国证成长−国证价值", "399372.SZ", "399371.SZ"),
        ("创成长−红利低波", "399296.SZ", "H30269.CSI"),
    ]:
        t = monthly_excess_table(r[g_col], r[v_col], "2013-01-01")
        print("\n[%s]（2013-01 起）月份: 全样本均值(t值) / 2020前 / 2020后(正超额年数)" % label)
        for _, x in t.iterrows():
            mark = " <== 报告弱势月" if x["mo"] in (2, 9, 11) else (" <== 报告强势月" if x["mo"] in (1, 6) else "")
            print("  %2d月: %+.2f%% (t=%+.2f) | 2020前 %+.2f%% | 2020后 %+.2f%% (%d/%d)%s" % (
                x["mo"], x["all_m"], x["t"], x["pre20"], x["post20"], x["win_post"], x["n_post"], mark))

    # 报告 LHN 直接用于 创成长 vs 红利低波 二选一（低基数月→红利低波，高基数月→创成长，其余月 50/50）
    cal_d = p.index
    df_pair = pd.DataFrame({"g": r["399296.SZ"], "v": r["H30269.CSI"]}).loc["2016-01-01":].dropna()
    # 月末信号、下月首个交易日起生效（滞后1日，双边万五）
    m_sig = pd.Series(index=pd.date_range("2016-01-01", df_pair.index[-1], freq="ME"), dtype=float)
    for m_end in m_sig.index:
        m = m_end.month
        m_sig.loc[m_end] = 0.0 if m in (2, 9, 11) else (1.0 if m in (1, 6) else 0.5)
    w_g = m_sig.reindex(df_pair.index, method="ffill").shift(1).fillna(0.5)
    r_pair = w_g * df_pair["g"] + (1 - w_g) * df_pair["v"]
    turn = w_g.diff().abs().fillna(0)
    r_pair_net = r_pair - turn * 0.0005 * 2
    r_5050 = 0.5 * df_pair["g"] + 0.5 * df_pair["v"]
    # 对照：20日风格动量二选一
    rel = (1 + df_pair["g"]).cumprod() / (1 + df_pair["v"]).cumprod()
    sig_mom = (rel / rel.shift(20) - 1 > 0).astype(float)
    mom_w = sig_mom.reindex(df_pair.index).ffill().shift(1).fillna(0.5)
    r_mom = (mom_w * df_pair["g"] + (1 - mom_w) * df_pair["v"]) - mom_w.diff().abs().fillna(0) * 0.001
    for name, rr in [("LHN固定日历映射(2/9/11红利,1/6创成长,其余50/50)", r_pair_net), ("20日风格动量二选一", r_mom), ("50/50持有", r_5050)]:
        nav = (1 + rr).cumprod()
        yrs = len(rr) / 244
        mdd = (nav / nav.cummax() - 1).min()
        print("  创成长vs红利低波 [%s] 年化 %.2f%%, 最大回撤 %.2f%%" % (name, (nav.iloc[-1] ** (1 / yrs) - 1) * 100, mdd * 100))

    # === 2. 指数策略（大类资产轮动 Top2） ===
    print("\n=== 2. 指数策略：日历加减分对 创成长/创业板指（或全部A股风格）得分的影响 ===")
    ctx = build_alloc_inputs()
    base_s = ctx["score"]
    b_st = run_alloc(base_s, ctx)
    print("基线（应复现 16.0% / -10.2% / 1.33）：", b_st)
    GROWTH_A = ["创成长", "创业板指"]
    for label, targets in [("仅成长风格(创成长/创业板)", GROWTH_A), ("全部4个A股风格", list(ba.EQ))]:
        # 下周四执行周所属月份：用信号周周五往后7天所在月份近似持有月（无未来函数，只用日历）
        m_sig = (ctx["wd"] + pd.Timedelta(days=4)).month
        for K in (0.25, 0.5):
            sc2 = base_s.copy()
            for col in targets:
                adj = pd.Series(np.where(m_sig.isin([2, 9, 11]), -K, np.where(m_sig.isin([1, 6]), K, 0.0)), index=ctx["wd"])
                sc2[col] = sc2[col] + adj
            st2 = run_alloc(sc2, ctx)
            print("  %-26s K=%.2f：年化 %.1f%% 回撤 %.1f%% 夏普 %.2f 换手 %s" % (
                label, K, st2["cagr"], st2["mdd"], st2["sharpe"], st2["turn"]))
    # 另一种口径：仅在 2/9/11 对成长风格减分，其余月份不动（保护报告强势月不误伤）
    m_sig = (ctx["wd"] + pd.Timedelta(days=4)).month
    for K in (0.25, 0.5):
        sc2 = base_s.copy()
        for col in GROWTH_A:
            sc2[col] = sc2[col] + pd.Series(np.where(m_sig.isin([2, 9, 11]), -K, 0.0), index=ctx["wd"])
        st2 = run_alloc(sc2, ctx)
        print("  仅2/9/11减成长分           K=%.2f：年化 %.1f%% 回撤 %.1f%% 夏普 %.2f 换手 %s" % (
            K, st2["cagr"], st2["mdd"], st2["sharpe"], st2["turn"]))

    # === 3. 板块策略 ===
    print("\n=== 3. 板块策略：日历加减分对第一层主题得分的影响 ===")
    d = load_clean_inputs(update=False)
    cal = d["cal"]
    sub_cal = cal[cal >= "2017-01-06"]
    _wk = pd.Series(sub_cal, index=sub_cal).resample("W-FRI").last().dropna()
    fri = [pd.Timestamp(v) for k, v in _wk.items() if k <= sub_cal[-1]]
    fri_set = set(fri)
    th = pd.read_parquet(os.path.join(CACHE_DIR, "theme_daily.parquet"))
    th["date"] = pd.to_datetime(th["date"])
    ret_t_all = th.pivot(index="date", columns="theme", values="ret_mv").reindex(cal).fillna(0.0)
    theme_pool = sorted(set(t for t in ret_t_all.columns if t != "其他" and any(ORIG_MAP.get(g) == t for g in ORIG_MAP)))
    ret_t0 = ret_t_all[theme_pool]
    rel_all = (1 + ret_t0.loc[cal]).cumprod().div(d["hs_ser"], axis=0)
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
    hyb_ret, hyb_gap, cash_r, fast = d["hyb_ret"], d["hyb_gap"], d["cash_r"], d["fast"]

    def sector_run(tilt=None):
        return run_sector_variant(d, sub_cal, fri_set, base_sig_t, sig_sub, a_tracks, trk_ok, sig_hk_group, sig_hk_track,
                                  rs20_t_disp, rs120_t_disp, hyb_ret, hyb_gap, cash_r, fast,
                                  bond_ret, bond_gap, bond_ma_ok, tilt)

    print("基线（应复现 34.65% / -21.81%）：", sector_run(None))
    # 下周五信号持有期主要是下一自然月：用周五后第4天所在月近似持有月（已知日历，无未来函数）
    next_m = pd.Series((pd.DatetimeIndex(fri) + pd.Timedelta(days=4)).month, index=pd.DatetimeIndex(fri))
    m_hold_daily = next_m.reindex(cal, method="ffill")
    for label, tlist in [("3个核心成长主题(半导体/计算机/新能源)", ["半导体电子", "计算机软件", "新能源设备"]),
                         ("泛成长6主题(+机械/医药/汽车)", ["半导体电子", "计算机软件", "新能源设备", "机械装备", "医药生物", "汽车"])]:
        for K in (3, 6):
            adj = pd.Series(np.where(m_hold_daily.isin([2, 9, 11]), -K, np.where(m_hold_daily.isin([1, 6]), K, 0.0)), index=cal)
            tilt = pd.DataFrame({t: adj for t in tlist}, index=cal)
            r = sector_run(tilt)
            print("  %-32s K=%d分：年化 %.2f%% 回撤 %.2f%% 夏普 %.2f 年换手 %.2f" % (
                label, K, r["cagr"], r["mdd"], r["sharpe"], r["turn"]))


if __name__ == "__main__":
    main()
