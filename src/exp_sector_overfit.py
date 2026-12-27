# -*- coding: utf-8 -*-
"""板块轮动新策略（美联储 S1 港股准入 + 3 分主线缓冲 + 三级闸门 + 国债 MA60）过拟合评估。

只读离线：不写 web/ 数据。复刻 build_sector_strat.main 的回测主循环，参数可调。
"""
import os
import sys
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import build_sector_strat as B  # noqa: E402
from sector_clean_data import load_clean_inputs, ORIG_MAP, HK_GROUPS, load_fed_signal, load_bond_series  # noqa: E402
from config import CACHE_DIR  # noqa: E402

W_LONG, W_SHORT = 0.8, 0.2
SUB_WEIGHTS = [0.6, 0.4]


def prepare():
    d = load_clean_inputs(update=False)
    cal = d["cal"]
    sub_cal = cal[cal >= "2017-01-06"]
    _wk = pd.Series(sub_cal, index=sub_cal).resample("W-FRI").last().dropna()
    fri = [pd.Timestamp(v) for k, v in _wk.items() if k <= sub_cal[-1]]
    fri_set = set(fri)

    th = pd.read_parquet(os.path.join(CACHE_DIR, "theme_daily.parquet"))
    th["date"] = pd.to_datetime(th["date"])
    ret_t_all = th.pivot(index="date", columns="theme", values="ret_mv").reindex(cal).fillna(0.0)
    theme_pool = sorted(t for t in ret_t_all.columns if t != "其他" and any(ORIG_MAP.get(g) == t for g in ORIG_MAP))
    ret_t0 = ret_t_all[theme_pool]
    rel_all = (1 + ret_t0.loc[cal]).cumprod().div(d["hs_ser"], axis=0)
    sig_t = (W_LONG * (rel_all / rel_all.shift(120) - 1).rank(axis=1, pct=True)
             + W_SHORT * (rel_all / rel_all.shift(20) - 1).rank(axis=1, pct=True)) * 100

    a_tracks = sorted(t for t in d["tracks"] if d["mkt_of"][t] == "A股")
    hk_tracks = sorted(t for t in d["tracks"] if d["mkt_of"][t] == "港股")
    rel_sub_a = d["piv_sig"][a_tracks].div(d["hs_ser"], axis=0)
    sig_sub = (W_LONG * (rel_sub_a / rel_sub_a.shift(120) - 1).rank(axis=1, pct=True)
               + W_SHORT * (rel_sub_a / rel_sub_a.shift(20) - 1).rank(axis=1, pct=True)) * 100

    hk_grp_ret = pd.DataFrame({g: d["sig_ret"][gs].loc[cal].mean(axis=1) for g, gs in HK_GROUPS.items()}, index=cal)
    rel_hk_g = (1 + hk_grp_ret).cumprod().div(d["hs_ser"], axis=0)
    rs120_a_t, rs20_a_t = rel_all / rel_all.shift(120) - 1, rel_all / rel_all.shift(20) - 1
    rs120_hg, rs20_hg = rel_hk_g / rel_hk_g.shift(120) - 1, rel_hk_g / rel_hk_g.shift(20) - 1
    sig_hk_group = pd.DataFrame({g: (W_LONG * B._emp_pct(rs120_hg[g], rs120_a_t) + W_SHORT * B._emp_pct(rs20_hg[g], rs20_a_t)) * 100
                                 for g in HK_GROUPS}, index=cal)
    rs120_a_s, rs20_a_s = rel_sub_a / rel_sub_a.shift(120) - 1, rel_sub_a / rel_sub_a.shift(20) - 1
    rel_sub_hk = d["piv_sig"][hk_tracks].div(d["hs_ser"], axis=0)
    rs120_hk, rs20_hk = rel_sub_hk / rel_sub_hk.shift(120) - 1, rel_sub_hk / rel_sub_hk.shift(20) - 1
    sig_hk_track_raw = pd.DataFrame({t: (W_LONG * B._emp_pct(rs120_hk[t], rs120_a_s) + W_SHORT * B._emp_pct(rs20_hk[t], rs20_a_s)) * 100
                                     for t in hk_tracks}, index=cal)

    fed = load_fed_signal(cal)
    ev = fed["ev"] if fed is not None else None
    mdf_idx = d["mdf"].set_index("track")
    t_start = {}
    for t in hk_tracks:
        ld = pd.to_datetime(str(mdf_idx.loc[t, "list_date"]))
        pos = cal.searchsorted(ld)
        t_start[t] = cal[min(pos + 12, len(cal) - 1)]

    rs120_t_disp = pd.concat([rs120_a_t, rs120_hg], axis=1) * 100
    rs20_t_disp = pd.concat([rs20_a_t, rs20_hg], axis=1) * 100

    bond_ret, bond_gap, bond_close = load_bond_series(cal)
    bond_ret = bond_ret.fillna(0.0)
    bond_gap = bond_gap.fillna(0.0)

    return dict(d=d, cal=cal, sub_cal=sub_cal, fri=fri, fri_set=fri_set, sig_t=sig_t, sig_sub=sig_sub,
                sig_hk_group=sig_hk_group, sig_hk_track_raw=sig_hk_track_raw, hk_tracks=hk_tracks,
                a_tracks=a_tracks, t_start=t_start, ev=ev, rs120_t_disp=rs120_t_disp, rs20_t_disp=rs20_t_disp,
                bond_ret=bond_ret, bond_gap=bond_gap, bond_close=bond_close)


def make_s1(cal, ev, bp, sc):
    e = ev.copy()
    e["c"] = (pd.to_numeric(e["cut_y1_bp"], errors="coerce") >= bp) & (pd.to_numeric(e["stmt_sc"], errors="coerce") > sc)
    sh = e.copy()
    sh.index = sh.index + pd.Timedelta(days=1)
    idx = sh.index.union(cal)
    return sh["c"].astype(float).reindex(idx).sort_index().ffill().reindex(cal).fillna(0.0).astype(bool)


def run(P, main_buf=3.0, gate_full=-0.15, gate_half=-0.65, bond_ma_n=60,
        s1_bp=50, s1_sc=-3, hk_mode="s1", use_gate=True, use_bond=True,
        w_long=0.8, w_short=0.2, sub_w=(0.6, 0.4)):
    """返回日收益 Series（与 build_sector_strat.main 同口径）。"""
    cal, sub_cal = P["cal"], P["sub_cal"]
    fri, fri_set = P["fri"], P["fri_set"]
    d = P["d"]
    hyb_ret, hyb_gap, cash_r, fast = d["hyb_ret"], d["hyb_gap"], d["cash_r"], d["fast"]
    sig_t, sig_sub = P["sig_t"], P["sig_sub"]
    hk_tracks = P["hk_tracks"]
    a_tracks = P["a_tracks"]
    COST = 0.0005

    if hk_mode == "s1":
        s1 = make_s1(cal, P["ev"], s1_bp, s1_sc)
        trk_ok = pd.DataFrame({t: (s1 & (cal >= P["t_start"][t])) for t in hk_tracks}, index=cal)
    elif hk_mode == "always":
        trk_ok = pd.DataFrame({t: (cal >= P["t_start"][t]) for t in hk_tracks}, index=cal)
    else:  # never
        trk_ok = pd.DataFrame(False, index=cal, columns=hk_tracks)
    sig_hk_track = P["sig_hk_track_raw"].where(trk_ok)

    bond_ret, bond_gap, bond_close = P["bond_ret"], P["bond_gap"], P["bond_close"]
    bond_ma_ok = (bond_close.ffill() > bond_close.ffill().rolling(bond_ma_n).mean()).fillna(False) if use_bond else pd.Series(False, index=cal)

    w_cur, pend_w, cur_theme = {}, None, None
    r_list = []
    for dt in sub_cal:
        if pend_w is not None:
            turn = sum(abs(pend_w.get(g, 0) - w_cur.get(g, 0)) for g in set(pend_w) | set(w_cur)) / 2.0
            old_on = sum(wt * (float(bond_gap.loc[dt]) if g == "_BOND_" else 0.0 if g == "_CASH_" else float(hyb_gap.loc[dt, g])) for g, wt in w_cur.items())
            new_in = 0.0
            for g, wt in pend_w.items():
                if g == "_BOND_":
                    r_g, gp = float(bond_ret.loc[dt]), float(bond_gap.loc[dt])
                elif g == "_CASH_":
                    continue
                else:
                    r_g, gp = float(hyb_ret.loc[dt, g]), float(hyb_gap.loc[dt, g])
                new_in += wt * ((1 + r_g) / (1 + gp) - 1.0)
            rp = old_on + new_in + pend_w.get("_CASH_", 0.0) * float(cash_r.loc[dt]) - turn * COST * 2
            w_cur, pend_w = pend_w, None
        else:
            rp = 0.0
            for g, wt in w_cur.items():
                r_g = float(bond_ret.loc[dt]) if g == "_BOND_" else float(cash_r.loc[dt]) if g == "_CASH_" else float(hyb_ret.loc[dt, g])
                rp += wt * r_g
        r_list.append(rp)

        if dt in fri_set:
            row_t = sig_t.loc[dt].copy()
            for g, gs in HK_GROUPS.items():
                if all(bool(trk_ok.loc[dt, t]) for t in gs):
                    row_t[g] = float(P["sig_hk_group"].loc[dt, g])
            row_t = row_t.dropna()
            if len(row_t) == 0:
                pend_w = dict(w_cur); continue
            mx_t = float(row_t.max())
            tied_t = [t for t, v in row_t.items() if mx_t - float(v) <= 1e-6]
            if len(tied_t) == 1:
                raw_top1 = tied_t[0]
            else:
                raw_top1 = sorted(tied_t, key=lambda t: (-round(float(P["rs20_t_disp"].loc[dt, t]), 8), -round(float(P["rs120_t_disp"].loc[dt, t]), 8), t))[0]
            mt = raw_top1
            if cur_theme in row_t.index and float(row_t[raw_top1] - row_t[cur_theme]) <= main_buf:
                mt = cur_theme
            is_hk_theme = mt in HK_GROUPS
            if is_hk_theme:
                cand = [t for t in HK_GROUPS[mt] if bool(trk_ok.loc[dt, t])]
                row_s = sig_hk_track.loc[dt, cand].dropna()
            else:
                cand = [g for g in a_tracks if ORIG_MAP.get(g) == mt]
                row_s = sig_sub.loc[dt, cand].dropna()
            cur_theme = mt
            if len(row_s) == 0:
                pend_w = dict(w_cur); continue
            s = row_s.sort_values(ascending=False).head(2)
            w_base = {g: float(wt) for g, wt in zip(s.index, sub_w)}
            f_val = float(fast.loc[dt]) if pd.notna(fast.loc[dt]) else 0.0
            gm = (1.0 if f_val >= gate_full else (0.5 if f_val >= gate_half else 0.0)) if use_gate else 1.0
            w_eq = {g: wt * gm for g, wt in w_base.items() if wt * gm > 1e-6}
            res_w = max(0.0, 1.0 - sum(w_eq.values()))
            b_ok = bool(bond_ma_ok.loc[dt]) if use_bond else False
            w_new = dict(w_eq)
            if res_w > 1e-6:
                w_new["_BOND_" if b_ok else "_CASH_"] = res_w
            pend_w = w_new

    return pd.Series(r_list, index=sub_cal)


def stats(r, label=""):
    """与 build_sector_strat.perf_detail 完全一致（252 年化、日历天 CAGR）。"""
    nav = (1 + r).cumprod()
    st = B.perf_detail(nav, r, r.index)
    st = dict(label=label, **st)
    return st


def main():
    P = prepare()
    base = run(P)
    print("基准复现:", stats(base))
    sub = P["sub_cal"]
    for s0, e0, nm in [("2017-01-01", "2021-12-31", "2017-2021"), ("2022-01-01", None, "2022-now")]:
        x = base.loc[s0:e0]
        print("  ", nm, stats(x))

    grid = {
        "main_buf": [0, 1, 2, 3, 4, 5, 6, 8, 10],
        "gate_full": [-0.4, -0.3, -0.2, -0.15, -0.1, 0.0],
        "gate_half": [-0.9, -0.8, -0.65, -0.5, -0.4],
        "bond_ma_n": [20, 30, 40, 60, 80, 120],
        "s1_bp": [25, 50, 75, 100],
    }
    print("\n=== 参数邻域敏感性（其余参数为基准值） ===")
    for k, vals in grid.items():
        for v in vals:
            r = run(P, **{k: v})
            s = stats(r, "%s=%s" % (k, v))
            print("  %-12s %-8s cagr %6.2f%% vol %5.2f%% sharpe %5.2f mdd %6.2f%% calmar %5.2f" % (k, v, s["cagr"], s["vol"], s["sharpe"], s["mdd"], s["calmar"]))

    print("\n=== 开关 / 模式 ===")
    for nm, kw in [("无闸门", dict(use_gate=False)), ("无国债(余仓现金)", dict(use_bond=False)),
                   ("HK always", dict(hk_mode="always")), ("HK never", dict(hk_mode="never")),
                   ("旧闸门 0/-0.5", dict(gate_full=0.0, gate_half=-0.5))]:
        s = stats(run(P, **kw), nm)
        print("  %-16s cagr %6.2f%% sharpe %5.2f mdd %6.2f%%" % (nm, s["cagr"], s["sharpe"], s["mdd"]))


if __name__ == "__main__":
    main()
