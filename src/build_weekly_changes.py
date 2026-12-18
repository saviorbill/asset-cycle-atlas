# -*- coding: utf-8 -*-
"""本周变动总览数据构建 → web/weekly_changes.js

三块内容（全部基于已落盘的真实序列计算，不依赖人工填写）：
  1. assets   本周全球主要资产变化（本周涨跌、上周涨跌、YTD、近52周分位）
  2. watch    当前观察页变化（A股 7 指数 + 黄金白银：阶段周变化、六维总分周变化、变动最大维度）
  3. strategies 不同策略变化（指数策略 Top2 调仓、CTA Top8 多空池进出、股指期权策略信号与本周成交）
须在 build_phase / build_indexsix / build_alloc / build_cta / build_option / build_gold / build_silver_six 之后运行。
"""
import json
import os
import re
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, GOLD_BRENT_CSV, BTC_CSV  # noqa: E402
from overseas_util import load_index  # noqa: E402
from build_weekly_report import etf_series  # noqa: E402

OUT = os.path.join(ROOT, "web", "weekly_changes.js")

DIM_CN = {"POL": "政策", "CAP": "资金", "BAS": "基本面", "TEC": "技术", "SEN": "情绪", "GLB": "海外",
          "CRD": "信用", "RAT": "利率", "FX": "美元", "RSK": "避险", "FND": "资金", "IND": "工业", "REL": "金银比"}
A_IDX = ["沪深300", "上证50", "中证500", "中证1000", "中证2000", "创业板指", "科创50"]
G_IDX = [("SPX", "标普500"), ("DJIA", "道琼斯"), ("IXIC", "纳斯达克"), ("N225", "日经225"),
         ("HSI", "恒生指数"), ("KS11", "韩国综合"), ("TWII", "台湾加权"), ("SENSEX", "印度SENSEX"),
         ("GDAXI", "德国DAX"), ("FCHI", "法国CAC40"), ("FTSE", "富时100"), ("STI", "新加坡STI"),
         ("SPTSX", "加拿大TSX"), ("IBOVESPA", "巴西IBOVESPA"), ("AS51", "澳洲ASX200")]
FUT_CN = {"AU": "黄金", "AG": "白银", "I": "铁矿", "LC": "碳酸锂", "MA": "甲醇", "P": "棕榈油",
          "PS": "多晶硅", "SR": "白糖", "CU": "铜", "RB": "螺纹", "SC": "原油", "M": "豆粕"}
FLAG_MAP = {"标普500": "flags/us.svg", "道琼斯": "flags/us.svg", "纳斯达克": "flags/us.svg",
            "日经225": "flags/jp.svg", "恒生指数": "flags/hk.svg", "韩国综合": "flags/kr.svg",
            "台湾加权": "icons/tw.svg", "印度SENSEX": "flags/in.svg", "德国DAX": "flags/de.svg",
            "法国CAC40": "flags/fr.svg", "富时100": "flags/gb.svg", "新加坡STI": "flags/sg.svg",
            "加拿大TSX": "flags/ca.svg", "巴西IBOVESPA": "flags/br.svg", "澳洲ASX200": "flags/au.svg",
            "黄金": "icons/gold.svg", "白银": "icons/silver.svg",
            "布伦特原油": "icons/oil.svg", "比特币": "icons/btc.svg"}


def load_js(name):
    fp = os.path.join(ROOT, "web", name)
    if not os.path.exists(fp):
        return {}
    m = re.search(r"window\.WAW\.\w+=(\{.*\});", open(fp, encoding="utf-8").read(), re.S)
    return json.loads(m.group(1)) if m else {}


def wk_stats(s, ref):
    s = pd.to_numeric(s, errors="coerce").dropna().sort_index()
    s = s[s.index <= ref]
    if len(s) < 60:
        return None
    w = s.resample("W-FRI").last().dropna()
    r = w.pct_change(fill_method=None).dropna() * 100
    if not len(r):
        return None
    wk = float(r.iloc[-1])
    w52 = r.iloc[-52:]
    py = s[s.index < "%d-01-01" % s.index[-1].year]
    ytd = float(s.iloc[-1] / py.iloc[-1] - 1) * 100 if len(py) else None
    return dict(wk=round(wk, 2), prev_wk=round(float(r.iloc[-2]), 2) if len(r) > 1 else None,
                ytd=round(ytd, 1) if ytd is not None else None, last=round(float(s.iloc[-1]), 2),
                asof=str(s.index[-1].date()), pct52=round(float((w52 <= wk).mean()) * 100))


def mean_dims(d):
    vals = [v for v in (d or {}).values() if v is not None]
    return float(np.mean(vals)) if vals else None


def top_dim_moves(cur, prev, k=2):
    diffs = [(dk, cur[dk] - prev[dk]) for dk in cur
             if cur.get(dk) is not None and prev.get(dk) is not None]
    diffs.sort(key=lambda x: abs(x[1]), reverse=True)
    return [dict(dim=DIM_CN.get(dk, dk), delta=round(float(v), 2)) for dk, v in diffs[:k] if abs(v) >= 0.01]


def main():
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    fri_dates = px.index[px.index.dayofweek == 4]
    ref = fri_dates.max() if len(fri_dates) else px.index.max()
    week_start = (ref - pd.Timedelta(days=4)).strftime("%Y-%m-%d")
    week_end = ref.strftime("%Y-%m-%d")
    ph = load_js("phase.js")
    sx = load_js("sixdim.js")
    al = load_js("alloc.js")
    ct = load_js("cta.js")
    op = load_js("option.js")
    gd = load_js("gold.js")
    sv = load_js("silver.js")

    # ---- 1. 全球资产 ----
    groups = []
    a_rows = []
    for nm in A_IDX:
        st = wk_stats(px[nm], ref) if nm in px.columns else None
        if st:
            a_rows.append(dict(group="A股", name=nm, flag="flags/cn.svg", **st))
    groups.append(dict(key="a", label="A股指数", rows=a_rows))

    g_rows = []
    for code, nm in G_IDX:
        st = wk_stats(load_index(code), ref)
        if st:
            g_rows.append(dict(group="海外", name=nm, flag=FLAG_MAP.get(nm), **st))
    groups.append(dict(key="global", label="海外股指", rows=g_rows))

    c_rows = []
    gb = pd.read_csv(GOLD_BRENT_CSV, parse_dates=["date"]).set_index("date") if os.path.exists(GOLD_BRENT_CSV) else None
    for col, nm in [("gold", "黄金"), ("silver", "白银"), ("brent", "布伦特原油")]:
        s = None
        if col == "silver" and sv.get("full", {}).get("dates"):
            s = pd.Series(sv["full"]["price"], index=pd.to_datetime(sv["full"]["dates"]))
        elif gb is not None and col in gb.columns:
            s = gb[col]
        st = wk_stats(s, ref) if s is not None else None
        if st:
            c_rows.append(dict(group="商品", name=nm, flag=FLAG_MAP.get(nm), **st))
    if os.path.exists(BTC_CSV):
        b = pd.read_csv(BTC_CSV, parse_dates=["date"]).set_index("date")["close"]
        st = wk_stats(b, ref)
        if st:
            c_rows.append(dict(group="商品", name="比特币", flag=FLAG_MAP.get("比特币"), **st))
    groups.append(dict(key="cmdty", label="商品与加密", rows=c_rows))

    # ---- 2. 当前观察变化 ----
    sx_map = {x["name"]: x for x in sx.get("indices", [])}
    watch = []
    for it in ph.get("indices", []):
        nm = it["name"]
        band = it.get("band") or []
        cur_st = "%s · %s" % (it.get("main", ""), it.get("sub", ""))
        prev_st = ("%s · %s" % (band[-2]["m"], band[-2]["s"])) if len(band) >= 2 else None
        s_item = sx_map.get(nm)
        cur_sc = prev_sc = None
        moves = []
        if s_item and s_item.get("radar", {}).get("fast"):
            rf = s_item["radar"]["fast"]
            cur_sc, prev_sc = mean_dims(rf.get("cur")), mean_dims(rf.get("prev"))
            moves = top_dim_moves(rf.get("cur") or {}, rf.get("prev") or {})
        watch.append(dict(
            name=nm, cur_stage=cur_st, prev_stage=prev_st,
            stage_changed=bool(prev_st and prev_st != cur_st),
            weeks=it.get("weeks"), fwd13_med=(it.get("fwd", {}).get("m3") or {}).get("med"),
            fwd13_win=(it.get("fwd", {}).get("m3") or {}).get("win"),
            fwd13_n=(it.get("fwd", {}).get("m3") or {}).get("n"),
            score=round(cur_sc, 2) if cur_sc is not None else None,
            prev_score=round(prev_sc, 2) if prev_sc is not None else None,
            delta=round(cur_sc - prev_sc, 2) if cur_sc is not None and prev_sc is not None else None,
            moves=moves,
        ))
    for nm, obj in [("黄金", gd), ("白银", sv)]:
        if not obj or not obj.get("radar"):
            continue
        rd = obj["radar"]
        cur_sc, prev_sc = mean_dims(rd.get("cur")), mean_dims(rd.get("prev"))
        pos = obj.get("pos") or {}
        cur_st = "%s · %s" % (pos.get("main") or pos.get("phase", ""), pos.get("sub") or pos.get("state", ""))
        prev_st = ("%s · %s" % (pos["prev_main"], pos["prev_sub"])) if pos.get("prev_main") else None
        watch.append(dict(
            name=nm, cur_stage=cur_st, prev_stage=prev_st,
            stage_changed=bool(prev_st and prev_st != cur_st),
            weeks=pos.get("stage_weeks") or pos.get("weeks"), hold=bool((obj.get("current") or {}).get("hold")),
            fwd13_med=pos.get("stage_fwd_med"), fwd13_win=pos.get("stage_fwd_win"), fwd13_n=pos.get("stage_n"),
            score=round(cur_sc, 2) if cur_sc is not None else None,
            prev_score=round(prev_sc, 2) if prev_sc is not None else None,
            delta=round(cur_sc - prev_sc, 2) if cur_sc is not None and prev_sc is not None else None,
            moves=top_dim_moves(rd.get("cur") or {}, rd.get("prev") or {}),
        ))

    # ---- 3. 策略变化 ----
    # 3a. 指数策略
    picks = [r["name"] for r in al.get("ranking", []) if r.get("pick")]
    recent = (al.get("holdings") or {}).get("recent") or []
    prev_rec = recent[-2] if len(recent) >= 2 else None
    prev_picks = prev_rec["h"] if prev_rec else []
    sw = (al.get("switches") or [])
    last_sw = sw[0] if sw else None
    hs_sx = sx_map.get("沪深300", {})
    hs_fast = (hs_sx.get("scores") or {}).get("fast")
    gated = ((al.get("backtest") or {}).get("stats") or {}).get("gated") or {}
    strat_alloc = dict(
        picks=picks, prev_picks=prev_picks, prev_date=prev_rec["d"] if prev_rec else None,
        changed=(sorted(picks) != sorted(prev_picks)),
        gate="持有" if (hs_fast is not None and hs_fast >= 0) else "空仓转短融",
        hs_fast=hs_fast,
        last_switch=last_sw,
        cagr=gated.get("cagr"), sharpe=gated.get("sharpe"), mdd=gated.get("mdd"),
    )

    # 3b. CTA 策略
    phist = ct.get("pool_history") or []
    cur_pool = {}
    prev_pool = {}
    pool_date = prev_date = None
    if len(phist) >= 2:
        pool_date, cur_pool = phist[-1]
        prev_date, prev_pool = phist[-2] if phist[-2][0] < pool_date else phist[-3]
    else:
        cur_pool = {r["sym"]: (1 if r["dir"] == "多" else -1) for r in ct.get("signals", []) if r.get("in_pool")}
    def short_code(k):
        return k.split("_", 1)[-1].split(".")[0]

    def fmt_pool(p):
        return [dict(sym=short_code(k), name=FUT_CN.get(short_code(k), short_code(k)), dir="多" if v > 0 else "空")
                for k, v in sorted(p.items(), key=lambda x: short_code(x[0]))]
    entered = [k for k in cur_pool if k not in prev_pool]
    exited = [k for k in prev_pool if k not in cur_pool]
    flipped = [k for k in cur_pool if k in prev_pool and cur_pool[k] != prev_pool[k]]
    cta_stats = (ct.get("backtest") or {}).get("stats") or {}
    strat_cta = dict(
        cur=fmt_pool(cur_pool), prev=fmt_pool(prev_pool), date=pool_date, prev_date=prev_date,
        entered=[FUT_CN.get(short_code(k), short_code(k)) for k in entered],
        exited=[FUT_CN.get(short_code(k), short_code(k)) for k in exited],
        flipped=[FUT_CN.get(short_code(k), short_code(k)) for k in flipped],
        changed=bool(entered or exited or flipped),
        cagr=cta_stats.get("cagr"), sharpe=cta_stats.get("sharpe"), mdd=cta_stats.get("mdd"),
    )

    # 3c. 股指期权策略
    mo_s = px["中证1000"].dropna()
    mo_s = mo_s[mo_s > 0]
    mo_p250 = mo_s.rolling(250, min_periods=120).rank(pct=True)
    wk_days = [d for d in mo_s.index if d <= ref][-6:]
    d_now, d_prev = wk_days[-1], wk_days[0]
    gap_now = round(float(mo_p250.loc[d_now] * 100 - 5.0), 2)
    gap_prev = round(float(mo_p250.loc[d_prev] * 100 - 5.0), 2) if pd.notna(mo_p250.loc[d_prev]) else None
    mon = (op.get("monitors") or [{}])[0]
    wk_trades = [t for t in op.get("trades", [])
                 if (pd.Timestamp(t["open"]) > ref - pd.Timedelta(days=7) and pd.Timestamp(t["open"]) <= ref)
                 or (pd.Timestamp(t["close"]) > ref - pd.Timedelta(days=7) and pd.Timestamp(t["close"]) <= ref)]
    ex924 = (op.get("ex924") or {}).get("combo") or {}
    strat_opt = dict(
        fired=bool(mon.get("reb_fire") or mon.get("fix_fire") or mon.get("lot_fire")),
        n_pos=len(op.get("positions") or []), n_pend=len(op.get("pending") or []),
        pct250=mon.get("pct250"), gap_now=gap_now, gap_prev=gap_prev,
        gap_delta=round(gap_now - gap_prev, 2) if gap_prev is not None else None,
        r5=mon.get("r5"), r20=mon.get("r20"),
        week_trades=wk_trades, ex924_ret=ex924.get("total_ret"),
        cagr=(op.get("stats", {}).get("combo") or {}).get("cagr"),
        sharpe=(op.get("stats", {}).get("combo") or {}).get("sharpe"),
        mdd=(op.get("stats", {}).get("combo") or {}).get("mdd"),
    )

    asof = max(x["asof"] for g in groups for x in g["rows"]) if any(g["rows"] for g in groups) else str(ref.date())
    payload = dict(asof=asof, ref_date=week_end, week_start=week_start, week_end=week_end,
                   groups=groups, watch=watch,
                   strategies=dict(alloc=strat_alloc, cta=strat_cta, option=strat_opt))
    js = "window.WAW = window.WAW || {};\nwindow.WAW.weekly_changes=%s;\n" % json.dumps(
        payload, ensure_ascii=False, separators=(",", ":"))
    open(OUT, "w", encoding="utf-8").write(js)
    print("本周变动总览 → %s（%.1f KB，基准日 %s）" % (OUT, os.path.getsize(OUT) / 1024, asof))
    for g in groups:
        if g["rows"]:
            top = max(g["rows"], key=lambda x: x["wk"])
            bot = min(g["rows"], key=lambda x: x["wk"])
            print("  %-10s 领涨 %s %+.2f%% ｜ 领跌 %s %+.2f%%" % (g["label"], top["name"], top["wk"], bot["name"], bot["wk"]))
    print("  策略调仓：指数 %s ｜ CTA 变 %s ｜ 期权成交 %d 笔" % (
        "有" if strat_alloc["changed"] else "无", "有" if strat_cta["changed"] else "无", len(wk_trades)))


if __name__ == "__main__":
    main()
