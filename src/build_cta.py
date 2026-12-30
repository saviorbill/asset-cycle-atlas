# -*- coding: utf-8 -*-
"""CTA 策略数据构建（前 8 名 精简版）→ web/cta.js

策略：20 日/10 日、55 日/20 日、120 日/60 日三组通道投票 · 120 日趋势效率比≥0.08 · 基差复合 · 周五按综合分优选 前 8 名（单板块≤2，
缓冲带+8）定方向与单位，仓位风控每日调整（周定方向、日频调敞口）。
回测与实盘执行口径一致：每日收盘确定目标敞口 → 下一交易日开盘价成交，含移仓成本、不计额外固定利息。
"""
import json
import os
import re
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR, APP_DATA  # noqa: E402
from exp_cta_enhance import load_continuous, load_carry_panel, WINDOWS  # noqa: E402
from exp_turtle_improved import donchian_state  # noqa: E402
from exp_turtle_cta import run_turtle, perf, COST  # noqa: E402

OUT = os.path.join(ROOT, "web", "cta.js")
STATE_FP = os.path.join(APP_DATA, "cta_paper_state.json")
TARGET_VOL = 0.20
TOP_K = 8
PER_SECTOR = 2
BUFFER = 8
VERSION = "top8_v1"
SYM_CN = {
    "AU.SHF": "黄金", "AG.SHF": "白银", "CU.SHF": "沪铜", "AL.SHF": "沪铝", "ZN.SHF": "沪锌",
    "RB.SHF": "螺纹钢", "BU.SHF": "沥青", "RU.SHF": "橡胶", "I.DCE": "铁矿石", "J.DCE": "焦炭",
    "JM.DCE": "焦煤", "L.DCE": "塑料", "A.DCE": "豆一", "M.DCE": "豆粕", "Y.DCE": "豆油",
    "P.DCE": "棕榈油", "C.DCE": "玉米", "LH.DCE": "生猪", "MA.ZCE": "甲醇", "SR.ZCE": "白糖",
    "TA.ZCE": "PTA", "CF.ZCE": "棉花", "LC.GFE": "碳酸锂", "PS.GFE": "多晶硅", "SC.INE": "原油",
}


def next_trading_day(d):
    """下一个交易日（跳过周末；遇节假日由成交时的 after=df[df.index>=ex_d] 兜底到首个有行情的交易日）。"""
    nxt = d + pd.Timedelta(days=1)
    while nxt.dayofweek >= 5:
        nxt += pd.Timedelta(days=1)
    return nxt.strftime("%Y-%m-%d")


def compute_cta(data, carry, target_vol=TARGET_VOL):
    latest_day = max(df.index.max() for df in data.values())
    cal = pd.DatetimeIndex(sorted(set().union(*[set(d.index) for d in data.values()])))
    cal = cal[(cal >= "2011-06-01") & (cal <= latest_day)]
    rets = pd.DataFrame(0.0, index=cal, columns=data.keys())
    signed_units = pd.DataFrame(0.0, index=cal, columns=data.keys())
    raw_w = pd.DataFrame(0.0, index=cal, columns=data.keys())
    scores = pd.DataFrame(0.0, index=cal, columns=data.keys())
    traded = pd.DataFrame(False, index=cal, columns=data.keys())
    sec_map = {k: k.split("_")[0] for k in data}
    sig_rows = []

    for k, df in data.items():
        ens = sum(donchian_state(df, wi, wo) for wi, wo in WINDOWS)
        conv = (ens / 3.0).where((ens / 3.0).abs() >= 0.5, 0.0)
        er120 = df.a_close.diff(120).abs() / df.a_close.diff().abs().rolling(120).sum()
        unit_frac = (0.01 / df.atr_pct.fillna(0.02)).clip(upper=0.25)
        u = (conv.abs() * unit_frac).clip(upper=1.0)
        ok = er120 >= 0.08
        prev_sign = np.sign(u.shift(1).fillna(0))
        u = u.where(ok | (np.sign(u) == prev_sign), 0.0)
        sym = k.split("_", 1)[1]
        cy = carry.get(sym, pd.Series(dtype=float)).reindex(df.index).ffill() if sym in carry else pd.Series(np.nan, index=df.index)
        same_dir = (np.sign(cy) == np.sign(conv)) | (cy.abs() < 0.01)
        u = u.where(same_dir, u * 0.5)
        signed_units[k] = (np.sign(conv) * u).shift(1).reindex(cal).ffill().fillna(0.0)
        raw_w[k] = u.abs().reindex(cal).ffill().fillna(0.0)
        scores[k] = (conv.abs() * er120.fillna(0).clip(lower=0) * same_dir.map({True: 1.2, False: 0.8})).shift(1).fillna(0.0)
        traded[k] = pd.Series(cal.isin(df.index), index=cal)
        c_last = float(conv.iloc[-1])
        u_last = float(u.iloc[-1])
        dir_s = "多" if c_last > 0 else ("空" if c_last < 0 else "空仓")
        if u_last == 0 and c_last != 0:
            dir_s = "观察"
        sig_rows.append(dict(sym=sym, name_cn=SYM_CN.get(sym, sym), sector=sec_map[k], dir=dir_s, votes=int(abs(ens.iloc[-1])),
                             base_weight=u_last, score=float(scores[k].iloc[-1]),
                             atr=round(float(df.atr_pct.iloc[-1]) * 100, 2),
                             er=round(float(er120.iloc[-1]), 3) if pd.notna(er120.iloc[-1]) else None,
                             carry=round(float(cy.iloc[-1]) * 100, 1) if pd.notna(cy.iloc[-1]) else None,
                             rank=None, in_pool=False, weight=0.0))

    # 周五优选 Top K（单板块≤PER_SECTOR，已持有者缓冲带+BUFFER）
    is_fri = cal.dayofweek == 4
    fri_pools = []
    for i in range(len(cal)):
        if not is_fri[i] and i > 0:
            keep = pd.Series([raw_w.iloc[i - 1][k] > 0 and signed_units.iloc[i][k] != 0 for k in data], index=data.keys())
            scale = keep.astype(float)
        else:
            row, sc = raw_w.iloc[i], scores.iloc[i]
            elig = sc[row > 0].sort_values(ascending=False)
            prev_held = [k for k in data if raw_w.iloc[i - 1][k] > 0 and signed_units.iloc[i][k] != 0]
            rank_pos = {k: r for r, k in enumerate(elig.index)}
            chosen = [k for k in prev_held if k in rank_pos and rank_pos[k] < TOP_K + BUFFER][:TOP_K]
            cnt = {}
            for k in chosen:
                cnt[sec_map[k]] = cnt.get(sec_map[k], 0) + 1
            for k in elig.index:
                if len(chosen) >= TOP_K:
                    break
                if k in chosen or signed_units.iloc[i][k] == 0:
                    continue
                s = sec_map[k]
                if cnt.get(s, 0) >= PER_SECTOR:
                    continue
                chosen.append(k)
                cnt[s] = cnt.get(s, 0) + 1
            scale = pd.Series(0.0, index=data.keys())
            scale.loc[chosen] = 1.0
            fri_pools.append((cal[i].strftime("%Y-%m-%d"),
                              {k: int(np.sign(signed_units.iloc[i][k])) for k in chosen}))
        if i == 0:
            scale[:] = 0.0
        signed_units.iloc[i] = signed_units.iloc[i] * scale
        raw_w.iloc[i] = raw_w.iloc[i] * scale

    # ===== 混合口径：方向/单位周度 + 风控日频 =====
    # 每周五收盘 → 下一交易日（周一）的 signed_units 冻结整周；
    # 板块预算 / 总敞口 / 目标波动（仓位风控）仍按每日数据重算。
    _lev = np.zeros(len(cal), dtype=int)
    _last = -1
    for _i in range(len(cal)):
        _lev[_i] = (_last + 1) if _last >= 0 else 0
        if is_fri[_i]:
            _last = _i
    _lev = np.clip(_lev, 0, len(cal) - 1)
    signed_units = signed_units.iloc[_lev].set_axis(cal)

    sec_risk = pd.DataFrame(0.0, index=cal, columns=["金属", "黑色", "能化", "农产", "新能源"])
    for k in data:
        sec_risk[sec_map[k]] = sec_risk[sec_map[k]] + raw_w[k]
    total_u = sec_risk.sum(axis=1).replace(0, np.nan)
    sec_scale = sec_risk.copy()
    for sc in sec_risk.columns:
        excess = sec_risk[sc] > total_u / 3.0
        sec_scale.loc[excess, sc] = (total_u[excess] / 3.0 / sec_risk.loc[excess, sc]).values
    sec_scale = sec_scale.fillna(1.0)
    for k in data:
        sec = sec_map[k]
        raw_w[k] = raw_w[k] * sec_scale[sec]
        rets[k] = signed_units[k] * sec_scale[sec] * data[k].a_close.pct_change(fill_method=None).reindex(cal).fillna(0)

    gross = raw_w.sum(axis=1)
    scale_cap = np.where(gross > 3.5, 3.5 / gross.replace(0, np.nan), 1.0)
    vol_scale = (target_vol / (rets.mul(scale_cap, axis=0).sum(axis=1).ewm(halflife=20).std().shift(1) * np.sqrt(244)).replace(0, np.nan)).clip(upper=2.5).fillna(1.0)
    # 目标敞口：T 日收盘后确定（与模拟盘挂单 weights_now 同源），T+1 日开盘执行
    exposure = pd.DataFrame({k: signed_units[k] * sec_scale[sec_map[k]] * scale_cap * vol_scale for k in data})

    # 日度精确回测（保留周定方向、日频调敞口；T 收盘目标敞口 → T+1 开盘成交；含移仓成本；不额外加固定利息）
    from config import DATA_DIR as _DD
    cmd_dir = os.path.join(_DD, "ml_data", "cmdty")
    roll_flag = pd.DataFrame(False, index=cal, columns=list(data.keys()))
    for k in data:
        sym = k.split("_", 1)[1]
        mp_fp = os.path.join(cmd_dir, "map_%s.parquet" % sym)
        if os.path.exists(mp_fp):
            mp = pd.read_parquet(mp_fp)
            mp["dt"] = pd.to_datetime(mp["trade_date"].astype(str))
            mc = mp.sort_values("dt").drop_duplicates("dt").set_index("dt")["mapping_ts_code"].reindex(cal).ffill()
            roll_flag[k] = (mc != mc.shift(1)).fillna(False)

    a_open_df = pd.DataFrame({k: data[k]["a_open"].reindex(cal) for k in data})
    a_close_df = pd.DataFrame({k: data[k]["a_close"].reindex(cal) for k in data})
    on_gap = (a_open_df / a_close_df.shift(1) - 1.0).fillna(0.0)
    in_ret = (a_close_df / a_open_df - 1.0).fillna(0.0)

    # exposure[i] 由截至 i-1 日的数据计算（signed_units 与 vol_scale 均已 shift(1)），在 i 日开盘执行
    cols_k = list(data.keys())
    e_prev = np.zeros(len(cols_k))   # 昨日收盘后的持仓权重
    daily_ret_list = []
    for i, d in enumerate(cal):
        r_on_vec = on_gap.loc[d].values
        port_on = float(np.dot(e_prev, r_on_vec))   # 旧持仓吃隔夜跳空
        e_target = exposure.iloc[i].values          # 今日开盘执行的目标敞口
        turn = float(np.abs(e_target - e_prev * (1.0 + r_on_vec)).sum())
        roll_turn = float(np.abs(e_target[roll_flag.loc[d].values]).sum()) if i > 0 else 0.0
        r_in_vec = in_ret.loc[d].values
        r_in = float(np.dot(e_target, r_in_vec))     # 新目标敞口吃开盘到收盘收益
        daily_ret_list.append(port_on + r_in - turn * COST - roll_turn * COST)
        # 收盘后持仓权重随日内收益漂移
        e_prev = e_target * (1.0 + r_in_vec) / max(1e-9, 1.0 + r_in)
    daily_ret = pd.Series(daily_ret_list, index=cal)
    daily_ret = pd.Series(daily_ret_list, index=cal)

    # 当前截面（最新交易日，日频）：前 8 名 名单与权重
    last_d = cal[-1]
    chosen_last = [k for k in data if raw_w.loc[last_d, k] > 0]
    # 按综合分排序赋名次
    chosen_sorted = sorted(chosen_last, key=lambda k: -scores.loc[last_d, k])
    last_vs = float(vol_scale.iloc[-1])
    last_ss = {sec: float(sec_scale.iloc[-1][sec]) for sec in sec_scale.columns}
    weights_now = {}
    for r in sig_rows:
        k = [kk for kk in data if kk.endswith(r["sym"])][0]
        if k in chosen_sorted:
            r["rank"] = chosen_sorted.index(k) + 1
            r["in_pool"] = True
            r["dir"] = "多" if signed_units.loc[last_d, k] > 0 else "空"
            w_signed = float(exposure.loc[last_d, k])   # 与回测目标敞口完全一致（含板块预算、总敞口上限与目标波动缩放）
            r["weight"] = round(abs(w_signed) * 100, 1)
            weights_now[k] = w_signed
        else:
            r["weight"] = 0.0
    live_snap = (latest_day.strftime("%Y-%m-%d"),
                 {k: int(np.sign(signed_units.iloc[-1][k])) for k in chosen_last if signed_units.iloc[-1][k] != 0})
    if fri_pools and fri_pools[-1][0] == live_snap[0]:
        fri_pools[-1] = live_snap
    else:
        fri_pools.append(live_snap)
    return daily_ret, sig_rows, weights_now, latest_day, fri_pools[-3:]


def max_uw(nav):
    uw = mx = 0
    for v in (nav < nav.cummax()).values:
        uw = uw + 1 if v else 0
        mx = max(mx, uw)
    return int(mx)


def update_paper(data, weights_now, sig_rows, latest_day):
    """每日收盘出信号、下一交易日开盘成交的模拟盘（日频调仓）。"""
    old = json.loads(open(STATE_FP).read()) if os.path.exists(STATE_FP) else {}
    if old.get("version") != VERSION:
        old = dict(version=VERSION, nav=1.0, date=None, weights={}, history=[], pending=None, trades=[])
    nav = float(old["nav"])
    hist = old["history"]
    pending = old.get("pending")
    pos = old.get("weights", {})
    last_d = pd.Timestamp(old["date"]) if old.get("date") else None
    exec_d = next_trading_day(latest_day)

    # 已有持仓：结算 last_d → latest_day
    if pos and last_d is not None and latest_day > last_d:
        ret_p = 0.0
        for k, w in pos.items():
            df = data[k]
            p0, p1 = df.a_close.asof(last_d), df.a_close.asof(latest_day)
            if np.isfinite(p0) and np.isfinite(p1) and p0 > 0:
                ret_p += w * (p1 / p0 - 1.0)
        nav *= (1 + ret_p)
        if not hist or hist[-1]["d"] != latest_day.strftime("%Y-%m-%d"):
            hist.append(dict(d=latest_day.strftime("%Y-%m-%d"), nav=round(nav, 4)))
        last_d = latest_day

    # 待执行单到期：按下周一开盘价成交
    if pending and latest_day >= pd.Timestamp(pending["exec_date"]):
        ex_d = pd.Timestamp(pending["exec_date"])
        new_pos, trades = {}, []
        for k, w in pending["weights"].items():
            df = data[k]
            # 开盘价成交：若当日无行情则取其后首个交易日开盘
            after = df[df.index >= ex_d]
            if after.empty:
                continue
            d_exec = after.index[0]
            p_open, p_close = float(after.a_open.iloc[0]), float(after.a_close.iloc[-1])
            # 记录从开盘到最新收盘的浮动盈亏，供后续净值结算
            ret_hold = (p_close / p_open - 1.0) if p_open > 0 else 0.0
            new_pos[k] = w
            trades.append(dict(d=d_exec.strftime("%Y-%m-%d"), sym=k.split("_", 1)[1],
                               dir="多" if w > 0 else "空", weight=round(abs(w) * 100, 1), px=round(p_open, 2)))
            # 暂存开盘基准，用于首次结算
            old.setdefault("entry_px", {})[k] = (d_exec.strftime("%Y-%m-%d"), ret_hold)
        # 首次结算：扣除调仓双边换手成本（与回测口径一致），并从开盘到最新收盘计收益
        if ex_d <= latest_day:
            old_w_map = old.get("weights", {}) or {}
            turn_abs = sum(abs(float(new_pos.get(k, 0.0)) - float(old_w_map.get(k, 0.0))) for k in set(new_pos) | set(old_w_map))
            r0 = sum(old["entry_px"].get(k, (None, 0))[1] * w for k, w in new_pos.items()) - turn_abs * COST
            nav *= (1 + r0)
            if not hist or hist[-1]["d"] != latest_day.strftime("%Y-%m-%d"):
                hist.append(dict(d=latest_day.strftime("%Y-%m-%d"), nav=round(nav, 4)))
            old.pop("entry_px", None)
            pos = new_pos
            pending = None
            last_d = latest_day

    # 生成下一交易日待执行调仓单（目标与当前持仓有实质差异时）
    changed = (set(pos.keys()) != set(weights_now.keys())) or any(
        abs(pos.get(k, 0) - weights_now.get(k, 0)) > 0.005 for k in set(pos) | set(weights_now))
    # 未成交挂单若目标权重与新模型目标不一致（如波动预算调整），按新模型目标刷新，历史净值与持仓不动
    if pending is not None and latest_day < pd.Timestamp(pending["exec_date"]):
        p_diff = any(abs(float(pending["weights"].get(k, 0)) - float(weights_now.get(k, 0))) > 0.005 for k in set(pending["weights"]) | set(weights_now))
        if p_diff:
            pending["weights"] = dict(weights_now)
            pending["note"] = "调仓 " + "、".join(
                "%s%s" % (SYM_CN.get(k.split("_", 1)[1], k.split("_", 1)[1].split(".")[0]), "多" if w > 0 else "空")
                for k, w in sorted(weights_now.items(), key=lambda x: -abs(x[1])))
    if pending is None and (changed or (not pos and weights_now)):
        note = ("建仓 " if not pos else "调仓 ") + "、".join(
            "%s%s" % (SYM_CN.get(k.split("_", 1)[1], k.split("_", 1)[1].split(".")[0]), "多" if w > 0 else "空")
            for k, w in sorted(weights_now.items(), key=lambda x: -abs(x[1])))
        pending = dict(exec_date=exec_d, note=note, weights=weights_now)

    state = dict(version=VERSION, nav=round(nav, 4),
                 date=last_d.strftime("%Y-%m-%d") if last_d is not None else None,
                 weights=pos, pending=pending, history=hist,
                 trades=old.get("trades", []))
    json.dump(state, open(STATE_FP, "w"), ensure_ascii=False, indent=1)
    return dict(nav=round(nav, 4), start=state["date"] or "待建仓", history=hist,
                pending=pending, positions=pos, trades=state["trades"])


def main():
    data = load_continuous()
    carry = load_carry_panel()
    daily_ret, sig_rows, weights_now, latest_day, pool_history = compute_cta(data, carry, TARGET_VOL)
    r0, _, _ = run_turtle(data, pyramid=True, long_short=True)

    alloc = json.loads(re.search(r"window.WAW.alloc=(\{.*\});",
                                 open(os.path.join(ROOT, "web", "alloc.js")).read(), re.S).group(1))
    # 首屏与主图：2012 年起全期回测口径（目标波动 20%）
    dd = daily_ret.loc["2012-01-01":].dropna()
    dates = [d.strftime("%Y-%m-%d") for d in dd.index]
    cum_cta = [round(float(x), 4) for x in ((1 + dd).cumprod() - 1).values]
    r0_d = r0.reindex(dd.index).fillna(0.0)
    cum_s2 = [round(float(x), 4) for x in ((1 + r0_d).cumprod() - 1).values]
    p_full = perf(dd)
    p_turtle_full = perf(r0_d.loc[dd.index])
    nav_full = (1 + dd).cumprod()
    mm_full = (1 + dd).resample("ME").prod() - 1
    stats = dict(cagr=p_full["cagr"], sharpe=p_full["sharpe"], sortino=p_full["sortino"],
                 mdd=p_full["mdd"], vol=p_full["vol"], calmar=round(p_full["cagr"] / abs(p_full["mdd"]), 2),
                 max_uw=max_uw(nav_full), month_win=round(float((mm_full > 0).mean()) * 100, 1))
    classic_full_stats = dict(cagr=p_turtle_full["cagr"], sharpe=p_turtle_full["sharpe"], mdd=p_turtle_full["mdd"], vol=p_turtle_full["vol"])

    # 下方对比表：同区间口径（2017-01-23 起，与轮动基准共同有效起点；缺失区间不做 fillna(0)）
    wk_idx = pd.to_datetime(alloc["backtest"]["dates"])
    alloc_nav = (1.0 + pd.Series(alloc["backtest"]["gated"], index=wk_idx, dtype=float)).dropna().sort_index()
    wk_alloc = alloc_nav.pct_change(fill_method=None).dropna()
    wk_cta = (1 + daily_ret).resample("W-FRI").prod() - 1
    blend_wk = (0.5 * wk_alloc + 0.5 * wk_cta.reindex(wk_alloc.index)).dropna()
    first_f = blend_wk.index[0]
    r0_full = r0.reindex(daily_ret.index)
    b_nav_wk = (1 + blend_wk).cumprod()
    b_nav_d = b_nav_wk.reindex(daily_ret.index.union(b_nav_wk.index)).ffill().reindex(daily_ret.index)
    b_ret_d = b_nav_d.pct_change(fill_method=None)
    idx17 = daily_ret.loc[first_f:].dropna().index.intersection(b_ret_d.loc[first_f:].dropna().index).intersection(r0_full.loc[first_f:].dropna().index)
    r_c17, r_b17, r_t17 = daily_ret.loc[idx17], b_ret_d.loc[idx17], r0_full.loc[idx17]
    def p_stat(r):
        d = perf(r)
        return dict(cagr=d["cagr"], sharpe=d["sharpe"], mdd=d["mdd"], vol=d["vol"])
    st17 = p_stat(r_c17)
    b_st17 = p_stat(r_b17)
    t_st17 = p_stat(r_t17)
    b_series_d = pd.Series(np.nan, index=daily_ret.index)
    b_series_d.loc[idx17] = ((1 + r_b17).cumprod() - 1.0).values
    cum_blend = [None if pd.isna(x) else round(float(x), 4) for x in b_series_d.loc[dd.index].values]

    yearly = []
    for y, grp in dd.groupby(dd.index.year):
        if len(grp) >= 20:
            row_y = dict(year=int(y), ret=round(float(((1 + grp).prod() - 1) * 100), 1))
            if y >= int(first_f.year):
                bw = blend_wk[blend_wk.index.year == y]
                row_y["blend"] = round(float(((1 + bw).prod() - 1) * 100), 1) if len(bw) >= 10 else None
            else:
                row_y["blend"] = None
            yearly.append(row_y)

    paper = update_paper(data, weights_now, sig_rows, latest_day)
    payload = dict(
        asof=latest_day.strftime("%Y-%m-%d"), target_vol=int(TARGET_VOL * 100),
        dates=dates, bt_window=dict(start=dates[0], end=dates[-1], common_start=str(idx17[0].date())),
        backtest=dict(cta=cum_cta, blend50=cum_blend, classic=cum_s2,
                      stats=stats, bt2017=st17, classic_stats=t_st17, classic_full_stats=classic_full_stats, yearly=yearly),
        signals=sig_rows, blend_stats=b_st17, pool_history=pool_history,
        universe=(pd.read_csv(os.path.join(APP_DATA, "cta_universe.csv")).to_dict("records")
                  if os.path.exists(os.path.join(APP_DATA, "cta_universe.csv")) else []),
        paper=paper,
        method="25 个商品期货主力连续复权 · 20 日/10 日、55 日/20 日、120 日/60 日三组通道投票（≥2 通道同向开仓）· 120 日趋势效率比≥0.08 趋势过滤 · "
               "基差同向满仓/反向半仓 · 周五按综合分优选 前 8 名（单板块≤2、缓冲带+8）并确定下周方向与单位 · "
               "板块敞口≤1/3 · 组合目标波动 20%（总敞口≤3.5 倍）按日调整 · 每日收盘定目标敞口、下一交易日开盘成交 · 含移仓与双边万四成本。",
    )
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("/* generated by src/build_cta.py */\nwindow.WAW = window.WAW || {};\nwindow.WAW.cta=")
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")
    print("CTA Top8 数据 → %s（%.0f KB）" % (OUT, os.path.getsize(OUT) / 1024))
    print("回测 stats:", stats)
    print("下一交易日待执行:", paper["pending"]["exec_date"] if paper["pending"] else None,
          [(r["rank"], r["sym"], r["dir"], r["weight"]) for r in sig_rows if r["in_pool"]])


if __name__ == "__main__":
    main()
