# -*- coding: utf-8 -*-
"""策略滚动体检看板数据：对比各策略实盘模拟与同期回测表现 → web/strategy_monitor.js"""
import json
import os
import re
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import APP_DATA  # noqa: E402

WEB = os.path.join(ROOT, "web")
OUT = os.path.join(WEB, "strategy_monitor.js")


def load_web_js(name, var):
    s = open(os.path.join(WEB, name), encoding="utf-8").read()
    m = re.search(r"window\.WAW\.%s=(\{.*\});" % var, s, re.S)
    return json.loads(m.group(1)) if m else {}


def load_json(path):
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}


def perf_of(nav):
    if len(nav) < 2:
        return 0.0, 0.0, None
    nav = np.asarray(nav, dtype=float)
    ret = nav[-1] / nav[0] - 1.0
    mdd = float((nav / np.maximum.accumulate(nav) - 1.0).min())
    r = np.diff(nav) / nav[:-1]
    sh = float(r.mean() / r.std() * np.sqrt(len(r) / max((len(nav) - 1) / 252.0, 1e-9))) if r.std() > 1e-9 else None
    # 用实际年化周期数
    return float(ret), mdd, sh


def compare_strategy(key, name, route, dates, bt_cum, live_rows, bt_mdd_full, bt_ic=None, ppy=52, note="", pending=None, trades_count=0):
    bt_s = pd.Series([1.0 + (v or 0.0) for v in bt_cum], index=pd.to_datetime(dates)).sort_index()
    bt_s = bt_s[~bt_s.index.duplicated(keep="last")]
    lv = pd.DataFrame(live_rows).dropna(subset=["d", "nav"]) if live_rows else pd.DataFrame(columns=["d", "nav"])
    if len(lv):
        lv["dt"] = pd.to_datetime(lv["d"])
        lv = lv.sort_values("dt").drop_duplicates("dt", keep="last").set_index("dt")["nav"].astype(float)
    else:
        lv = pd.Series(dtype=float)

    start = lv.index[0] if len(lv) else None
    bt_sub = bt_s[bt_s.index >= start] if start is not None else bt_s.iloc[-104:]
    if len(bt_sub) == 0 and start is not None:
        bt_sub = bt_s.iloc[[-1]]

    corr = te = None
    lv_valid = lv[lv.index <= bt_s.index[-1] + pd.Timedelta(days=7)] if len(lv) else lv
    if len(lv_valid) >= 2:
        if ppy <= 52:
            # 周频策略：按周五对齐后需满 8 个周度收益才评估跟踪相关性，避免日度噪音误报
            bt_w = bt_s.resample("W-FRI").last()
            lv_w = lv_valid.resample("W-FRI").last()
            common = bt_w.index.intersection(lv_w.index)
            rc = pd.concat([bt_w.loc[common].pct_change(), lv_w.loc[common].pct_change()],
                           axis=1, keys=["bt", "lv"]).dropna() if len(common) >= 2 else pd.DataFrame()
        else:
            bt_al = bt_s.reindex(lv_valid.index, method="ffill").dropna()
            common = bt_al.index.intersection(lv_valid.index)
            rc = pd.concat([bt_al.loc[common].pct_change(), lv_valid.loc[common].pct_change()],
                           axis=1, keys=["bt", "lv"]).dropna() if len(common) >= 2 else pd.DataFrame()
        if len(rc) >= 8 and rc["bt"].std() > 1e-9 and rc["lv"].std() > 1e-9:
            corr = round(float(rc["bt"].corr(rc["lv"])), 2)
            te = round(float((rc["lv"] - rc["bt"]).std() * np.sqrt(ppy) * 100), 2)

    live_ret = round(float(lv.iloc[-1] / lv.iloc[0] - 1) * 100, 2) if len(lv) >= 2 else 0.0
    lv_mdd = float((lv / lv.cummax() - 1.0).min() * 100) if len(lv) >= 2 else 0.0
    if len(bt_sub) >= 2 and start is not None and lv.index[-1] >= bt_sub.index[0]:
        bt_same = round(float(bt_sub.asof(lv.index[-1]) / bt_sub.iloc[0] - 1) * 100, 2)
    else:
        bt_same = None
    diff_pp = round(live_ret - bt_same, 2) if bt_same is not None else None

    mdd_ratio = round(abs(lv_mdd / bt_mdd_full), 2) if bt_mdd_full and lv_mdd < -0.05 else 0.0
    if len(lv) < 4:
        status, status_note = "样本积累中", "模拟盘运行不足 4 期，暂只做工程对账，不做有效性结论"
    elif (mdd_ratio and mdd_ratio > 1.3) or (corr is not None and corr < 0.5):
        status, status_note = "预警", "回撤超过回测 1.3 倍或跟踪相关性低于 0.5，需排查执行或策略失效"
    elif (mdd_ratio and mdd_ratio > 1.0) or (corr is not None and corr < 0.7):
        status, status_note = "关注", "回撤接近/超过回测极值或跟踪相关性低于 0.7，建议下季度重点复核"
    else:
        status, status_note = "正常", "模拟盘回撤与跟踪关系处于回测合理区间内"

    # 绘图：近 2 年回测 + 模拟盘叠加（起点=100）
    cut = bt_s.index[-1] - pd.Timedelta(days=730)
    bt_plot = bt_s[bt_s.index >= cut]
    if len(bt_plot) < 2:
        bt_plot = bt_s.iloc[-30:]
    base = float(bt_plot.iloc[0])
    live_scaled = []
    if len(lv):
        anchor = float(bt_s.asof(lv.index[0])) / base * 100.0
        live_scaled = [round(float(v / float(lv.iloc[0]) * anchor), 2) for v in lv.values]
    chart = dict(
        dates=[d.strftime("%Y-%m-%d") for d in bt_plot.index],
        bt=[round(float(v / base * 100), 2) for v in bt_plot.values],
        live_start=str(start.date()) if start is not None else None,
        live_dates=[d.strftime("%Y-%m-%d") for d in lv.index] if len(lv) else [],
        live=live_scaled,
    )

    return dict(
        key=key, name=name, route=route, status=status, status_note=status_note,
        inception=str(start.date()) if start is not None else None, asof=str(lv.index[-1].date()) if len(lv) else None,
        live_nav=round(float(lv.iloc[-1]), 4) if len(lv) else 1.0,
        live_ret=live_ret, bt_same_ret=bt_same, diff_pp=diff_pp,
        live_mdd=round(lv_mdd, 2), bt_mdd_full=bt_mdd_full, mdd_ratio=mdd_ratio,
        corr=corr, te=te, n_obs=int(len(lv)), trades_count=trades_count, bt_ic=bt_ic,
        pending=pending, note=note, chart=chart,
    )


def main():
    strategies = []

    # 1. 板块轮动（日频估值，周频信号）
    ss = load_web_js("sector_strat.js", "sector_strat")
    sp = load_json(os.path.join(APP_DATA, "sector_strat_state.json"))
    if ss and sp:
        pend = sp.get("pending")
        strategies.append(compare_strategy(
            "sector", "板块轮动策略", "#sector", ss["dates"], ss["backtest"]["strat"],
            sp.get("nav", []), ss["metrics"]["mdd"], bt_ic=ss["subperiod"]["post"]["sharpe"],
            ppy=252, note="周频评估 · 100 万本金整手成交",
            pending=(pend["exec_date"] + " 开盘 " + pend["note"]) if pend else None,
            trades_count=len(sp.get("trades", []))))

    # 2. 大类资产（周频）
    al = load_web_js("alloc.js", "alloc")
    ap = load_json(os.path.join(APP_DATA, "paper_state.json"))
    if al and ap:
        pend = ap.get("pending")
        strategies.append(compare_strategy(
            "alloc", "大类资产策略", "#a-share/alloc", al["backtest"]["dates"], al["backtest"]["gated"],
            ap.get("nav", []), al["backtest"]["stats"]["gated"]["mdd"], bt_ic=al.get("rank_ic"),
            ppy=52, note="周频 Top2 + A股闸门 · 100 万本金 ETF 成交",
            pending=(pend["exec_date"] + " 开盘 " + pend.get("note", "")) if pend else None,
            trades_count=len(ap.get("trades", []))))

    # 3. CTA（日频净值，周频调仓）
    ct = load_web_js("cta.js", "cta")
    cp = load_json(os.path.join(APP_DATA, "cta_paper_state.json"))
    if ct and cp:
        hist = cp.get("history", [])
        rows = [dict(d=r["d"], nav=r["nav"]) for r in hist] if hist else (
            [dict(d=cp["date"], nav=cp["nav"])] if cp.get("date") else [])
        pend = cp.get("pending")
        strategies.append(compare_strategy(
            "cta", "CTA 商品趋势策略", "#cta", ct["dates"], ct["backtest"]["cta"],
            rows, ct["backtest"]["stats"]["mdd"], bt_ic=None,
            ppy=252, note="多周期通道 + 基差风控 · 下周一开盘成交",
            pending=(pend.get("exec_date", "") + " " + pend.get("note", "")) if isinstance(pend, dict) else None,
            trades_count=len(cp.get("trades", []))))

    # 4. 股指期权（事件驱动，按笔数评估）
    op = load_web_js("option.js", "option")
    if op:
        opp = op.get("paper", {})
        start_d = opp.get("start", op["asof"])
        rows = [dict(d=start_d, nav=1.0), dict(d=op["asof"], nav=opp.get("nav", 1.0))] if op["asof"] > start_d else [dict(d=start_d, nav=1.0)]
        bt_ic = op["stats"]["combo"]["sharpe"]
        rec = compare_strategy(
            "option", "股指期权策略", "#option", op["dates"], op["curves"]["combo"],
            rows, op["stats"]["combo"]["mdd"], bt_ic=bt_ic,
            ppy=52, note="事件驱动 · 每 20~30 笔平仓评估胜率与盈亏比",
            pending=None, trades_count=len(op.get("trades", [])))
        rec["pf"] = op["stats"]["combo"]["pf"]
        rec["win_rate"] = op["stats"]["combo"]["win_rate"]
        strategies.append(rec)

    payload = dict(
        asof=max(x["asof"] for x in strategies if x["asof"]),
        strategies=strategies,
        rules=dict(
            daily="每日收盘随数据更新自动结算模拟盘，对比同期回测（工程对账）",
            monthly="每 4 周体检换手率、胜率与回撤极值，只看异常不调参",
            quarterly="每季度（13 周）评估样本外有效性，每半年（26 周）做统计定论",
            option="股指期权为事件驱动，每累计 20~30 笔平仓评估胜率、盈亏比与最大回撤",
            warn="预警线：回撤 > 1.3×回测最大回撤，或跟踪相关性 < 0.5；关注线：回撤 > 1.0×回测或相关性 < 0.7",
        ),
    )
    js = "window.WAW = window.WAW || {};\nwindow.WAW.strategy_monitor=%s;\n" % json.dumps(
        payload, ensure_ascii=False, separators=(",", ":"))
    open(OUT, "w", encoding="utf-8").write(js)
    print("策略体检看板 → %s（%.1f KB，%d 个策略）" % (OUT, os.path.getsize(OUT) / 1024, len(strategies)))
    for x in strategies:
        print("  %-14s %s ｜ 模拟盘 %+.2f%% vs 回测 %s%% ｜ 相关性 %s ｜ 跟踪误差 %s%%" % (
            x["name"], x["status"], x["live_ret"], x["bt_same_ret"], x["corr"], x["te"]))


if __name__ == "__main__":
    main()
