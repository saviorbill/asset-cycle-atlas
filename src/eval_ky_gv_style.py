# -*- coding: utf-8 -*-
"""离线评估：开源证券《成长价值轮动的全景式框架》(2026-08-22) 对板块轮动策略的价值。
不改线上策略、不更新任何数据缓存（load_clean_inputs(update=False)）。

本地可近似复现 5/9 子信号：价格动量、成交额动量代理、PPI-CPI分位、固投同比方向、M1-M2分位。
本地缺失 4/9：超大单占比差、成长/价值相对融资买盘比、股息率dv_ttm、PIT净利润增速差。
宏观统一按月末 +20 个自然日生效（保守发布滞后）；信号周五生成、下一交易日起持有。
"""
import os
import sys

import numpy as np
import pandas as pd
from scipy.optimize import minimize

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import CACHE_DIR, APP_DATA, INDEX_CSV  # noqa: E402
from sector_clean_data import load_clean_inputs, ORIG_MAP, HK_GROUPS, load_bond_series  # noqa: E402
from build_sector_strat import W_LONG, W_SHORT, SUB_WEIGHTS, MAIN_BUF, BOND_MA_N, GATE_FULL_TH, GATE_HALF_TH  # noqa: E402

COST = 0.0005


def band_signal(pct, lo, hi, val_at_low, val_at_high):
    out = np.full(len(pct), np.nan)
    cur = 0.0
    for i, v in enumerate(pct.values):
        if np.isnan(v):
            continue
        if v <= lo:
            cur = val_at_low
        elif v >= hi:
            cur = val_at_high
        out[i] = cur
    return pd.Series(out, index=pct.index).ffill().fillna(0.0)


def macro_to_daily(s, cal, lag_days=20):
    s = s.copy()
    s.index = pd.to_datetime(s.index) + pd.Timedelta(days=lag_days)
    s = s[~s.index.duplicated(keep="last")]
    return s.reindex(cal.union(s.index)).ffill().reindex(cal)


def style_signals(cal):
    st = pd.read_parquet(os.path.join(CACHE_DIR, "style_indices_daily.parquet"))
    p = st.pivot(index="trade_date", columns="ts_code", values="close")
    p.index = pd.to_datetime(p.index.astype(str))
    pg, pv = p["399372.SZ"].reindex(cal), p["399371.SZ"].reindex(cal)
    rel = pg / pv

    sig_mom = np.sign(rel / rel.shift(20) - 1.0).rename("mom20")

    th = pd.read_parquet(os.path.join(CACHE_DIR, "theme_daily.parquet"))
    th["date"] = pd.to_datetime(th["date"])
    amt = th.pivot(index="date", columns="theme", values="amount").reindex(cal)
    g_th = ["半导体电子", "计算机软件", "新能源设备", "机械装备"]
    v_th = ["煤炭", "石油石化", "银行", "钢铁"]
    share = amt[g_th].sum(axis=1) / (amt[g_th].sum(axis=1) + amt[v_th].sum(axis=1))
    sig_amt = np.sign(share / share.shift(20) - 1.0).rename("amt_proxy")

    m = pd.read_csv(os.path.join(APP_DATA, "afg_macro_monthly.csv")).set_index("date")
    m.index = pd.to_datetime(m.index)
    p_pct = (m["ppi_yoy"] - m["cpi_yoy"]).rolling(60, min_periods=36).rank(pct=True)
    # PPI-CPI 低分位 → 成长(+1)，高分位 → 价值(-1)
    sig_ppi = macro_to_daily(band_signal(p_pct, 0.30, 0.70, 1.0, -1.0), cal, 20).rename("ppi_cpi")

    fai_sm = m["fai_yoy"].rolling(6, min_periods=4).mean()
    fai_chg = (fai_sm - fai_sm.shift(3)).map(lambda x: -1.0 if x > 0 else (1.0 if x < 0 else 0.0))
    sig_fai = macro_to_daily(fai_chg, cal, 20).rename("fai")

    sm_pct = (m["m1_yoy"] - m["m2_yoy"]).rolling(60, min_periods=36).rank(pct=True)
    # M1-M2 高分位 → 成长(+1)，低分位 → 价值(-1)
    sig_m12 = macro_to_daily(band_signal(sm_pct, 0.30, 0.70, -1.0, 1.0), cal, 20).rename("m1_m2")

    return pd.DataFrame([sig_mom, sig_amt, sig_ppi, sig_fai, sig_m12]).T, pg, pv


def episode_stats(pos_w, ret_g, ret_v, cal_d):
    pos_w = pos_w.replace(0, np.nan).ffill().fillna(1.0)
    pos_d = pos_w.reindex(cal_d).ffill().shift(1).fillna(1.0)
    w_g = (pos_d > 0).astype(float)
    w_v = (pos_d < 0).astype(float)
    turn = (w_g.diff().abs().fillna(0.0) + w_v.diff().abs().fillna(0.0)) / 2.0
    r_gross = w_g * ret_g + w_v * ret_v
    r_net = r_gross - turn * COST * 2
    r_bench = 0.5 * ret_g + 0.5 * ret_v

    def metrics(r):
        nav = (1 + r).cumprod()
        bnav = (1 + r_bench).cumprod()
        ex_nav = nav / bnav
        yrs = (nav.index[-1] - nav.index[0]).days / 365.25
        ex_w_wk = (1 + r).resample("W-FRI").prod() / (1 + r_bench).resample("W-FRI").prod() - 1
        ex_vol = ex_w_wk.std() * np.sqrt(52)
        ex_ann = ex_nav.iloc[-1] ** (1 / yrs) - 1
        dd = (ex_nav / ex_nav.cummax() - 1).min()
        chg = np.where(w_g.diff().abs() > 0)[0]
        starts = list(chg) + [len(cal_d) - 1]
        wins, odds_num, odds_den, holds = 0, [], [], []
        for a, b in zip(starts[:-1], starts[1:]):
            if b <= a:
                continue
            holds.append(b - a)
            er = (1 + r.iloc[a + 1:b + 1]).prod() / (1 + r_bench.iloc[a + 1:b + 1]).prod() - 1
            if er > 0:
                wins += 1
                odds_num.append(er)
            else:
                odds_den.append(abs(er))
        n_ep = max(1, len(holds))
        odds = (np.mean(odds_num) if odds_num else 0) / (np.mean(odds_den) if odds_den else 1e-9)
        return dict(cagr=(nav.iloc[-1] ** (1 / yrs) - 1) * 100, bcagr=(bnav.iloc[-1] ** (1 / yrs) - 1) * 100,
                    ex_ann=ex_ann * 100, ex_ir=ex_ann / ex_vol if ex_vol > 0 else 0, ex_mdd=dd * 100,
                    win=wins / n_ep * 100, odds=odds, hold_d=float(np.mean(holds)) if holds else 0.0, n_ep=len(holds))
    return metrics(r_gross), metrics(r_net)


def dynamic_weights(S_w, R_w, window=120):
    out = np.full((len(S_w), S_w.shape[1]), np.nan)
    n = S_w.shape[1]
    cons = ({"type": "eq", "fun": lambda w: w.sum() - 1.0},)
    bnds = [(0.06, 0.16)] * n
    for k in range(window + 1, len(S_w)):
        sig_prev = S_w[k - window - 1:k - 1]
        r_hold = R_w[k - window:k]
        valid = ~np.isnan(r_hold) & ~np.isnan(sig_prev).any(axis=1)
        if valid.sum() < 60:
            out[k] = 1.0 / n
            continue
        X = sig_prev[valid] * r_hold[valid, None]
        y = np.abs(r_hold[valid])
        res = minimize(lambda w: np.sum((y - X.dot(w)) ** 2), np.ones(n) / n,
                       bounds=bnds, constraints=cons, method="SLSQP", options={"maxiter": 200, "ftol": 1e-10})
        out[k] = res.x
    return out


def run_sector_variant(d, sub_cal, fri_set, base_sig_t, sig_sub, a_tracks, trk_ok, sig_hk_group, sig_hk_track,
                       rs20_t_disp, rs120_t_disp, hyb_ret, hyb_gap, cash_r, fast, bond_ret, bond_gap, bond_ma_ok, tilt_df=None):
    COST = 0.0005
    w_cur, pend_w, cur_theme = {}, None, None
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
            rp = 0.0
            for g, wt in w_cur.items():
                r_g = float(bond_ret.loc[dt]) if g == "_BOND_" else float(cash_r.loc[dt]) if g == "_CASH_" else float(hyb_ret.loc[dt, g])
                rp += wt * r_g
        r_list.append(rp)

        if dt in fri_set:
            row_t = base_sig_t.loc[dt].copy()
            if tilt_df is not None:
                row_t = row_t + tilt_df.loc[dt].reindex(row_t.index).fillna(0.0)
            for g, gs in HK_GROUPS.items():
                if all(bool(trk_ok.loc[dt, t]) for t in gs):
                    row_t[g] = float(sig_hk_group.loc[dt, g])
            row_t = row_t.dropna()
            if len(row_t) == 0:
                pend_w = dict(w_cur)
                continue
            mx_t = float(row_t.max())
            tied_t = [t for t, v in row_t.items() if mx_t - float(v) <= 1e-6]
            raw_top1 = tied_t[0] if len(tied_t) == 1 else sorted(
                tied_t, key=lambda t: (-round(float(rs20_t_disp.loc[dt, t]), 8), -round(float(rs120_t_disp.loc[dt, t]), 8), t))[0]
            mt = cur_theme if (cur_theme in row_t.index and float(row_t[raw_top1] - row_t[cur_theme]) <= MAIN_BUF) else raw_top1
            is_hk_theme = mt in HK_GROUPS
            if is_hk_theme:
                cand = [t for t in HK_GROUPS[mt] if bool(trk_ok.loc[dt, t])]
                row_s = sig_hk_track.loc[dt, cand].dropna()
            else:
                cand = [g for g in a_tracks if ORIG_MAP.get(g) == mt]
                row_s = sig_sub.loc[dt, cand].dropna()
            cur_theme = mt
            if len(row_s) == 0:
                pend_w = dict(w_cur)
                continue
            s = row_s.sort_values(ascending=False).head(2)
            w_base = {g: float(wt) for g, wt in zip(s.index, SUB_WEIGHTS)}
            f_val = float(fast.loc[dt]) if pd.notna(fast.loc[dt]) else 0.0
            gm = 1.0 if f_val >= GATE_FULL_TH else (0.5 if f_val >= GATE_HALF_TH else 0.0)
            w_eq = {g: wt * gm for g, wt in w_base.items() if wt * gm > 1e-6}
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
    return dict(cagr=round(cagr * 100, 2), mdd=round(mdd * 100, 2), sharpe=round(cagr / vol, 2) if vol else 0,
                calmar=round(cagr / abs(mdd), 2) if mdd else 0, turn=round(float(np.mean(turn_list) * 52), 2))


def main():
    d = load_clean_inputs(update=False)
    cal = d["cal"]
    st_all = pd.read_parquet(os.path.join(CACHE_DIR, "style_indices_daily.parquet"))
    pg_all = st_all[st_all["ts_code"] == "399372.SZ"].set_index("trade_date")["close"]
    pg_all.index = pd.to_datetime(pg_all.index.astype(str))
    cal_full = pg_all.dropna().index[pg_all.dropna().index >= "2005-01-01"].sort_values()
    sig_df_full, pg_full, pv_full = style_signals(cal_full)
    sig_df = sig_df_full.reindex(cal)
    pg, pv = pg_full.reindex(cal), pv_full.reindex(cal)
    ret_g_full, ret_v_full = pg_full.pct_change().fillna(0.0), pv_full.pct_change().fillna(0.0)

    sub = cal_full[cal_full >= "2010-01-08"]
    ret_g, ret_v = ret_g_full.loc[sub], ret_v_full.loc[sub]
    wk = pd.Series(sub, index=sub).resample("W-FRI").last().dropna()
    fri_dates = pd.DatetimeIndex(sorted(set(pd.Timestamp(v) for v in wk.values)))
    print("=== 1. 成长/价值二选一轮动（国证成长399372 vs 国证价值399371） ===")
    print("区间:", str(sub[0].date()), "→", str(sub[-1].date()))
    for c in sig_df.columns:
        g, n = episode_stats(sig_df_full.loc[fri_dates, c], ret_g, ret_v, sub)
        print("子信号 %-10s 毛超额 %+.2f%% IR %.2f 胜率 %.1f%% 次均 %d天 %d次 | 扣费超额 %+.2f%% IR %.2f" % (
            c, g["ex_ann"], g["ex_ir"], g["win"], g["hold_d"], g["n_ep"], n["ex_ann"], n["ex_ir"]))

    s_w = sig_df_full.loc[fri_dates]
    eq_sig = s_w.sum(axis=1).map(lambda x: 1.0 if x > 0 else (-1.0 if x < 0 else 0.0))
    g, n = episode_stats(eq_sig, ret_g, ret_v, sub)
    print("等权综合5信号   毛超额 %+.2f%% IR %.2f 超额回撤 %.2f%% 胜率 %.1f%% 赔率 %.2f 次均 %d天 %d次 | 扣费超额 %+.2f%% IR %.2f" % (
        g["ex_ann"], g["ex_ir"], g["ex_mdd"], g["win"], g["odds"], g["hold_d"], g["n_ep"], n["ex_ann"], n["ex_ir"]))

    r_w_list = []
    for i in range(len(fri_dates)):
        a = fri_dates[i]
        b = fri_dates[i + 1] if i + 1 < len(fri_dates) else None
        seg = sub[(sub > a) & (sub <= b)] if b is not None else sub[sub > a]
        rg = (1 + ret_g.loc[seg]).prod() - 1
        rv = (1 + ret_v.loc[seg]).prod() - 1
        r_w_list.append(rg - rv)
    R_w = np.array(r_w_list)
    S_np = s_w.values
    W_dyn = dynamic_weights(S_np, R_w, window=120)
    dyn_raw = pd.Series((W_dyn * S_np).sum(axis=1), index=fri_dates)
    dyn_sig = dyn_raw.map(lambda x: 1.0 if x > 1e-9 else (-1.0 if x < -1e-9 else 0.0))
    g2, n2 = episode_stats(dyn_sig, ret_g, ret_v, sub)
    print("动态赋权5信号   毛超额 %+.2f%% IR %.2f 超额回撤 %.2f%% 胜率 %.1f%% 赔率 %.2f 次均 %d天 %d次 | 扣费超额 %+.2f%% IR %.2f" % (
        g2["ex_ann"], g2["ex_ir"], g2["ex_mdd"], g2["win"], g2["odds"], g2["hold_d"], g2["n_ep"], n2["ex_ann"], n2["ex_ir"]))

    # 2021-2026.7 创业板+科创50 vs 红利低波（策略3/ETF组合风格极端配对）
    idx = pd.read_csv(INDEX_CSV)
    idx["date"] = pd.to_datetime(idx["date"])
    idx = idx.set_index("date")
    r_c_g = (0.5 * idx["创业板指"].pct_change().fillna(0) + 0.5 * idx["科创50"].pct_change().fillna(0)).reindex(cal_full).fillna(0.0)
    hlb = pd.read_parquet(os.path.join(CACHE_DIR, "style_indices_daily.parquet"))
    hlb_s = hlb[hlb["ts_code"] == "H30269.CSI"].set_index("trade_date")["close"]
    hlb_s.index = pd.to_datetime(hlb_s.index.astype(str))
    hlb_s = hlb_s.sort_index()
    r_hlb = hlb_s.reindex(cal_full).pct_change().fillna(0.0)
    sub21 = cal_full[(cal_full >= "2021-01-08") & (cal_full <= "2026-07-31")]
    wk21 = pd.Series(sub21, index=sub21).resample("W-FRI").last().dropna()
    f21 = pd.DatetimeIndex(sorted(set(pd.Timestamp(v) for v in wk21.values)))
    for name, sg in [("等权5信号", eq_sig.reindex(f21)), ("动态5信号", dyn_sig.reindex(f21)), ("纯20日风格动量", sig_df_full["mom20"].loc[f21])]:
        gg, nn = episode_stats(sg, r_c_g.loc[sub21], r_hlb.loc[sub21], sub21)
        print("2021-2026.7 创业板+科创50 vs 红利低波 [%s] 毛超额 %+.1f%% | 扣万五超额 %+.1f%% 年化 %+.1f%% 基准年化 %+.1f%%" % (
            name, gg["ex_ann"], nn["ex_ann"], nn["cagr"], nn["bcagr"]))

    # === 2. 板块轮动策略增量测试 ===
    from sector_clean_data import load_fed_signal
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
        pos = cal.searchsorted(ld)
        t_start = cal[min(pos + 60, len(cal) - 1)]
        trk_ok[t] = s1_daily & (cal >= t_start)
    rs120_a_t, rs20_a_t = rel_all / rel_all.shift(120) - 1, rel_all / rel_all.shift(20) - 1
    from build_sector_strat import _emp_pct
    hk_grp_ret = pd.DataFrame({g: d["sig_ret"][gs].loc[cal].mean(axis=1) for g, gs in HK_GROUPS.items()}, index=cal)
    rel_hk_g = (1 + hk_grp_ret).cumprod().div(d["hs_ser"], axis=0)
    rs120_hg, rs20_hg = rel_hk_g / rel_hk_g.shift(120) - 1, rel_hk_g / rel_hk_g.shift(20) - 1
    sig_hk_group = pd.DataFrame({g: (W_LONG * _emp_pct(rs120_hg[g], rs120_a_t) + W_SHORT * _emp_pct(rs20_hg[g], rs20_a_t)) * 100
                                 for g in HK_GROUPS}, index=cal)
    rs20_t_disp = pd.concat([rs20_a_t, rs20_hg], axis=1) * 100
    rs120_t_disp = pd.concat([rs120_a_t, rs120_hg], axis=1) * 100
    rel_sub_hk = d["piv_sig"][hk_tracks].div(d["hs_ser"], axis=0)
    rs120_hk, rs20_hk = rel_sub_hk / rel_sub_hk.shift(120) - 1, rel_sub_hk / rel_sub_hk.shift(20) - 1
    rs120_a_s, rs20_a_s = rel_sub_a / rel_sub_a.shift(120) - 1, rel_sub_a / rel_sub_a.shift(20) - 1
    sig_hk_track_raw = pd.DataFrame({t: (W_LONG * _emp_pct(rs120_hk[t], rs120_a_s) + W_SHORT * _emp_pct(rs20_hk[t], rs20_a_s)) * 100
                                     for t in hk_tracks}, index=cal)
    sig_hk_track = sig_hk_track_raw.where(trk_ok)

    bond_ret, bond_gap, bond_close = load_bond_series(cal)
    bond_ret, bond_gap = bond_ret.fillna(0.0), bond_gap.fillna(0.0)
    bond_ma_ok = (bond_close.ffill() > bond_close.ffill().rolling(BOND_MA_N).mean()).fillna(False)
    hyb_ret, hyb_gap, cash_r, fast = d["hyb_ret"], d["hyb_gap"], d["cash_r"], d["fast"]

    spread = ret_g - ret_v
    E = pd.DataFrame(index=cal, columns=theme_pool, dtype=float)
    v_sp = spread.rolling(252, min_periods=120).var()
    for t in theme_pool:
        E[t] = (ret_t0[t] - d["hs_ser"].pct_change()).rolling(252, min_periods=120).cov(spread) / v_sp
    E_norm = E / (0.5 + E.abs())

    print("\n=== 2. 风格信号作为第一层主题得分的倾斜项（score + K * S * E_norm，其余规则不动） ===")
    base_res = run_sector_variant(d, sub_cal, fri_set, base_sig_t, sig_sub, a_tracks, trk_ok, sig_hk_group, sig_hk_track,
                                  rs20_t_disp, rs120_t_disp, hyb_ret, hyb_gap, cash_r, fast,
                                  bond_ret, bond_gap, bond_ma_ok, None)
    print("基线：", base_res)

    fri_s = sig_df.loc[pd.DatetimeIndex(fri)]
    eq_fri = fri_s.sum(axis=1).map(lambda x: 1.0 if x > 0 else (-1.0 if x < 0 else 0.0))
    for sname, s_fri in [("等权5信号S_eq", eq_fri), ("纯20日风格动量mom20", fri_s["mom20"])]:
        s_d = s_fri.reindex(cal).ffill().shift(1).fillna(0.0)
        for K in (5, 10, 15):
            tilt = E_norm.mul(s_d, axis=0)[theme_pool] * K
            r = run_sector_variant(d, sub_cal, fri_set, base_sig_t, sig_sub, a_tracks, trk_ok, sig_hk_group, sig_hk_track,
                                   rs20_t_disp, rs120_t_disp, hyb_ret, hyb_gap, cash_r, fast,
                                   bond_ret, bond_gap, bond_ma_ok, tilt)
            print("%s K=%2d：年化 %.2f%% 回撤 %.2f%% 夏普 %.2f 卡玛 %.2f 年换手 %.2f" % (
                sname, K, r["cagr"], r["mdd"], r["sharpe"], r["calmar"], r["turn"]))


if __name__ == "__main__":
    main()
