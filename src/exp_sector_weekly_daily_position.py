# -*- coding: utf-8 -*-
"""实验：周频板块主线 + 日频市场状态仓位修正（只读，不改正式策略）。"""
import os, sys, json
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

import build_sector_strat as S
from sector_clean_data import load_clean_inputs, ORIG_MAP, HK_GROUPS, load_fed_signal, load_bond_series

COST = S.COST
W_LONG, W_SHORT = S.W_LONG, S.W_SHORT
SUB_WEIGHTS = S.SUB_WEIGHTS
MAIN_BUF = S.MAIN_BUF
GATE_FULL_TH = S.GATE_FULL_TH
GATE_HALF_TH = S.GATE_HALF_TH
BOND_MA_N = S.BOND_MA_N


def perf_from_rets(r):
    r = pd.Series(r).dropna()
    if len(r) < 20:
        return None
    nav = (1 + r).cumprod()
    yrs = len(r) / 244.0
    cagr = nav.iloc[-1] ** (1 / yrs) - 1
    vol = r.std() * np.sqrt(244)
    sharpe = r.mean() * 244 / vol if vol > 0 else None
    dd = nav / nav.cummax() - 1
    mdd = dd.min()
    uw = mx = 0
    for v in (dd < -1e-12).values:
        uw = uw + 1 if v else 0
        mx = max(mx, uw)
    calmar = cagr / abs(mdd) if mdd < 0 else None
    m = (1 + r).resample('ME').prod() - 1
    month_win = (m > 0).mean() * 100 if len(m) else None
    return dict(cagr=cagr*100, vol=vol*100, sharpe=sharpe, mdd=mdd*100, calmar=calmar, max_uw=int(mx), month_win=month_win)


def build_common():
    d = load_clean_inputs(update=False)
    cal = d["cal"]
    sub_cal = cal[cal >= "2017-01-06"]

    th = pd.read_parquet(os.path.join(S.CACHE_DIR, "theme_daily.parquet"))
    th["date"] = pd.to_datetime(th["date"])
    ret_t_all = th.pivot(index="date", columns="theme", values="ret_mv").reindex(cal).fillna(0.0)
    theme_pool = sorted(t for t in ret_t_all.columns if t != "其他" and any(ORIG_MAP.get(g) == t for g in ORIG_MAP))
    theme_pool = sorted(set(theme_pool))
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
    sig_hk_group = pd.DataFrame({g: (W_LONG * S._emp_pct(rs120_hg[g], rs120_a_t) + W_SHORT * S._emp_pct(rs20_hg[g], rs20_a_t)) * 100
                                 for g in HK_GROUPS}, index=cal)
    rs120_a_s, rs20_a_s = rel_sub_a / rel_sub_a.shift(120) - 1, rel_sub_a / rel_sub_a.shift(20) - 1
    rel_sub_hk = d["piv_sig"][hk_tracks].div(d["hs_ser"], axis=0)
    rs120_hk, rs20_hk = rel_sub_hk / rel_sub_hk.shift(120) - 1, rel_sub_hk / rel_sub_hk.shift(20) - 1
    sig_hk_track_raw = pd.DataFrame({t: (W_LONG * S._emp_pct(rs120_hk[t], rs120_a_s) + W_SHORT * S._emp_pct(rs20_hk[t], rs20_a_s)) * 100
                                     for t in hk_tracks}, index=cal)

    fed = load_fed_signal(cal)
    s1_daily = fed["s1_daily"] if fed is not None else pd.Series(False, index=cal)
    trk_ok = pd.DataFrame(False, index=cal, columns=hk_tracks)
    mdf_idx = d["mdf"].set_index("track")
    for t in hk_tracks:
        ld = pd.to_datetime(str(mdf_idx.loc[t, "list_date"]))
        pos = cal.searchsorted(ld)
        t_start = cal[min(pos + 60, len(cal) - 1)]
        trk_ok[t] = s1_daily & (cal >= t_start)
    sig_hk_track = sig_hk_track_raw.where(trk_ok)

    bond_ret, bond_gap, bond_close = load_bond_series(cal)
    bond_ma_ok = (bond_close.ffill() > bond_close.ffill().rolling(BOND_MA_N).mean()).fillna(False)
    bond_ret = bond_ret.fillna(0.0)
    bond_gap = bond_gap.fillna(0.0)

    return dict(d=d, cal=cal, sub_cal=sub_cal, sig_t=sig_t, a_tracks=a_tracks,
                hk_tracks=hk_tracks, sig_sub=sig_sub, sig_hk_group=sig_hk_group,
                sig_hk_track=sig_hk_track, trk_ok=trk_ok, bond_ret=bond_ret,
                bond_gap=bond_gap, bond_ma_ok=bond_ma_ok)


def compute_theme_target(c, dt, cur_theme):
    row_t = c["sig_t"].loc[dt].copy()
    for g, gs in HK_GROUPS.items():
        if all(bool(c["trk_ok"].loc[dt, t]) for t in gs):
            row_t[g] = float(c["sig_hk_group"].loc[dt, g])
    row_t = row_t.dropna()
    if len(row_t) == 0:
        return None, cur_theme
    mx_t = float(row_t.max())
    tied_t = [t for t, v in row_t.items() if mx_t - float(v) <= 1e-6]
    raw_top1 = tied_t[0] if len(tied_t) == 1 else sorted(tied_t)[0]
    mt = raw_top1
    if cur_theme in row_t.index and float(row_t[raw_top1] - row_t[cur_theme]) <= MAIN_BUF:
        mt = cur_theme
    if mt in HK_GROUPS:
        cand = [t for t in HK_GROUPS[mt] if bool(c["trk_ok"].loc[dt, t])]
        row_s = c["sig_hk_track"].loc[dt, cand].dropna()
    else:
        cand = [g for g in c["a_tracks"] if ORIG_MAP.get(g) == mt]
        row_s = c["sig_sub"].loc[dt, cand].dropna()
    if len(row_s) == 0:
        return None, mt
    s = row_s.sort_values(ascending=False).head(2)
    return list(s.index), mt


def scale_weights_by_gate(w_base, gm, b_ok):
    w_eq = {g: wt * gm for g, wt in w_base.items() if wt * gm > 1e-6}
    res_w = max(0.0, 1.0 - sum(w_eq.values()))
    w_new = dict(w_eq)
    if res_w > 1e-6:
        w_new["_BOND_" if b_ok else "_CASH_"] = res_w
    return w_new


def gate_step(f):
    return 1.0 if f >= GATE_FULL_TH else (0.5 if f >= GATE_HALF_TH else 0.0)


def gate_linear(f):
    # 连续仓位函数：F 越高仓位越高，限制在 [0,1]
    x = (f + 0.8) / 0.9
    return float(np.clip(x, 0.0, 1.0))


def run_model(c, mode='weekly', pos_func=None):
    d = c["d"]
    sub_cal = c["sub_cal"]
    _wk = pd.Series(sub_cal, index=sub_cal).resample("W-FRI").last().dropna()
    fri = [pd.Timestamp(v) for k, v in _wk.items() if k <= sub_cal[-1]]
    fri_set = set(fri)

    w_cur, pend_w, cur_theme = {}, None, None
    base_w = {}
    r_list, turn_list = [], []
    rebal = 0
    gm_prev = 1.0

    for dt in sub_cal:
        # 目标结构只在周频更新
        if dt in fri_set:
            picks, mt = compute_theme_target(c, dt, cur_theme)
            if picks is not None:
                cur_theme = mt
                base_w = {g: wt for g, wt in zip(picks, SUB_WEIGHTS)}

        # 仓位修正
        f_val = float(d["fast"].loc[dt]) if pd.notna(d["fast"].loc[dt]) else 0.0
        if mode == 'weekly':
            gm = gate_step(f_val)
        elif mode == 'daily_step':
            gm = gate_step(f_val)
        elif mode == 'daily_linear':
            gm = pos_func(f_val) if pos_func else gate_linear(f_val)
        else:
            gm = 1.0
        b_ok = bool(c["bond_ma_ok"].loc[dt])
        w_new = scale_weights_by_gate(base_w, gm, b_ok) if base_w else {}

        # 执行：周频版仅周五挂下一交易日；日频版每日修正
        execute = (dt in fri_set) if mode == 'weekly' else True
        if execute and w_new:
            turn = sum(abs(w_new.get(g, 0) - w_cur.get(g, 0)) for g in set(w_new) | set(w_cur)) / 2.0
            old_on = sum(wt * (float(c["bond_gap"].loc[dt]) if g == "_BOND_" else 0.0 if g == "_CASH_" else float(d["hyb_gap"].loc[dt, g])) for g, wt in w_cur.items())
            new_in = 0.0
            for g, wt in w_new.items():
                if g == "_BOND_":
                    r_g, gp = float(c["bond_ret"].loc[dt]), float(c["bond_gap"].loc[dt])
                    new_in += wt * ((1 + r_g) / (1 + gp) - 1.0)
                elif g == "_CASH_":
                    continue
                else:
                    r_g, gp = float(d["hyb_ret"].loc[dt, g]), float(d["hyb_gap"].loc[dt, g])
                    new_in += wt * ((1 + r_g) / (1 + gp) - 1.0)
            rp = old_on + new_in + w_new.get("_CASH_", 0.0) * float(d["cash_r"].loc[dt]) - turn * COST * 2
            w_cur = w_new
            pend_w = None
            turn_list.append(turn)
            if abs(gm - gm_prev) > 1e-9 or turn > 0.005:
                rebal += 1
            gm_prev = gm
        else:
            rp = 0.0
            for g, wt in w_cur.items():
                r_g = float(c["bond_ret"].loc[dt]) if g == "_BOND_" else float(d["cash_r"].loc[dt]) if g == "_CASH_" else float(d["hyb_ret"].loc[dt, g])
                rp += wt * r_g
        r_list.append(rp)

    r = pd.Series(r_list, index=sub_cal)
    p = perf_from_rets(r)
    p['turnover'] = float(np.mean(turn_list) * (52 if mode == 'weekly' else 244)) if turn_list else 0.0
    p['rebal_events'] = int(rebal)
    return r, p


def slice_perf(r, s, e=None):
    x = r.loc[(r.index >= s) & ((r.index <= e) if e else True)]
    return perf_from_rets(x)


def fmt(p):
    if not p:
        return 'NA'
    return "年化 %+7.2f%% | 波动 %6.2f%% | 夏普 %5.2f | 回撤 %+7.2f%% | 卡玛 %5.2f | 月胜率 %5.1f%%" % (
        p['cagr'], p['vol'], p['sharpe'], p['mdd'], p['calmar'], p['month_win'] if p['month_win'] is not None else float('nan'))


def main():
    c = build_common()
    rw, pw = run_model(c, mode='weekly')
    rd_step, pd_step = run_model(c, mode='daily_step')
    rd_lin, pd_lin = run_model(c, mode='daily_linear')

    print('='*120)
    print('实验：周频主线 + 日频仓位修正')
    print('数据区间: %s ~ %s' % (rw.index[0].date(), rw.index[-1].date()))
    print('='*120)

    windows = [
        ('全样本','2017-01-06',None),
        ('2017-2021','2017-01-06','2021-12-31'),
        ('2022-至今','2022-01-01',None),
        ('近5年','2021-12-29',None),
        ('近3年','2023-12-29',None),
    ]
    for name,s,e in windows:
        a=slice_perf(rw,s,e); b=slice_perf(rd_step,s,e); d=slice_perf(rd_lin,s,e)
        print('\n【%s】%s ~ %s' % (name,s,e or str(rw.index[-1].date())))
        print('  周频三档闸门     : %s' % fmt(a))
        print('  日频三档闸门     : %s' % fmt(b))
        print('  日频连续仓位     : %s' % fmt(d))
        if a and d:
            print('  连续-基准        : 年化 %+.2fpp | 夏普 %+.2f | 回撤 %+.2fpp' % (d['cagr']-a['cagr'], d['sharpe']-a['sharpe'], d['mdd']-a['mdd']))

    print('\n=== 汇总 ===')
    print('周频三档闸门 : %s | 年换手 %.2f | 修正/调仓事件 %d' % (fmt(pw), pw['turnover'], pw['rebal_events']))
    print('日频三档闸门 : %s | 年换手 %.2f | 修正/调仓事件 %d' % (fmt(pd_step), pd_step['turnover'], pd_step['rebal_events']))
    print('日频连续仓位 : %s | 年换手 %.2f | 修正/调仓事件 %d' % (fmt(pd_lin), pd_lin['turnover'], pd_lin['rebal_events']))

    print('\n=== 分年度收益 ===')
    for y in range(2017, rw.index[-1].year+1):
        a=rw[rw.index.year==y]; b=rd_step[rd_step.index.year==y]; d=rd_lin[rd_lin.index.year==y]
        if len(a)<20: continue
        ra=(1+a).prod()-1; rb=(1+b).prod()-1; rdv=(1+d).prod()-1
        print('%d: 基准 %+7.2f%% | 日频三档 %+7.2f%% | 日频连续 %+7.2f%% | 连续-基准 %+6.2fpp' % (y, ra*100, rb*100, rdv*100, (rdv-ra)*100))

    out = {
        'weekly_step': pw,
        'daily_step': pd_step,
        'daily_linear': pd_lin,
        'windows': {name: {'weekly_step': slice_perf(rw,s,e), 'daily_step': slice_perf(rd_step,s,e), 'daily_linear': slice_perf(rd_lin,s,e)} for name,s,e in windows}
    }
    fp = os.path.join(ROOT, 'cache', 'exp_sector_weekly_daily_position_result.json')
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    with open(fp, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print('\nSaved: %s' % fp)


if __name__ == '__main__':
    main()
