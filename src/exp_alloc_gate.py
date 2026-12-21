# -*- coding: utf-8 -*-
"""离线实验：指数策略闸门对比（沪深300单闸门 / 复合闸门 / 纯均线）与标普500候补替换（不修改线上文件）"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, CACHE_DIR, DATA_DIR, APP_DATA  # noqa: E402
from select_etf import get_etf_code  # noqa: E402
import build_alloc as A  # noqa: E402


def perf_row(name, r):
    st = A.perf(r)
    return dict(方案=name, 年化=st["cagr"], 夏普=st["sharpe"], 回撤=st["mdd"], 波动=st["vol"], 最长水下=st["max_uw"])


def run_top2(score, ret, cols_order):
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
    hold = pd.DataFrame(0.0, index=score.index, columns=cols_order)
    for d, hs in zip(score.index, holds_list):
        for c in hs:
            hold.loc[d, c] = 1.0
    w = hold.div(hold.sum(axis=1).replace(0, np.nan), axis=0)
    return w, w.shift(1), holds_list


def main():
    panel = pd.read_parquet(A.PANEL)
    wd = panel.index
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    px = px[px > 0]
    cols = {c: px[c].resample("W-FRI").last().reindex(wd).ffill() for c in A.LOCAL_IDX + ["沪深300"]}
    etf = pd.read_csv(os.path.join(DATA_DIR, "alt_etf_daily.csv"), usecols=["ts_code", "trade_date", "close", "pct_chg"])
    etf["trade_date"] = pd.to_datetime(etf["trade_date"].astype(str))
    extra_pq = os.path.join(CACHE_DIR, "selected_etf_daily.parquet")
    extra_etf = None
    if os.path.exists(extra_pq):
        extra_etf = pd.read_parquet(extra_pq, columns=["ts_code", "trade_date", "close", "pct_chg"])
        extra_etf["trade_date"] = pd.to_datetime(extra_etf["trade_date"].astype(str))
    for n, code in A.ALT.items():
        r = A.load_etf_ret(etf, extra_etf, code, A.FALLBACK_ALT[n])
        nav = (1 + r.fillna(0)).cumprod()
        cols[n] = nav.resample("W-FRI").last().reindex(wd).ffill()
    sv = pd.read_csv(os.path.join(APP_DATA, "silver_daily.csv"), parse_dates=["date"]).set_index("date")["close"]
    cols["白银"] = pd.to_numeric(sv, errors="coerce").resample("W-FRI").last().reindex(wd).ffill()
    for n, s in A.load_style_weekly(wd, etf, extra_etf).items():
        cols[n] = s

    # 标普500（513500.SH）：上市前用 513100 纳指收益回填（与 select_etf 回填逻辑一致）
    sp_daily = pd.read_parquet(os.path.join(CACHE_DIR, "sp500_daily.parquet"))
    sp_daily["trade_date"] = pd.to_datetime(sp_daily["trade_date"].astype(str))
    sp_ret = sp_daily.set_index("trade_date")["pct_chg"].astype(float) / 100
    nd_ret = A.load_etf_ret(etf, extra_etf, A.ALT["纳指ETF"], A.FALLBACK_ALT["纳指ETF"])
    sp_all = pd.concat([nd_ret[nd_ret.index < sp_ret.index[0]], sp_ret])
    cols["标普500ETF"] = (1 + sp_all.fillna(0)).cumprod().resample("W-FRI").last().reindex(wd).ffill()

    prem_last, prem20 = A.load_nasdaq_prem(wd)
    sp_prem = pd.read_parquet(os.path.join(CACHE_DIR, "sp500_premium_daily.parquet"))
    sp_prem["dt"] = pd.to_datetime(sp_prem["trade_date"].astype(str))
    sp20 = sp_prem.sort_values("dt").drop_duplicates("dt", keep="last").set_index("dt")["prem"] \
        .rolling(20, min_periods=10).mean().resample("W-FRI").last().reindex(wd).ffill()

    UNIVERSE = A.EQ + list(A.ALT) + ["白银"]
    pw = pd.DataFrame(cols)
    ret = pw.pct_change()

    def calc_score(univ):
        rps = pw[univ].pct_change(A.RPS_N).rank(axis=1, pct=True) - 0.5
        dd156 = pw[univ] / pw[univ].rolling(156, min_periods=52).max() - 1
        vol13 = pw[univ].pct_change().rolling(13).std() * np.sqrt(52)
        parts = [A.cs_z(rps), A.cs_z(vol13) * -1, A.cs_z(dd156)]
        tot = cnt = None
        for p in parts:
            tot = p.fillna(0) if tot is None else tot + p.fillna(0)
            cnt = p.notna().astype(int) if cnt is None else cnt + p.notna().astype(int)
        sc = tot / cnt.replace(0, np.nan)
        sc[cnt < 3] = np.nan
        return sc.where(sc.notna().sum(axis=1) >= 5)

    score_base = calc_score(UNIVERSE)
    nd_block = (prem20.shift(1) > 0.12).reindex(wd).fillna(False)
    sp_block = (sp20.shift(1) > 0.08).reindex(wd).fillna(False)
    score_base.loc[nd_block, "纳指ETF"] = np.nan

    # 标普500候补：仅在「纳指>12% 且 标普<=8%」的周，用标普500替换纳指序列参与打分，其余周完全沿用 score_base
    UNIV_SP = list(UNIVERSE)
    replace_mask = nd_block & (~sp_block)
    pw_swap = pw.copy()
    pw_swap.loc[replace_mask, "纳指ETF"] = pw.loc[replace_mask, "标普500ETF"]
    rps_s = pw_swap[UNIVERSE].pct_change(A.RPS_N).rank(axis=1, pct=True) - 0.5
    dd_s = pw_swap[UNIVERSE] / pw_swap[UNIVERSE].rolling(156, min_periods=52).max() - 1
    vol_s = pw_swap[UNIVERSE].pct_change().rolling(13).std() * np.sqrt(52)
    parts_s = [A.cs_z(rps_s), A.cs_z(vol_s) * -1, A.cs_z(dd_s)]
    tot_s = sum(p.fillna(0) for p in parts_s)
    cnt_s = sum(p.notna().astype(int) for p in parts_s)
    sc_swap = tot_s / cnt_s.replace(0, np.nan)
    sc_swap[cnt_s < 3] = np.nan
    sc_swap = sc_swap.where(sc_swap.notna().sum(axis=1) >= 5)
    score_sp = score_base.copy()
    score_sp.loc[replace_mask] = sc_swap.loc[replace_mask]
    score_sp.loc[nd_block, "纳指ETF"] = np.nan
    sp_prem_ret = pw["标普500ETF"].pct_change()

    w0, wl0, holds0 = run_top2(score_base, ret, UNIVERSE)
    w1, wl1, holds1 = run_top2(score_sp, ret, UNIV_SP)

    port0 = (wl0 * ret).sum(axis=1)
    to0 = (wl0 - wl0.shift(1)).abs().sum(axis=1) / 2
    port0_net = port0 - to0 * A.COST * 2

    # 标普版组合收益（替换周纳指列取标普500收益）
    ret_sp = ret.copy()
    ret_sp.loc[replace_mask, "纳指ETF"] = sp_prem_ret.loc[replace_mask]
    port1 = (wl1 * ret_sp).sum(axis=1)
    to1 = (wl1 - wl1.shift(1)).abs().sum(axis=1) / 2
    port1_net = port1 - to1 * A.COST * 2

    cash_ret = (1 + A.load_etf_ret(etf, extra_etf, A.CASH_CODE, "511360.SH").fillna(0)).cumprod() \
        .resample("W-FRI").last().reindex(wd).ffill().pct_change().fillna(0)
    fast_all = pd.read_parquet(os.path.join(CACHE_DIR, "fast_all_indices.parquet")).reindex(wd)
    hs300_wk = pw["沪深300"]

    def apply_gate(w_l, p_net, gpos, cols_univ):
        gpos = gpos.shift(1)
        alt_cols = [c for c in cols_univ if c not in A.EQ]
        weq = w_l[A.EQ].mul(gpos, axis=0)
        blocked = w_l[A.EQ].mul(1 - gpos, axis=0).sum(axis=1)
        r_alt = (w_l[alt_cols] * ret_sp[alt_cols]).sum(axis=1)
        to = (w_l - w_l.shift(1)).abs().sum(axis=1) / 2
        return (weq * ret_sp[A.EQ]).sum(axis=1) + r_alt + blocked * cash_ret - to * A.COST * 2

    g_single = pd.Series(np.where(fast_all["沪深300"] >= 0, 1.0, np.where(fast_all["沪深300"] >= -0.5, 0.5, 0.0)), index=wd)
    comp_mean = fast_all[["沪深300", "创业板指", "中证1000"]].mean(axis=1)
    g_comp = pd.Series(np.where(comp_mean >= 0, 1.0, np.where(comp_mean >= -0.5, 0.5, 0.0)), index=wd)
    comp_min = fast_all[["沪深300", "创业板指", "中证1000"]].min(axis=1)
    g_min = pd.Series(np.where(comp_min >= 0, 1.0, np.where(comp_min >= -0.5, 0.5, 0.0)), index=wd)
    # 纯均线替代：沪深300 > 30周均线满仓；跌破但在52周均线上方减半；双破清仓
    ma30 = hs300_wk.rolling(30).mean()
    ma52 = hs300_wk.rolling(52).mean()
    g_ma = pd.Series(np.where(hs300_wk > ma30, 1.0, np.where(hs300_wk > ma52, 0.5, 0.0)), index=wd)
    # 仅六维 > 0 满仓、<0 空仓（硬闸门）
    g_hard = (fast_all["沪深300"] >= 0).astype(float)

    start = max(port0.dropna().index[0], port0.dropna().index[-1] - pd.Timedelta(days=365 * 10))
    sl = slice(start, None)

    rows = [
        perf_row("0 无闸门（纯三因子）", port0_net[sl]),
        perf_row("1 沪深300六维·单闸门（现状）", apply_gate(wl0, port0_net, g_single, UNIVERSE)[sl]),
        perf_row("2 沪深300+创业板+中证1000·均值复合闸门", apply_gate(wl0, port0_net, g_comp, UNIVERSE)[sl]),
        perf_row("3 三者取最低·保守复合闸门", apply_gate(wl0, port0_net, g_min, UNIVERSE)[sl]),
        perf_row("4 沪深300六维·硬闸门(≥0满仓/<0空仓)", apply_gate(wl0, port0_net, g_hard, UNIVERSE)[sl]),
        perf_row("5 纯技术均线闸门（无六维）", apply_gate(wl0, port0_net, g_ma, UNIVERSE)[sl]),
        perf_row("6 单闸门 + 标普500候补(8%溢价上限)", apply_gate(wl1, port1_net, g_single, UNIV_SP)[sl]),
        perf_row("7 均值复合闸门 + 标普500候补", apply_gate(wl1, port1_net, g_comp, UNIV_SP)[sl]),
    ]
    df = pd.DataFrame(rows)
    print(df.to_string(index=False))

    print("\n近10年纳指触发>12%%过滤周数：%d ｜ 其中标普500≤8%%可替换周数：%d" % (int(nd_block[sl].sum()), int(replace_mask[sl].sum())))
    print("当前标普500 20日溢价：%+.2f%%（>8%%触发过滤：%s）" % (float(sp20.iloc[-1]) * 100, bool(sp_block.iloc[-1])))
    sw_sp = [d.strftime("%Y-%m-%d") for d in replace_mask[sl][replace_mask[sl]].index]
    print("近10年可替换日期样例（前5/后5）：", sw_sp[:5], sw_sp[-5:])
    print("复合均值当前得分：%+.3f（单闸门沪深300：%+.3f）" % (float(comp_mean.iloc[-1]), float(fast_all["沪深300"].iloc[-1])))


if __name__ == "__main__":
    main()
