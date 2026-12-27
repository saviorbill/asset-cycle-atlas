# -*- coding: utf-8 -*-
"""股指期权策略（一种策略、三种触发方式）→ web/option.js

策略组合（本金 50 万，固定金额下注、不滚复利，次日结算价近似成交，成本 2 元/张 + 单边 2.5% 盘口价差冲击）：
  1. rebound     触发一·短线急跌反弹：5 日跌幅 ≤−6% → 15–45 天期 3% 虚值 Call，持有 3 个交易日（DTE≤15 提前平），每次 5%（25,000 元）
  2. panic_fix   触发二·急跌错杀修复：20 日跌幅 ≤−12% 且 250 日分位 ≤50% → 15–45 天期 5% 虚值 Call，持有 9 个交易日，每次 5%（25,000 元）
  3. lottery     触发三·底部低虚值埋伏：250 日分位 ≤5% 且 20 日跌 ≥5% → 15–45 天期 5% 虚值 Call，持有 9 个交易日，每次 1%（5,000 元）
  股指期权策略 = rebound + panic_fix + lottery；同一触发同一时刻最多 1 笔持仓；
  高位回避红线：250 日分位 ≥85% 且 60 日涨幅 ≥30% 时，屏蔽所有新开仓信号（防牛市顶部接飞刀）。
  同时输出剔除 2024-08/09（9·24 行情）后的各触发与组合业绩，供页面透明对照。
"""
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, APP_DATA  # noqa: E402
from exp_extreme_index_options import load_underlying  # noqa: E402
from exp_two_regimes import pick_call, build_ctx  # noqa: E402

OUT = os.path.join(ROOT, "web", "option.js")
PAPER_FP = os.path.join(APP_DATA, "option_paper_state.json")
EQ0 = 500_000.0
SLIP = 0.025   # 单边盘口价差与冲击成本（按权利金 2.5%）
MIN_DTE_EXIT = 15

STRATS = {
    "rebound": dict(label="触发一 · 短线急跌反弹", short="短线急跌反弹", code="MO", col="中证1000", opt="OP000852.SH", start="2022-07-22",
                    dte=(15, 45), otm=0.03, hold=3, bet=0.05, color="#0A1830"),
    "panic_fix": dict(label="触发二 · 急跌错杀修复", short="急跌错杀修复", code="MO", col="中证1000", opt="OP000852.SH", start="2022-07-22",
                      dte=(15, 45), otm=0.05, hold=9, bet=0.05, color="#0E9F6E"),
    "lottery": dict(label="触发三 · 底部低虚值埋伏", short="底部低虚值埋伏", code="MO", col="中证1000", opt="OP000852.SH", start="2022-07-22",
                    dte=(15, 45), otm=0.05, hold=9, bet=0.01, color="#2F6BFF"),
}


def trigger_for(strat_key, feat, S):
    overheat = (feat.pct250 >= 0.85) & (feat.r60 >= 0.30)
    if strat_key == "rebound":
        return (feat.r5 <= -0.06) & (~overheat)
    if strat_key == "panic_fix":
        return (feat.r20 <= -0.12) & (feat.pct250 <= 0.50) & (~overheat)
    return (feat.pct250 <= 0.05) & (feat.r20 <= -0.05) & (~overheat)


def run_strategy(ctx, strat_key, strat, cal):
    S, by_day = ctx["S"], ctx["by_day"]
    fire = trigger_for(strat_key, ctx["feat"], S)
    cash = EQ0
    pos = pend = None
    trades = []
    daily_eq = []
    budget = strat["bet"] * EQ0
    for i, d in enumerate(cal):
        day = by_day[d]
        S1 = float(S.asof(d))
        if pos is not None:
            sub = day[(day.call_put == "C") & (day.mat == pos["mat"]) & (day.K == pos["K"])]
            if len(sub):
                pos["last_px"] = float(sub.px.iloc[0])
            pos["held"] += 1
            dte = (pos["mat"] - d).days
            if pos["held"] >= strat["hold"] or dte <= MIN_DTE_EXIT or i == len(cal) - 1:
                proceeds = pos["lots"] * pos["mult"] * pos["last_px"] - pos["lots"] * (2.0 + SLIP * pos["last_px"] * pos["mult"])
                pnl = proceeds - pos["cost"]
                cash += proceeds
                pos["pnl"] = pnl
                pos["mult_ret"] = pos["last_px"] / pos["entry_px"]
                pos["close_d"] = d
                pos["S_exit"] = S1
                pos["reason"] = "到期前平仓" if dte <= MIN_DTE_EXIT else f"持有{strat['hold']}天"
                trades.append(pos)
                pos = None
        if pos is None and pend is not None:
            leg = pick_call(day, S1, strat["otm"], strat["dte"][0], strat["dte"][1])
            if leg:
                unit = leg["px"] * leg["mult"] + 2.0 + SLIP * leg["px"] * leg["mult"]
                lots = int(np.floor(budget / unit))
                if lots < 1 and unit <= 0.08 * EQ0:
                    lots = 1
                if 1 <= lots <= 100 and cash >= lots * unit:
                    cost = lots * unit
                    cash -= cost
                    code = f"MO{leg['mat'].strftime('%y%m')}-C-{int(leg['K'])}"
                    pos = dict(open_d=d, sig_d=pend["sig_d"], mat=leg["mat"], K=leg["K"], code=code,
                               lots=lots, mult=leg["mult"], entry_px=leg["px"], last_px=leg["px"],
                               cost=cost, held=0, S_entry=S1)
            pend = None
        if pos is None and pend is None and i + 1 < len(cal) and bool(fire.loc[d]):
            pend = dict(sig_d=d)
        mtm = pos["lots"] * pos["mult"] * pos["last_px"] if pos else 0.0
        daily_eq.append((d, cash + mtm))
    return pd.Series(dict(daily_eq)).sort_index(), trades, pos, pend


def build_contract_matrix(ctxs):
    from math import exp, log, sqrt
    from scipy.stats import norm as _norm
    from exp_extreme_index_options import daily_features
    rows = []
    for col in ("中证1000", "沪深300"):
        ctx = ctxs[col]
        ch = ctx["ch"]
        d = ch.dt.max()
        day = ctx["by_day"][d]
        S = float(ctx["S"].asof(d))
        iv_s = daily_features(ctx["S"], ch)["iv"].dropna()
        iv = float(iv_s.iloc[-1]) if len(iv_s) else 0.20
        r = 0.015
        q = 0.010 if col == "中证1000" else 0.020
        prefix = "MO" if col == "中证1000" else "IO"
        g = day.assign(dte=(day.mat - day.dt).dt.days)
        for bname, lo, hi in (("近月", 15, 45), ("次近月", 45, 75), ("季月", 90, 150)):
            near = g[(g.call_put == "C") & (g.dte >= lo) & (g.dte <= hi)]
            if near.empty:
                continue
            mat = near.sort_values("dte").mat.iloc[0]
            sub = near[near.mat == mat]
            for oname, otm in (("平值", 0.0), ("虚值3%", 0.03), ("虚值6%", 0.06), ("虚值10%", 0.10), ("虚值15%", 0.15)):
                row = min(sub.itertuples(), key=lambda x: abs(x.K - S * (1 + otm)))
                if row.px <= 0:
                    continue
                T = (mat - d).days / 365.0
                sig = max(iv, 0.08)
                d1 = (log(S / row.K) + (r - q + 0.5 * sig * sig) * T) / (sig * sqrt(T))
                delta = float(exp(-q * T) * _norm.cdf(d1))
                px = float(row.px)
                mult = float(row.mult)
                actual_otm = (row.K / S - 1) * 100.0
                be = ((row.K + px) / S - 1) * 100.0
                if bname == "近月" and 1.5 <= actual_otm <= 6.0:
                    fit = "股指期权策略主力区（触发一/二/三）"
                elif bname == "近月" and actual_otm >= 9.0:
                    fit = "高虚值区（非本策略，Theta 损耗大）"
                elif bname in ("次近月", "季月") and actual_otm <= 6.0:
                    fit = "中线埋伏（时间损耗较低）"
                else:
                    fit = "观察（Theta 损耗偏高）"
                rows.append(dict(
                    target=col, bucket=bname, otm_label=oname,
                    code=f"{prefix}{mat.strftime('%y%m')}-C-{int(row.K)}",
                    mat=mat.strftime("%Y-%m-%d"), dte=int((mat - d).days), K=float(row.K),
                    otm=round(actual_otm, 1), px=round(px, 1), cost1=round(px * mult),
                    lev=round(S / px, 1), delta=round(delta, 2), be=round(be, 2),
                    lots_25k=int(25000 // (px * mult)), lots_5k=int(5000 // (px * mult)),
                    fit=fit, iv=round(iv * 100, 1), spot=round(S, 1), asof=d.strftime("%Y-%m-%d"),
                ))
    return rows


def independent_run_dates(mask, pos_map, cooldown=40):
    out, last = [], -10_000
    for d in mask[mask.fillna(False)].index:
        if pos_map[d] - last > cooldown:
            out.append(d)
            last = pos_map[d]
    return out


def perf_stats(nav_series, trades):
    rets = nav_series.pct_change(fill_method=None).dropna()
    yrs = len(nav_series) / 244.0
    cagr = (nav_series.iloc[-1] ** (1.0 / yrs) - 1.0) * 100
    vol = float(rets.std() * np.sqrt(244) * 100)
    sharpe = float(rets.mean() * 244 / (rets.std() * np.sqrt(244))) if rets.std() > 0 else 0.0
    mdd = float((nav_series / nav_series.cummax() - 1.0).min() * 100)
    tr = pd.DataFrame(trades)
    win_amt = tr.loc[tr.pnl > 0, "pnl"].sum() if len(tr) else 0.0
    loss_amt = abs(tr.loc[tr.pnl <= 0, "pnl"].sum()) if len(tr) else 0.0
    return dict(
        cagr=round(cagr, 1), vol=round(vol, 1), sharpe=round(sharpe, 2), mdd=round(mdd, 1),
        total_ret=round((nav_series.iloc[-1] - 1.0) * 100, 1), pnl=round(nav_series.iloc[-1] * EQ0 - EQ0),
        pf=round(win_amt / max(loss_amt, 1.0), 2), n_trades=len(tr),
        win_rate=round((tr.pnl > 0).mean() * 100, 1) if len(tr) else 0.0,
        max_mult=round(tr.mult_ret.max(), 1) if len(tr) else 0.0,
        worst_trade=round(tr.pnl.min()) if len(tr) else 0.0,
        avg_pnl=round(tr.pnl.mean()) if len(tr) else 0.0,
    )


def main():
    idx = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    ctxs = {}
    for col, oc in [("中证1000", "OP000852.SH"), ("沪深300", "OP000300.SH")]:
        s = idx[col].dropna()
        s = s[s > 0]
        ch = load_underlying(oc)
        by_day = {dt: day for dt, day in ch.groupby("dt")}
        f = pd.DataFrame(index=s.index)
        f["pct250"] = s.rolling(250, min_periods=120).rank(pct=True)
        f["r3"] = s / s.shift(3) - 1.0
        f["r5"] = s / s.shift(5) - 1.0
        f["r20"] = s / s.shift(20) - 1.0
        f["r60"] = s / s.shift(60) - 1.0
        ctxs[col] = dict(S=s, by_day=by_day, feat=f, start=pd.Timestamp("2022-07-22"), ch=ch)

    mo_cal = [d for d in ctxs["中证1000"]["feat"].index if d in ctxs["中证1000"]["by_day"] and d >= pd.Timestamp("2022-07-22")]
    curves, all_trades, current_pos, pending_orders, monitors = {}, {}, {}, [], []

    for key, st in STRATS.items():
        eq_s, tr, pos, pend = run_strategy(ctxs[st["col"]], key, st, mo_cal)
        curves[key] = eq_s / EQ0
        for t in tr:
            t["strat"] = key
        all_trades[key] = tr
        if pos:
            pos["strat"] = st["label"]
            pos["open_str"] = pos["open_d"].strftime("%Y-%m-%d")
            pos["float_pnl"] = round(pos["lots"] * pos["mult"] * (pos["last_px"] - pos["entry_px"]) - pos["lots"] * 4.0)
            current_pos[key] = pos
        if pend:
            d = mo_cal[-1]
            S1 = float(ctxs[st["col"]]["S"].asof(d))
            leg = pick_call(ctxs[st["col"]]["by_day"][d], S1, st["otm"], st["dte"][0], st["dte"][1])
            if leg:
                budget = st["bet"] * EQ0
                unit = leg["px"] * leg["mult"] + 2.0 + SLIP * leg["px"] * leg["mult"]
                lots = max(1, int(np.floor(budget / unit)))
                pending_orders.append(dict(strat=st["label"], sig_date=pend["sig_d"].strftime("%Y-%m-%d"),
                                           exec_note="次一交易日买入", code=f"MO{leg['mat'].strftime('%y%m')}-C-{int(leg['K'])}",
                                           K=leg["K"], px=leg["px"], lots=lots, budget=round(budget)))

    # 组合 = rebound + panic_fix + lottery
    combo_nav = (curves["rebound"] + curves["panic_fix"] + curves["lottery"] - 2.0).reindex(mo_cal).ffill()
    curves["combo"] = combo_nav
    combo_trades = sorted(all_trades["rebound"] + all_trades["panic_fix"] + all_trades["lottery"], key=lambda x: x["open_d"])

    # 监控面板（中证1000 + 沪深300 最新状态）
    asof = max(c["S"].index.max() for c in ctxs.values())
    for col in ("中证1000", "沪深300"):
        S, f = ctxs[col]["S"], ctxs[col]["feat"]
        d = S.index.max()
        r = f.loc[d]
        overheat = bool(r.pct250 >= 0.85 and r.r60 >= 0.30)
        monitors.append(dict(
            name=col, date=d.strftime("%Y-%m-%d"), close=round(float(S.loc[d]), 1),
            r5=round(float(r.r5) * 100, 2), r20=round(float(r.r20) * 100, 2), r60=round(float(r.r60) * 100, 2),
            pct250=round(float(r.pct250) * 100, 1), overheat=overheat,
            reb_fire=bool(r.r5 <= -0.06 and not overheat),
            fix_fire=bool(r.r20 <= -0.12 and r.pct250 <= 0.50 and not overheat),
            lot_fire=bool(r.pct250 <= 0.05 and r.r20 <= -0.05 and not overheat),
            dist_reb=round(float(r.r5) * 100 + 6.0, 2),
        ))

    # 周频降采样用于前端画图
    wk = combo_nav.resample("W-FRI").last().dropna()
    if wk.index[-1] != mo_cal[-1]:
        wk.loc[mo_cal[-1]] = combo_nav.iloc[-1]
    dates = [d.strftime("%Y-%m-%d") for d in wk.index]
    weekly_curves = {}
    for k in ("combo", "rebound", "panic_fix", "lottery"):
        s = curves[k].reindex(wk.index).ffill()
        weekly_curves[k] = [round(float(v - 1.0), 4) for v in s.values]

    yearly = []
    for y, g in pd.DataFrame(combo_trades).groupby(pd.Series([t["open_d"].year for t in combo_trades])):
        sub = pd.DataFrame(g)
        yearly.append(dict(year=int(y), pnl=round(sub.pnl.sum()),
                           ret=round(sub.pnl.sum() / EQ0 * 100, 1),
                           reb=round(sub[sub.strat == "rebound"].pnl.sum()),
                           fix=round(sub[sub.strat == "panic_fix"].pnl.sum()),
                           lot=round(sub[sub.strat == "lottery"].pnl.sum())))

    def trade_row(t, strat_label, strat_key=""):
        return dict(strat=strat_label, strat_key=strat_key or t.get("strat", ""),
                    open=t["open_d"].strftime("%Y-%m-%d"), close=t["close_d"].strftime("%Y-%m-%d"),
                    code=t["code"], K=t["K"], lots=t["lots"], entry=t["entry_px"], exit=round(t["last_px"], 1),
                    cost=round(t["cost"]), pnl=round(t["pnl"]), mult=round(t["mult_ret"], 2), reason=t["reason"])

    stats = {k: perf_stats(curves[k], all_trades[k]) for k in ("rebound", "panic_fix", "lottery")}
    stats["combo"] = perf_stats(curves["combo"], combo_trades)

    ex924 = {}
    for k, tr_list in [("rebound", all_trades["rebound"]), ("panic_fix", all_trades["panic_fix"]),
                       ("lottery", all_trades["lottery"]), ("combo", combo_trades)]:
        keep = [t for t in tr_list if not (pd.Timestamp("2024-08-01") <= t["open_d"] <= pd.Timestamp("2024-09-30"))]
        pnl_sum = sum(t["pnl"] for t in keep)
        yrs = (mo_cal[-1] - mo_cal[0]).days / 365.25
        cagr = ((EQ0 + pnl_sum) / EQ0) ** (1.0 / yrs) - 1.0
        ex924[k] = dict(n_trades=len(keep), pnl=round(pnl_sum), total_ret=round(pnl_sum / EQ0 * 100, 1),
                        cagr=round(cagr * 100, 1),
                        win_rate=round(sum(1 for t in keep if t["pnl"] > 0) / max(1, len(keep)) * 100, 1))

    mo_S = ctxs["中证1000"]["S"].reindex(mo_cal)
    mo_f = ctxs["中证1000"]["feat"].reindex(mo_cal)
    markers = []
    for t in combo_trades:
        lbl = {"rebound": "触发一·短线", "panic_fix": "触发二·错杀", "lottery": "触发三·埋伏"}.get(t["strat"], t["strat"])
        markers.append(dict(side="buy", d=t["open_d"].strftime("%Y-%m-%d"), px=round(float(t["S_entry"]), 1),
                            strat=lbl, code=t["code"], lots=t["lots"], cost=round(t["cost"]),
                            pnl=round(t["pnl"]), mult=round(t["mult_ret"], 2), close_d=t["close_d"].strftime("%Y-%m-%d")))
        markers.append(dict(side="sell", d=t["close_d"].strftime("%Y-%m-%d"), px=round(float(t["S_exit"]), 1),
                            strat=lbl, code=t["code"], lots=t["lots"], cost=round(t["cost"]),
                            pnl=round(t["pnl"]), mult=round(t["mult_ret"], 2), open_d=t["open_d"].strftime("%Y-%m-%d")))
    idx_series = dict(
        dates=[d.strftime("%Y-%m-%d") for d in mo_cal],
        close=[round(float(v), 1) for v in mo_S.values],
        low_zone=[bool(v <= 0.05) for v in mo_f.pct250.values],
        markers=markers,
    )

    surge_924 = []
    for col in ("中证1000", "沪深300", "上证50"):
        s = idx[col].dropna()
        s = s[s > 0]
        p250 = s.rolling(250, min_periods=120).rank(pct=True)
        r10 = s / s.shift(10) - 1.0
        up10 = pd.concat([(s.shift(-k) / s - 1.0) for k in range(1, 11)], axis=1).max(axis=1)
        up20 = pd.concat([(s.shift(-k) / s - 1.0) for k in range(1, 21)], axis=1).max(axis=1)
        pos_map = {d: i for i, d in enumerate(s.index)}
        ev_list, last = [], -10_000
        for d in s[((p250 <= 0.10) & (up20 >= 0.25)).fillna(False)].index:
            if pos_map[d] - last > 40:
                ev_list.append(d.strftime("%Y-%m-%d"))
                last = pos_map[d]
        surge_924.append(dict(
            name=col, start=s.index.min().strftime("%Y-%m-%d"),
            n_low_20_25=len(ev_list),
            n_10_30=len(independent_run_dates(r10 >= 0.30, pos_map)),
            n_10_35=len(independent_run_dates(up10 >= 0.35, pos_map)),
            low_events=ev_list,
        ))

    paper = dict(version="edge_v1", start="2026-12-12", nav=1.0, note="模拟盘自 2026-12-12 起跟踪，按次一交易日结算价成交")
    if os.path.exists(PAPER_FP):
        try:
            old_paper = json.load(open(PAPER_FP, encoding="utf-8"))
            if old_paper.get("version") == "edge_v1":
                paper.update(old_paper)
        except Exception:
            pass

    out = dict(
        name="股指期权策略", asof=asof.strftime("%Y-%m-%d"), eq0=EQ0, dates=dates, curves=weekly_curves,
        stats=stats, ex924=ex924, monitors=monitors, positions=list(current_pos.values()), pending=pending_orders,
        yearly=yearly, paper=paper, idx_series=idx_series, surge_924=surge_924,
        contract_matrix=build_contract_matrix(ctxs),
        strat_defs=[
            dict(key="rebound", name="触发一 · 短线急跌反弹", budget="5%（2.5 万元）", color="#0A1830",
                 rule="中证1000 5 日跌幅 ≤−6%，次日直接买", contract="15–45 天期 · 3% 虚值 Call", hold="3 个交易日"),
            dict(key="panic_fix", name="触发二 · 急跌错杀修复", budget="5%（2.5 万元）", color="#0E9F6E",
                 rule="中证1000 20 日跌幅 ≤−12% 且 250 日分位 ≤50%，次日直接买", contract="15–45 天期 · 5% 虚值 Call", hold="9 个交易日"),
            dict(key="lottery", name="触发三 · 底部低虚值埋伏", budget="1%（5,000 元）", color="#2F6BFF",
                 rule="中证1000 250 日分位 ≤5% 且 20 日跌 ≥5%，次日直接买", contract="15–45 天期 · 5% 虚值 Call", hold="9 个交易日"),
        ],
        method=("股指期权策略：一种策略、三种触发方式，共用 50 万本金，固定金额下注、不滚复利；信号次日按结算价成交，"
                "成本 2 元/张 + 单边 2.5% 盘口价差冲击；同一触发同一时刻最多 1 笔。"
                "高位回避红线：250 日分位 ≥85% 且 60 日涨幅 ≥30% 时屏蔽所有新开仓。"
                "回测起点受期权上市时间限制：中证1000（MO）2022-07-22 起、沪深300（IO）2019-12-23 起。"
                "触发三由早期 15% 高虚值改为 5% 低虚值：22 年与真实行情均显示高虚值彩票 99% 利润依赖 2024-09 单次行情，"
                "低虚值在日常反弹中胜率与盈亏比更稳。已知局限：大底起涨样本外不可预测（ML AUC≈0.50），"
                "极端恐慌期可能连续多笔小额亏损；未计入涨跌停无法成交的极端流动性风险。"),
    )
    rows = []
    for k in ("rebound", "panic_fix", "lottery"):
        for t in all_trades[k]:
            rows.append(trade_row(t, STRATS[k]["label"], k))
    rows.sort(key=lambda r: r["open"], reverse=True)
    out["trades"] = rows

    js = "window.WAW = window.WAW || {};\nwindow.WAW.option=%s;\n" % json.dumps(
        out, ensure_ascii=False, separators=(",", ":"), default=str)
    open(OUT, "w", encoding="utf-8").write(js)
    print("股指期权策略数据 → %s（%.0f KB）｜ 截至 %s" % (OUT, os.path.getsize(OUT) / 1024, out["asof"]))
    for k in ("combo", "rebound", "panic_fix", "lottery"):
        st = stats[k]
        ex = ex924[k]
        print("  %-10s 期末 %.0f 元（%+.1f%%）｜ 去9·24 %+.1f%%（%+.0f元）｜ %d 笔 胜率 %.0f%%｜ PF %.2f｜ 最大 %.1fx｜ 最大回撤 %.1f%%"
              % (k, EQ0 * (1 + st["total_ret"] / 100), st["total_ret"], ex["total_ret"], ex["pnl"],
                 st["n_trades"], st["win_rate"], st["pf"], st["max_mult"], st["mdd"]))
    for m in monitors:
        print("  监控 %s：5日 %+.2f%%（阈值 -6%%）｜ 20日 %+.2f%%｜ 250日分位 %.1f%%" % (m["name"], m["r5"], m["r20"], m["pct250"]))
    return out


if __name__ == "__main__":
    main()
