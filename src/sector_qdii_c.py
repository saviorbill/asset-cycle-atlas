# -*- coding: utf-8 -*-
"""方案 C（QDII 行业分支）：回测分叉曲线 + 最新目标信号。

规则定位：
- 油气类 QDII 并入 A 股「石油石化」主题的子赛道池（与 A 股油气同场竞争 Top2 60/40）；
- 海外科技 / 生物科技 / 海外消费 3 个 QDII 组作为独立主题进入第一层竞争（同一分位标尺，不扰动 A 股主题分数）；
- QDII 信号用复权净值（滞后 2 个 A 股交易日，确保已公布，无未来函数），成交用真实场内开收盘价；
- 同一细分主题内跨市场重复暴露去重（嘉实159518与富国513350同指数，固定只留嘉实159518为代表；华宝162411与嘉实159518同属美股E&P聚类，最多选1只，同分优先低费率ETF）。
"""
import os

import numpy as np
import pandas as pd

from config import DATA_DIR, CACHE_DIR
from sector_clean_data import ORIG_MAP, HK_GROUPS
from build_sector_strat import W_LONG, W_SHORT, SUB_WEIGHTS, MAIN_BUF, COST, _emp_pct, GATE_FULL_TH, GATE_HALF_TH

QDII_DIR = os.path.join(DATA_DIR, "qdii")
LIQ_MIN_YI = 0.3
PREM_CAP = 0.12
MIN_LIST_DAYS = 60
NAV_LAG_DAYS = 2
BRANCH_BASE_DATE = "2021-01-01"

QD_META = {
    "Q_OIL_JX":  dict(code="159518.SZ", label="嘉实油气ETF", group="油气ETF嘉实", theme="石油石化", cluster="US_EP", pref=0),
    "Q_OIL_HB":  dict(code="162411.SZ", label="华宝油气LOF", group="华宝油气LOF", theme="石油石化", cluster="US_EP", pref=1),
    "Q_TECH_NQ": dict(code="159509.SZ", label="纳指科技ETF", group="纳指科技ETF", theme="QDII海外科技", cluster="Q_TECH_NQ", pref=0),
    "Q_TECH_SP": dict(code="161128.SZ", label="标普科技LOF", group="标普科技LOF", theme="QDII海外科技", cluster="Q_TECH_SP", pref=0),
    "Q_BIO_XBI": dict(code="159502.SZ", label="标普生物ETF", group="标普生物ETF", theme="QDII生物科技", cluster="Q_BIO_XBI", pref=0),
    "Q_BIO_NQ":  dict(code="513290.SH", label="纳指生物ETF", group="纳指生物ETF", theme="QDII生物科技", cluster="Q_BIO_NQ", pref=0),
    "Q_CONS_SP": dict(code="159529.SZ", label="标普消费ETF", group="标普消费ETF", theme="QDII海外消费", cluster="Q_CONS_SP", pref=0),
}
Q_GROUPS = {
    "QDII海外科技": ["Q_TECH_NQ", "Q_TECH_SP"],
    "QDII生物科技": ["Q_BIO_XBI", "Q_BIO_NQ"],
    "QDII海外消费": ["Q_CONS_SP"],
}
OIL_EXTRA_KEYS = ["Q_OIL_JX", "Q_OIL_HB"]


def load_qdii_frames(keys=None):
    keys = list(keys or QD_META.keys())
    codes = [QD_META[k]["code"] for k in keys]
    d = pd.read_parquet(os.path.join(QDII_DIR, "qdii_fund_daily.parquet"))
    n = pd.read_parquet(os.path.join(QDII_DIR, "qdii_fund_nav.parquet"))
    d = d[d.ts_code.isin(codes)].copy()
    n = n[n.ts_code.isin(codes)].copy()
    d["date"] = pd.to_datetime(d["trade_date"].astype(str), format="%Y%m%d")
    n["date"] = pd.to_datetime(n["nav_date"].astype(str), format="%Y%m%d")
    return d, n


def prepare_qdii_inputs(d_clean, cal, a_tracks):
    hs = d_clean["hs_ser"]
    d, n = load_qdii_frames()
    rel_sub_a = d_clean["piv_sig"][a_tracks].div(hs, axis=0)
    rs120_a_s = rel_sub_a / rel_sub_a.shift(120) - 1
    rs20_a_s = rel_sub_a / rel_sub_a.shift(20) - 1

    sig_sub, trk_ok, h_ret, h_gap = {}, {}, {}, {}
    nav_rel_rs120, nav_rel_rs20 = {}, {}
    for k, meta in QD_META.items():
        c = meta["code"]
        sub_d = d[d.ts_code == c].drop_duplicates("date").set_index("date").sort_index()
        sub_n = n[n.ts_code == c].drop_duplicates("date").set_index("date").sort_index()
        for col in ("open", "close", "pre_close", "amount"):
            sub_d[col] = pd.to_numeric(sub_d[col], errors="coerce")
        close = sub_d["close"].reindex(cal).ffill()
        ret = (sub_d["close"] / sub_d["pre_close"] - 1.0).reindex(cal).fillna(0.0)
        gap = (sub_d["open"] / sub_d["pre_close"] - 1.0).reindex(cal).fillna(0.0)
        amt = pd.to_numeric(sub_d["amount"], errors="coerce").reindex(cal) / 1e5  # 千元 -> 亿元

        adj = pd.to_numeric(sub_n["adj_nav"], errors="coerce").fillna(pd.to_numeric(sub_n["unit_nav"], errors="coerce"))
        unit = pd.to_numeric(sub_n["unit_nav"], errors="coerce")
        un_lag = unit.reindex(cal).ffill().shift(1)  # 溢价过滤用 t-1 单位净值，周五收盘已知
        nav_sig = adj.reindex(cal).ffill().shift(NAV_LAG_DAYS)  # 净值动量信号滞后2个A股交易日

        prem20 = (close / un_lag - 1.0).where(un_lag.notna()).rolling(20, min_periods=10).mean()
        amt20 = amt.rolling(20, min_periods=10).mean()
        ok = (nav_sig.notna().cumsum() >= MIN_LIST_DAYS) & (amt20 >= LIQ_MIN_YI).fillna(False)
        ok &= (prem20 <= PREM_CAP).fillna(False)

        rel_nav = nav_sig / hs
        rs120_q, rs20_q = rel_nav / rel_nav.shift(120) - 1, rel_nav / rel_nav.shift(20) - 1
        sig = (W_LONG * _emp_pct(rs120_q, rs120_a_s) + W_SHORT * _emp_pct(rs20_q, rs20_a_s)) * 100
        sig_sub[k] = sig.where(ok)
        trk_ok[k] = ok.fillna(False)
        h_ret[k], h_gap[k] = ret, gap
        nav_rel_rs120[k] = rs120_q.where(ok)
        nav_rel_rs20[k] = rs20_q.where(ok)

    th = pd.read_parquet(os.path.join(CACHE_DIR, "theme_daily.parquet"))
    th["date"] = pd.to_datetime(th["date"])
    ret_t_all = th.pivot(index="date", columns="theme", values="ret_mv").reindex(cal).fillna(0.0)
    theme_pool = sorted(set(t for t in ret_t_all.columns if t != "其他" and any(ORIG_MAP.get(g) == t for g in ORIG_MAP)))
    rel_all = (1 + ret_t_all[theme_pool].loc[cal]).cumprod().div(hs, axis=0)
    rs120_t, rs20_t = rel_all / rel_all.shift(120) - 1, rel_all / rel_all.shift(20) - 1

    t_sig, t_rs20, t_rs120 = {}, {}, {}
    for g, members in Q_GROUPS.items():
        rs120_g = pd.concat([nav_rel_rs120[m] for m in members], axis=1).mean(axis=1)
        rs20_g = pd.concat([nav_rel_rs20[m] for m in members], axis=1).mean(axis=1)
        t_sig[g] = (W_LONG * _emp_pct(rs120_g, rs120_t) + W_SHORT * _emp_pct(rs20_g, rs20_t)) * 100
        t_rs20[g] = rs20_g * 100
        t_rs120[g] = rs120_g * 100

    return dict(
        extra_map={k: QD_META[k]["theme"] for k in OIL_EXTRA_KEYS},
        q_groups=Q_GROUPS,
        extra_sig_sub=pd.DataFrame(sig_sub, index=cal),
        extra_trk_ok=pd.DataFrame(trk_ok, index=cal),
        extra_hyb_ret=pd.DataFrame(h_ret, index=cal),
        extra_hyb_gap=pd.DataFrame(h_gap, index=cal),
        extra_t_sig=pd.DataFrame(t_sig, index=cal),
        extra_rs20_t=pd.DataFrame(t_rs20, index=cal),
        extra_rs120_t=pd.DataFrame(t_rs120, index=cal),
        cluster_map={k: m["cluster"] for k, m in QD_META.items()},
    )


def run_c_loop(sub_cal, fri_set, sig_t, sig_sub, a_tracks, trk_ok, sig_hk_group, sig_hk_track,
               rs20_t_disp, rs120_t_disp, hyb_ret, hyb_gap, cash_r, fast, bond_ret, bond_gap, bond_ma_ok,
               extra_map, q_groups, extra_sig_sub, extra_trk_ok, extra_hyb_ret, extra_hyb_gap,
               extra_t_sig, extra_rs20_t, extra_rs120_t, cluster_map):
    hyb_ret_all = pd.concat([hyb_ret, extra_hyb_ret], axis=1) if extra_hyb_ret is not None else hyb_ret
    hyb_gap_all = pd.concat([hyb_gap, extra_hyb_gap], axis=1) if extra_hyb_gap is not None else hyb_gap
    sig_sub_all = pd.concat([sig_sub, extra_sig_sub], axis=1) if extra_sig_sub is not None else sig_sub
    rs20_all = pd.concat([rs20_t_disp, extra_rs20_t], axis=1) if extra_rs20_t is not None else rs20_t_disp
    rs120_all = pd.concat([rs120_t_disp, extra_rs120_t], axis=1) if extra_rs120_t is not None else rs120_t_disp
    theme_names = list(sig_t.columns) + list(HK_GROUPS.keys()) + list(q_groups.keys())
    theme_tracks = {}
    for t in a_tracks:
        if ORIG_MAP.get(t):
            theme_tracks.setdefault(ORIG_MAP[t], []).append(t)
    for t, mt in (extra_map or {}).items():
        theme_tracks.setdefault(mt, []).append(t)
    for g, ts in HK_GROUPS.items():
        theme_tracks[g] = list(ts)
    for g, ts in (q_groups or {}).items():
        theme_tracks[g] = list(ts)

    w_cur, pend_w, cur_theme = {}, None, None
    r_list, w_hist, th_hist = [], [], []
    snap_fridays = []
    for dt in sub_cal:
        if pend_w is not None:
            turn = sum(abs(pend_w.get(g, 0) - w_cur.get(g, 0)) for g in set(pend_w) | set(w_cur)) / 2.0
            old_on = sum(wt * (float(bond_gap.loc[dt]) if g == "_BOND_" else 0.0 if g == "_CASH_" else float(hyb_gap_all.loc[dt, g])) for g, wt in w_cur.items())
            new_in = 0.0
            for g, wt in pend_w.items():
                if g == "_BOND_":
                    r_g, gp = float(bond_ret.loc[dt]), float(bond_gap.loc[dt])
                    new_in += wt * ((1 + r_g) / (1 + gp) - 1.0)
                elif g == "_CASH_":
                    continue
                else:
                    r_g, gp = float(hyb_ret_all.loc[dt, g]), float(hyb_gap_all.loc[dt, g])
                    new_in += wt * ((1 + r_g) / (1 + gp) - 1.0)
            rp = old_on + new_in + pend_w.get("_CASH_", 0.0) * float(cash_r.loc[dt]) - turn * COST * 2
            w_cur, pend_w = pend_w, None
        else:
            rp = 0.0
            for g, wt in w_cur.items():
                r_g = float(bond_ret.loc[dt]) if g == "_BOND_" else float(cash_r.loc[dt]) if g == "_CASH_" else float(hyb_ret_all.loc[dt, g])
                rp += wt * r_g
        r_list.append(rp)
        w_hist.append(dict(w_cur))
        th_hist.append(cur_theme)

        if dt in fri_set:
            row_t = sig_t.loc[dt].copy()
            if extra_t_sig is not None:
                for g in q_groups:
                    row_t[g] = float(extra_t_sig.loc[dt, g])
            for g, gs in HK_GROUPS.items():
                if all(bool(trk_ok.loc[dt, t]) for t in gs):
                    row_t[g] = float(sig_hk_group.loc[dt, g])
            row_t = row_t.reindex(theme_names).dropna()
            if len(row_t) == 0:
                pend_w = dict(w_cur)
                continue
            mx_t = float(row_t.max())
            tied_t = [t for t, v in row_t.items() if mx_t - float(v) <= 1e-6]
            raw_top1 = tied_t[0] if len(tied_t) == 1 else sorted(
                tied_t, key=lambda t: (-round(float(rs20_all.loc[dt, t]), 8), -round(float(rs120_all.loc[dt, t]), 8), t))[0]
            mt = cur_theme if (cur_theme in row_t.index and float(row_t[raw_top1] - row_t[cur_theme]) <= MAIN_BUF) else raw_top1
            buffered = (mt == cur_theme and mt != raw_top1)
            is_hk = mt in HK_GROUPS
            if is_hk:
                cand = [t for t in HK_GROUPS[mt] if bool(trk_ok.loc[dt, t])]
                row_s = sig_hk_track.loc[dt, cand].dropna()
                order_keys = list(row_s.sort_values(ascending=False).index)
            else:
                cand = list(theme_tracks.get(mt, []))
                cand = [t for t in cand if (t not in (extra_trk_ok.columns if extra_trk_ok is not None else [])) or bool(extra_trk_ok.loc[dt, t])]
                row_s = sig_sub_all.loc[dt, cand].dropna()
                order_keys = sorted(row_s.index, key=lambda k: (-round(float(row_s.loc[k]), 8), QD_META.get(k, {}).get("pref", 0), k))
            cur_theme = mt
            if len(row_s) == 0:
                pend_w = dict(w_cur)
                continue
            picked, seen_cl = [], set()
            for g in order_keys:
                cl = cluster_map.get(g, g) if cluster_map else g
                if cl in seen_cl:
                    continue
                seen_cl.add(cl)
                picked.append(g)
                if len(picked) == 2:
                    break
            s2 = row_s.loc[picked]
            w_base = {g: float(wt) for g, wt in zip(s2.index, SUB_WEIGHTS)}
            f_val = float(fast.loc[dt]) if pd.notna(fast.loc[dt]) else 0.0
            gm = 1.0 if f_val >= GATE_FULL_TH else (0.5 if f_val >= GATE_HALF_TH else 0.0)
            w_eq = {g: wt * gm for g, wt in w_base.items() if wt * gm > 1e-6}
            res_w = max(0.0, 1.0 - sum(w_eq.values()))
            w_new = dict(w_eq)
            b_ok = bool(bond_ma_ok.loc[dt])
            if res_w > 1e-6:
                w_new["_BOND_" if b_ok else "_CASH_"] = res_w
            snap_fridays.append(dict(
                date=dt, theme=mt, theme_score=float(row_t[mt]), raw_top1=raw_top1, top1_score=float(row_t[raw_top1]),
                buffered=bool(buffered), f_val=f_val, gm=gm, bond_ma_ok=b_ok, w_base=w_base, w_eq=w_eq,
                w_new=w_new, row_s=row_s, row_t=row_t,
            ))
            pend_w = w_new

    r_s = pd.Series(r_list, index=sub_cal)
    return r_s, pd.DataFrame(w_hist, index=sub_cal).fillna(0.0), pd.Series(th_hist, index=sub_cal), snap_fridays


def build_qdii_c_branch(ctx):
    cal, sub_cal, fri_set = ctx["cal"], ctx["sub_cal"], ctx["fri_set"]
    loop_common = dict(
        sub_cal=sub_cal, fri_set=fri_set, sig_t=ctx["sig_t"], sig_sub=ctx["sig_sub"], a_tracks=ctx["a_tracks"],
        trk_ok=ctx["trk_ok"], sig_hk_group=ctx["sig_hk_group"], sig_hk_track=ctx["sig_hk_track"],
        rs20_t_disp=ctx["rs20_t_disp"], rs120_t_disp=ctx["rs120_t_disp"], hyb_ret=ctx["hyb_ret"], hyb_gap=ctx["hyb_gap"],
        cash_r=ctx["cash_r"], fast=ctx["fast"], bond_ret=ctx["bond_ret"], bond_gap=ctx["bond_gap"], bond_ma_ok=ctx["bond_ma_ok"],
    )
    none_extras = dict(extra_map={}, q_groups={}, extra_sig_sub=None, extra_trk_ok=None,
                       extra_hyb_ret=None, extra_hyb_gap=None, extra_t_sig=None, extra_rs20_t=None,
                       extra_rs120_t=None, cluster_map=None)
    r0, _, _, _ = run_c_loop(**loop_common, **none_extras)
    if not np.allclose(r0.values, ctx["base_r_s"].values, atol=1e-12):
        raise RuntimeError("方案C引擎基线对齐校验失败")

    pk = prepare_qdii_inputs(ctx["d"], cal, ctx["a_tracks"])
    r_c, w_c, th_c, snaps = run_c_loop(**loop_common, **pk)
    perf_detail = ctx["perf_detail"]
    c_nav_full = (1 + r_c).cumprod()
    main_nav_full = (1 + ctx["base_r_s"]).cumprod()

    b_pos = int(np.where(sub_cal < pd.Timestamp(BRANCH_BASE_DATE))[0][-1])
    b_date = sub_cal[b_pos]
    b_next = sub_cal[b_pos + 1]
    branch_arr = []
    for i in range(len(sub_cal)):
        if i < b_pos:
            branch_arr.append(None)
        else:
            v = (main_nav_full.iloc[b_pos] * (c_nav_full.iloc[i] / c_nav_full.iloc[b_pos])) - 1.0
            branch_arr.append(round(float(v), 4))

    r_c_seg = r_c.loc[sub_cal > b_date]
    r_b_seg = ctx["base_r_s"].loc[sub_cal > b_date]
    c_st_21 = perf_detail((1 + r_c_seg).cumprod(), r_c_seg, r_c_seg.index)
    b_st_21 = perf_detail((1 + r_b_seg).cumprod(), r_b_seg, r_b_seg.index)
    c_st_full = perf_detail(c_nav_full, r_c, sub_cal)
    hs_nav = (ctx["d"]["b_nav"].reindex(sub_cal) / ctx["d"]["b_nav"].loc[sub_cal[0]])

    # 同期超额（对沪深300，比值法）与含QDII分叉回撤序列（%）
    ex_cum_c = round(float(((1 + r_c_seg).cumprod().iloc[-1] / (1 + ctx["d"]["hs_ser"].pct_change().fillna(0.0).loc[r_c_seg.index]).cumprod().iloc[-1]) - 1) * 100, 2)
    ex_cum_b = round(float(((1 + r_b_seg).cumprod().iloc[-1] / (1 + ctx["d"]["hs_ser"].pct_change().fillna(0.0).loc[r_b_seg.index]).cumprod().iloc[-1]) - 1) * 100, 2)
    c_st_21["ex_cum"] = ex_cum_c
    b_st_21["ex_cum"] = ex_cum_b
    c_st_full["ex_cum"] = round(float(c_nav_full.iloc[-1] / hs_nav.iloc[-1] - 1) * 100, 2)
    hs_r = ctx["d"]["hs_ser"].pct_change().fillna(0.0)
    hs_st_21 = perf_detail((1 + hs_r.loc[r_c_seg.index]).cumprod(), hs_r.loc[r_c_seg.index], r_c_seg.index)
    hs_st_full = perf_detail((1 + hs_r.loc[sub_cal]).cumprod(), hs_r.loc[sub_cal], sub_cal)
    base_st_full = perf_detail(main_nav_full, ctx["base_r_s"], sub_cal)
    for st_d, hs_d in ((c_st_21, hs_st_21), (b_st_21, hs_st_21), (c_st_full, hs_st_full), (base_st_full, hs_st_full)):
        st_d["ex_ann"] = round(float(((1 + st_d["cagr"] / 100.0) / (1 + hs_d["cagr"] / 100.0)) - 1) * 100, 2)

    branch_ex, branch_dd = [], []
    for i in range(len(sub_cal)):
        if i < b_pos:
            branch_ex.append(None)
            branch_dd.append(None)
        else:
            bn = main_nav_full.iloc[b_pos] * (c_nav_full.iloc[i] / c_nav_full.iloc[b_pos])
            branch_ex.append(round(float(bn / hs_nav.iloc[i] - 1), 4))
            pk_so_far = max(main_nav_full.iloc[b_pos] * (c_nav_full.iloc[j] / c_nav_full.iloc[b_pos]) for j in range(b_pos, i + 1))
            branch_dd.append(round(float((bn / pk_so_far - 1) * 100), 4))

    def label_of(k):
        if k in QD_META:
            return QD_META[k]["group"], QD_META[k]["label"], QD_META[k]["code"]
        return k, ctx["short_etf"][k], ctx["etf_of"][k]

    def target_picks_of(wn, wb, rs):
        out = []
        for g, wt in sorted(wn.items(), key=lambda kv: -kv[1]):
            if g in ("_BOND_", "_CASH_") or wt <= 1e-6:
                continue
            grp, lbl, code = label_of(g)
            out.append(dict(group=grp, label=lbl, weight=int(round(wt * 100)), base_weight=int(round(wb.get(g, 0.0) * 100)),
                            src="ETF", code=code, score=round(float(rs.loc[g]), 1)))
        if wn.get("_BOND_", 0.0) > 1e-6:
            out.append(dict(group="国债", label="10年国债ETF", weight=int(round(wn["_BOND_"] * 100)), base_weight=0,
                            src="国债", code="511260.SH", score=None, is_bond=True))
        return out

    picks_seq = [dict(signal_date=str(sp["date"].date()), target_picks=target_picks_of(sp["w_new"], sp["w_base"], sp["row_s"]))
                 for sp in snaps]

    last = snaps[-1]
    w_new, w_base = last["w_new"], last["w_base"]
    picks_all = target_picks_of(w_new, w_base, last["row_s"])
    eq_picks = [p for p in picks_all if not p.get("is_bond")]
    cash_w = int(round(w_new.get("_CASH_", 0.0) * 100))
    gm = last["gm"]

    changes = []
    prev_wn = None
    for sp in snaps:
        wn = sp["w_new"]
        diff = sum(abs(wn.get(k, 0.0) - (prev_wn or {}).get(k, 0.0)) for k in set(wn) | set(prev_wn or {})) if prev_wn is not None else 1.0
        if prev_wn is None or diff > 0.01:
            ps = []
            for g, wt in sorted(wn.items(), key=lambda kv: -kv[1]):
                if g in ("_BOND_", "_CASH_") or wt <= 1e-6:
                    continue
                grp, lbl, code = label_of(g)
                ps.append(dict(label=lbl, code=code, weight=int(round(wt * 100))))
            changes.append(dict(date=str(sp["date"].date()), theme=sp["theme"], theme_score=round(sp["theme_score"], 1),
                                picks=ps, bond_weight=int(round(wn.get("_BOND_", 0.0) * 100)),
                                cash_weight=int(round(wn.get("_CASH_", 0.0) * 100)),
                                gate_label="满仓" if sp["gm"] >= 0.99 else ("半仓" if sp["gm"] >= 0.25 else "空仓")))
        prev_wn = wn

    w_c_sub = w_c.loc[sub_cal > b_date]
    q_keys = list(QD_META.keys())
    q_days_21 = int((w_c_sub.reindex(columns=q_keys, fill_value=0.0).sum(axis=1) > 1e-6).sum())

    code_names = {m["code"]: m["label"] for m in QD_META.values()}
    code_names.update({ctx["etf_of"][k]: ctx["short_etf"][k] for k in ctx["short_etf"] if k in ctx["etf_of"]})
    return dict(
        label="本策略（含QDII）",
        signal_date=str(last["date"].date()),
        branch_base_date=str(b_date.date()), branch_start=str(b_next.date()),
        rules=dict(liq_min_yi=LIQ_MIN_YI, prem_cap=PREM_CAP, min_list_days=MIN_LIST_DAYS, nav_lag=NAV_LAG_DAYS),
        branch_bt=branch_arr, branch_ex=branch_ex, branch_dd=branch_dd, picks_seq=picks_seq,
        m2021=dict(c=c_st_21, base=b_st_21, q_days=q_days_21, trade_days=len(r_c_seg)),
        mfull=c_st_full, base_full=base_st_full, hs_full=hs_st_full,
        current=dict(theme=last["theme"], theme_score=round(last["theme_score"], 1),
                     gate_label="满仓" if gm >= 0.99 else ("半仓" if gm >= 0.25 else "空仓"),
                     gate_score=round(last["f_val"], 2), picks=eq_picks, all_picks=picks_all,
                     cash_weight=cash_w, bond_weight=int(round(w_new.get("_BOND_", 0.0) * 100))),
        switches=changes[-8:],
        code_names=code_names,
    )
