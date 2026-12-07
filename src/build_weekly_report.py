# -*- coding: utf-8 -*-
"""每周观察报告（券商研报风格）→ web/report_weekly.html

一、本周全球市场回顾：周涨跌图 + 明细表 + 要点解读（极值数据注解）
二、当前定位：阶段表（含周变动）+ 指标分位图 + 逐项解读（当前值/分位/周变动/解读）
三、策略表现与配置：10 年业绩（vs 沪深300/国债/黄金，对数轴）+ 今年以来对比
   + 本周信号与持仓 + 六维打分逐一详解 + 策略构建方案（结构化）

须在 phase/sixdim/alloc 构建之后运行（run.py 已注册）。
"""
import glob
import json
import os
import re
import sys
from datetime import datetime

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, APP_DATA, DATA_DIR  # noqa: E402
import fred  # noqa: E402

OUT = os.path.join(ROOT, "web", "report_weekly.html")

A_IDX = ["沪深300", "上证50", "创业板指", "科创50", "中证500", "中证1000", "中证2000"]
GLOBAL_IDX = [("SPX", "标普500"), ("IXIC", "纳斯达克"), ("N225", "日经225"),
              ("HSI", "恒生指数"), ("FTSE", "富时100"), ("GDAXI", "德国DAX"), ("KS11", "韩国综合")]
ALTS = ["黄金ETF", "国债ETF", "纳指ETF"]
WCOLORS = {"黄金ETF": "#B08D57", "国债ETF": "#5B8C7A", "纳指ETF": "#0E7C86",
           "短融ETF": "#9AA5B1", "沪深300": "#0A1830", "上证50": "#2F6BFF",
           "中证500": "#D23B3B", "中证1000": "#E8A33D", "中证2000": "#0E9F6E",
           "创业板指": "#7A5AF8", "科创50": "#C64F8C"}
DIMS = ["POL", "CAP", "BAS", "TEC", "SEN", "GLB"]
DIM_CN = {"POL": "政策面", "CAP": "资金面", "BAS": "基本面", "TEC": "技术面", "SEN": "情绪面", "GLB": "海外面"}
DIM_DESC = {
    "POL": "政策事件按方向与影响力打分（8 周半衰），乘以指数对政策的历史敏感度",
    "CAP": "ETF 份额（国家队/申赎）、融资余额与买入、期指基差",
    "BAS": "指数 PE 的 3 年滚动分位，越贵分越低",
    "TEC": "13 周动量、价格/52 周均线、13 周波动、距 3 年高点",
    "SEN": "上涨天数占比、5 日反转、低价股占比、拥挤度、净涨停、期权 PCR",
    "GLB": "美债利率/美元/VIX/Baa 利差合成，乘以指数敏感度",
}


def load_js(name):
    txt = open(os.path.join(ROOT, "web", name), encoding="utf-8").read()
    m = re.search(r"window\.WAW\.(\w+)=(\{.*\});", txt, re.S)
    return json.loads(m.group(2)) if m else None


REF_DATE = [None]   # 报告基准日（A 股最后交易日）；7×24 资产截断到此，避免周末数据混入"本周"


def wk_ret(s):
    s = s.dropna().sort_index()
    if REF_DATE[0] is not None:
        s = s[s.index <= REF_DATE[0]]
    if len(s) < 60:
        return None
    w = s.resample("W-FRI").last().dropna()
    if len(w) < 2:
        return None
    rets = w.pct_change().dropna() * 100
    wk = float(rets.iloc[-1])
    w52 = rets.iloc[-52:]
    pct = round(float((w52 <= wk).mean()) * 100)
    prev_year = s[s.index < "%d-01-01" % s.index[-1].year]
    ytd = float(s.iloc[-1] / prev_year.iloc[-1] - 1) * 100 if len(prev_year) else None
    return dict(wk=round(wk, 1), ytd=round(ytd, 1) if ytd is not None else None,
                last=round(float(s.iloc[-1]), 1), asof=str(s.index[-1].date()), pct=pct)


def global_series(code):
    fs = sorted(glob.glob(os.path.join(DATA_DIR, "ml_data", "index_global", "*.parquet")))
    if not fs:
        return None
    d = pd.concat([pd.read_parquet(f, columns=["ts_code", "trade_date", "close"]) for f in fs],
                  ignore_index=True)
    d = d[d.ts_code == code]
    if not len(d):
        return None
    d["d"] = pd.to_datetime(d["trade_date"].astype(str))
    return d.sort_values("d").drop_duplicates("d").set_index("d")["close"].astype(float)


def etf_ret(code):
    """ETF 日收益序列（pct_chg，复权口径）。"""
    d = pd.read_csv(os.path.join(DATA_DIR, "alt_etf_daily.csv"),
                    usecols=["ts_code", "trade_date", "pct_chg"])
    d = d[d.ts_code == code]
    d["d"] = pd.to_datetime(d["trade_date"].astype(str))
    return d.sort_values("d").drop_duplicates("d").set_index("d")["pct_chg"].astype(float) / 100


def etf_series(code):
    """ETF 累计净值（用 pct_chg 复权收益重建，避免份额拆分导致 close 跳变失真）。"""
    return (1 + etf_ret(code).fillna(0)).cumprod()


def bond_series():
    """10年国债ETF（511260，2017-08 上市）；之前用 5年期国债ETF（511010）日收益拼接，凑足 10 年。"""
    long_ = etf_ret("511260.SH")
    short_ = etf_ret("511010.SH")
    pre = short_[short_.index < long_.index.min()]
    r = pd.concat([pre, long_])
    return (1 + r.fillna(0)).cumprod()


def csv_series(fp, dcol, vcol):
    d = pd.read_csv(fp)
    d[dcol] = pd.to_datetime(d[dcol])
    return d.sort_values(dcol).drop_duplicates(dcol).set_index(dcol)[vcol].astype(float)


def ytd_of(s):
    s = s.dropna()
    prev = s[s.index < "%d-01-01" % s.index[-1].year]
    return round(float(s.iloc[-1] / prev.iloc[-1] - 1) * 100, 1) if len(prev) else None


def main():
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    REF_DATE[0] = px.index.max()

    # ---- 一、全球资产 ----
    assets = []
    for n in A_IDX:
        r = wk_ret(px[n].replace(0, np.nan))
        if r:
            assets.append(dict(name=n, grp="A股", **r))
    for code, nm in GLOBAL_IDX:
        r = wk_ret(global_series(code))
        if r:
            assets.append(dict(name=nm, grp="海外", **r))
    for code, nm, grp in [("518880.SH", "黄金ETF", "商品"), ("511260.SH", "10年国债ETF", "债券"),
                          ("513100.SH", "纳指ETF", "海外"), ("511360.SH", "短融ETF", "债券")]:
        r = wk_ret(etf_series(code))
        if r:
            assets.append(dict(name=nm, grp=grp, **r))
    rows = fred.series("DCOILBRENTEU")
    if rows:
        s = pd.Series({pd.Timestamp(k): float(v) for k, v in rows.items() if v != "."}).sort_index()
        r = wk_ret(s)
        if r:
            assets.append(dict(name="布伦特原油", grp="商品", **r))
    for fp, nm, grp in [("silver_daily.csv", "白银", "商品"), ("btc_daily.csv", "比特币", "加密")]:
        p = os.path.join(APP_DATA, fp)
        if os.path.exists(p):
            r = wk_ret(csv_series(p, "date", "close"))
            if r:
                assets.append(dict(name=nm, grp=grp, **r))
    asof = max(a["asof"] for a in assets)
    assets.sort(key=lambda x: -x["wk"])

    # 要点解读：极值数据注解
    bullets = []
    for a in assets:
        if abs(a["wk"]) >= 2:
            if a["pct"] >= 95:
                note = "为近一年最大单周涨幅之一"
            elif a["pct"] <= 5:
                note = "为近一年最大单周跌幅之一"
            elif a["pct"] >= 80:
                note = "处于近一年周涨幅前 20%"
            elif a["pct"] <= 20:
                note = "处于近一年周跌幅前 20%"
            else:
                note = ""
            bullets.append("%s <b class='%s'>%+.1f%%</b>%s" % (
                a["name"], "up" if a["wk"] >= 0 else "dn", a["wk"],
                ("，" + note) if note else ""))

    # ---- 二、定位 ----
    P = load_js("phase.js")
    S = load_js("sixdim.js")
    A = load_js("alloc.js")
    phase_rows = []
    for it in P["indices"]:
        hs = it.get("hist_sub") or {}
        pe = next((g for g in it["gauges"] if g["name"].startswith("估值")), None)
        b = it.get("band") or []
        chg = ""
        if len(b) >= 2:
            if (b[-1]["m"], b[-1]["s"]) != (b[-2]["m"], b[-2]["s"]):
                chg = "%s·%s → %s·%s" % (b[-2]["m"], b[-2]["s"], b[-1]["m"], b[-1]["s"])
        phase_rows.append(dict(name=it["name"], main=it["main"], sub=it["sub"], weeks=it["weeks"],
                               avg=hs.get("avg_w"), pe=pe["pct"] if pe else None, chg=chg or "—"))
    h300 = next(x for x in P["indices"] if x["key"] == "沪深300")

    def prev_pct(hist):
        if len(hist) < 60:
            return None
        return round(float((np.array(hist[:-1]) <= hist[-2]).mean()) * 100)

    def gauge_note(name, pct, dp):
        zone = "极端高位" if pct >= 80 else ("极端低位" if pct <= 20 else "中性区间")
        direc = "上升" if dp >= 2 else ("回落" if dp <= -2 else "持平")
        extra = ""
        if "估值" in name:
            extra = "，安全边际偏薄" if pct >= 70 else ("，估值具备吸引力" if pct <= 30 else "")
        elif "热度" in name and pct >= 80:
            extra = "，交易拥挤、警惕波动放大"
        elif "杠杆" in name and pct <= 20:
            extra = "，杠杆出清较充分"
        elif "动量" in name and pct <= 30:
            extra = "，趋势仍弱"
        return "%s，本周%s（%+.0fpp）%s" % (zone, direc, dp, extra)

    gauge_rows = []
    for g in h300["gauges"]:
        pp = prev_pct(g.get("hist") or [])
        dp = (g["pct"] - pp) if pp is not None else 0
        gauge_rows.append(dict(name=g["name"], cur=g.get("cur"), pct=g["pct"], dp=dp,
                               note=gauge_note(g["name"], g["pct"], dp)))

    # ---- 三、策略 ----
    item300 = next(x for x in S["indices"] if x["key"] == "沪深300")
    sc = item300["scores"]
    hold = sc["fast"] is not None and sc["fast"] >= 0
    picks = [r["name"] for r in A["ranking"] if r["pick"]]
    wcomp = [dict(n=(p if (hold or p in ALTS) else "短融ETF"), w=50) for p in picks]
    wk_start = (pd.Timestamp(asof) - pd.Timedelta(days=4)).strftime("%Y-%m-%d")
    sw = [x for x in (A.get("switches") or []) if x["d"] >= wk_start]
    adj = ("本周调仓：" + "；".join("%s 换出 %s、换入 %s" % (
        x["d"], "、".join(x["out"]) or "—", "、".join(x["inn"]) or "—") for x in sw)) if sw else \
        ("本周无调仓，维持 " + " + ".join(picks) + "（各 50%）")
    g = A["backtest"]["stats"]["gated"]

    # 10 年净值对比（策略 vs 沪深300 vs 国债ETF vs 黄金ETF，按 alloc 周轴对齐）
    dates10 = A["backtest"]["dates"]
    idx = pd.to_datetime(dates10)

    def align_nav(series):
        w = series.resample("W-FRI").last().reindex(idx).ffill().dropna()
        w = w[w.index >= idx[0]]
        base = float(w.iloc[0])
        return [round(float(v / base - 1), 3) for v in w.values], [d.strftime("%Y-%m-%d") for d in w.index]

    nav300, d300 = align_nav(px["沪深300"].replace(0, np.nan))
    navbond, dbond = align_nav(bond_series())
    navgold, dgold = align_nav(etf_series("518880.SH"))
    ytd_rows = [
        ("本策略", ytd_of(pd.Series([1 + v for v in A["backtest"]["gated"]], index=idx))),
        ("沪深300", ytd_of(px["沪深300"].replace(0, np.nan))),
        ("10年国债ETF", ytd_of(bond_series())),
        ("黄金ETF", ytd_of(etf_series("518880.SH"))),
        ("7 股指等权", ytd_of(pd.Series([1 + v for v in A["backtest"]["benchmark"]], index=idx))),
    ]

    # 六维逐一详解
    radar = item300["radar"]["fast"]
    det = item300.get("detail", {}).get("fast") or []

    def dim_of(iid):
        return next((r["dim"] for r in det if r["id"] == iid), None)

    dim_cards = []
    for k in DIMS:
        cur = (radar["cur"] or {}).get(k)
        prv = (radar["prev"] or {}).get(k)
        inds = [r for r in det if r["dim"] == k]
        ind_txt = "、".join("%s %s" % (r["name"].split("（")[0],
                                       ("+" if (r.get("z") or 0) > 0 else "") + ("%.2f" % r["z"]) if r.get("z") is not None else "—")
                            for r in inds[:4]) or "暂无可用指标"
        dim_cards.append(dict(
            name=DIM_CN[k], cur=cur, prv=prv,
            dp=(cur - prv) if (cur is not None and prv is not None) else None,
            desc=DIM_DESC[k], inds=ind_txt))

    sig_txt = ("周度评分 <b>%+.2f</b> ≥ 0 → <b class='up'>持有股票</b>" % sc["fast"]) if hold else \
              ("周度评分 <b>%+.2f</b> &lt; 0 → <b>股票仓位换短融</b>" % sc["fast"])
    pos_color = {"牛市": "#D23B3B", "熊市": "#0E9F6E", "震荡市": "#8A97A8"}

    # ---- HTML 组装 ----
    def td_cls(v):
        return "up" if (v or 0) >= 0 else "dn"

    asset_rows = "".join(
        "<tr><td class='l'>%s</td><td class='l muted'>%s</td><td>%.1f</td>"
        "<td class='%s'>%+.1f%%</td><td class='%s'>%s</td><td class='muted'>%s</td></tr>" % (
            a["name"], a["grp"], a["last"], td_cls(a["wk"]), a["wk"],
            td_cls(a["ytd"]), ("%+.1f%%" % a["ytd"]) if a["ytd"] is not None else "—", a["asof"])
        for a in assets)
    bullet_html = "".join("<li>%s</li>" % b for b in bullets[:6])
    phase_tbl = "".join(
        "<tr><td class='l'>%s</td><td><span class='tag' style='background:%s'>%s</span></td>"
        "<td>%s</td><td>%d 周</td><td>%s 周</td><td>%s</td><td class='muted'>%s</td></tr>" % (
            r["name"], pos_color.get(r["main"], "#8A97A8"), r["main"], r["sub"], r["weeks"],
            ("%.1f" % r["avg"]) if r["avg"] else "—",
            ("%d%%" % r["pe"]) if r["pe"] is not None else "—", r["chg"])
        for r in phase_rows)
    gauge_tbl = "".join(
        "<tr><td class='l'>%s</td><td>%s</td><td>%d%%</td><td class='%s'>%+.0fpp</td><td class='l muted'>%s</td></tr>" % (
            r["name"], ("%.1f" % r["cur"]) if r["cur"] is not None else "—", r["pct"],
            "up" if r["dp"] >= 0 else "dn", r["dp"], r["note"])
        for r in gauge_rows)
    ytd_tbl = "".join(
        "<tr><td class='l'>%s</td><td class='%s'>%s</td></tr>" % (
            n, td_cls(v), ("%+.1f%%" % v) if v is not None else "—")
        for n, v in ytd_rows)
    wbar = "".join(
        "<div class='wseg' style='width:%d%%;background:%s'><span>%s %d%%</span></div>" % (
            c["w"], WCOLORS.get(c["n"], "#0A1830"), c["n"], c["w"]) for c in wcomp)
    mcells = "".join("<div class='mcell'><div class='mk'>%s</div><div class='mv'>%s</div></div>" % kv
                     for kv in [("年化收益", "%+.1f%%" % g["cagr"]), ("夏普", "%.2f" % g["sharpe"]),
                                ("最大回撤", "%.1f%%" % g["mdd"]), ("年化波动", "%.1f%%" % g["vol"]),
                                ("Sortino", "%.2f" % g["sortino"]), ("最长水下", "%d 周" % g["max_uw"]),
                                ("月度胜率", "%d%%" % A["month_win"]), ("年化换手", "%.1f 倍" % A["turnover"])])

    def dim_card(c):
        cur = "%+.2f" % c["cur"] if c["cur"] is not None else "—"
        dp = ""
        if c["dp"] is not None:
            arrow = "↑" if c["dp"] > 0.02 else ("↓" if c["dp"] < -0.02 else "→")
            dp = "<span class='%s'>%s %+.2f</span>" % ("up" if c["dp"] > 0 else "dn", arrow, c["dp"])
        return ("<div class='dcard'><div class='dc-h'><b>%s</b><span class='dc-v'>%s</span></div>"
                "<div class='dc-dp'>较上周 %s</div>"
                "<div class='dc-desc'>%s</div>"
                "<div class='dc-inds'>%s</div></div>") % (c["name"], cur, dp or "—", c["desc"], c["inds"])

    dim_html = "".join(dim_card(c) for c in dim_cards)
    stage_chg = [r for r in phase_rows if r["chg"] != "—"]
    stage_txt = ("；".join("%s %s" % (r["name"], r["chg"]) for r in stage_chg)) if stage_chg else "各指数阶段与上周相同"

    DATA = dict(
        assets=assets,
        gauges=[dict(name=r["name"], pct=r["pct"]) for r in gauge_rows],
        perf=dict(
            d300=d300, n300=nav300, dbond=dbond, nbond=navbond, dgold=dgold, ngold=navgold,
            dates=dates10, g=A["backtest"]["gated"]),
        radar_dims=[DIM_CN[k] for k in DIMS],
        radar_cur=[round(((max(-1, min(1, (radar["cur"] or {}).get(k) or 0))) + 1) * 50) for k in DIMS],
        radar_prev=[round(((max(-1, min(1, (radar["prev"] or {}).get(k) or 0))) + 1) * 50) for k in DIMS],
    )

    html = TEMPLATE
    for k, v in [("__ASOF__", asof), ("__GEN__", datetime.now().strftime("%Y-%m-%d %H:%M")),
                 ("__ASSET_ROWS__", asset_rows), ("__BULLETS__", bullet_html),
                 ("__PHASE_TBL__", phase_tbl), ("__GAUGE_TBL__", gauge_tbl),
                 ("__STAGE_TXT__", stage_txt), ("__YTD_TBL__", ytd_tbl),
                 ("__SIG__", sig_txt), ("__ADJ__", adj), ("__WBAR__", wbar),
                 ("__MCELLS__", mcells), ("__DIMS__", dim_html),
                 ("__CONF__", item300["confidence"] or "—"),
                 ("__DATA__", json.dumps(DATA, ensure_ascii=False))]:
        html = html.replace(k, v)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(html)
    print("周报 → %s（%.0f KB，%d 项资产，截至 %s）" % (
        OUT, os.path.getsize(OUT) / 1024, len(assets), asof))
    print("信号：%s ｜ %s" % ("持有" if hold else "空仓", adj))


TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>Where are we? 每周观察 · __ASOF__</title>
<style>
  :root { --ink:#0A1220; --ink2:#2A3646; --muted:#5B6979; --faint:#8A97A8; --line:#EEF2F8;
          --line2:#E5EBF3; --blue:#2F6BFF; --navy:#0A1830; --up:#D23B3B; --down:#0E9F6E; }
  * { margin:0; padding:0; box-sizing:border-box; }
  body { font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif; color:var(--ink);
         background:#fff; max-width:960px; margin:0 auto; padding:48px 40px 60px; line-height:1.7; }
  .kicker { font-size:12px; letter-spacing:.18em; color:var(--blue); font-weight:700; }
  h1 { font-size:34px; letter-spacing:-.02em; margin:8px 0 4px; }
  .sub { color:var(--muted); font-size:13px; margin-bottom:36px; }
  h2 { font-size:21px; margin:42px 0 6px; padding-top:28px; border-top:1px solid var(--line); letter-spacing:-.01em; }
  h2:first-of-type { border-top:0; padding-top:0; }
  h3 { font-size:15px; margin:24px 0 8px; color:var(--ink); }
  .h2sub { color:var(--faint); font-size:12.5px; margin-bottom:16px; }
  table { width:100%; border-collapse:collapse; font-size:13px; margin:10px 0 6px; }
  th { text-align:right; color:var(--faint); font-weight:500; padding:7px 8px; border-bottom:1px solid var(--line2); font-size:12px; }
  td { text-align:right; padding:7px 8px; border-bottom:1px dashed var(--line); font-variant-numeric:tabular-nums; }
  th.l, td.l { text-align:left; }
  .up { color:var(--up); font-weight:600; } .dn { color:var(--down); font-weight:600; }
  .muted { color:var(--faint); font-weight:400; font-size:12px; }
  .tag { display:inline-block; padding:2px 10px; border-radius:999px; color:#fff; font-size:12px; font-weight:600; }
  .chart { width:100%; }
  .sig { font-size:16px; margin:14px 0 10px; }
  ul.bullets { margin:10px 0 4px 18px; font-size:13.5px; }
  ul.bullets li { margin-bottom:5px; }
  .wbar-track { display:flex; height:34px; border-radius:8px; overflow:hidden; margin:10px 0 6px; max-width:520px; }
  .wseg { display:flex; align-items:center; justify-content:center; }
  .wseg span { color:#fff; font-size:12.5px; font-weight:700; }
  .mgrid { display:grid; grid-template-columns:repeat(4,1fr); gap:16px 24px; margin:16px 0 8px; }
  .mcell .mk { font-size:12px; color:var(--muted); }
  .mcell .mv { font-size:21px; font-weight:700; margin-top:3px; font-variant-numeric:tabular-nums; }
  .note { color:var(--faint); font-size:12px; margin-top:8px; }
  .grid2 { display:grid; grid-template-columns:1fr 1fr; gap:28px; align-items:start; }
  .dgrid { display:grid; grid-template-columns:1fr 1fr; gap:14px; margin-top:12px; }
  .dcard { border:1px solid var(--line2); border-radius:10px; padding:12px 16px; }
  .dc-h { display:flex; justify-content:space-between; align-items:baseline; }
  .dc-h b { font-size:14.5px; }
  .dc-v { font-size:19px; font-weight:700; font-variant-numeric:tabular-nums; }
  .dc-dp { font-size:12px; margin:2px 0 6px; }
  .dc-desc { font-size:12px; color:var(--muted); line-height:1.6; }
  .dc-inds { font-size:11.5px; color:var(--faint); margin-top:6px; line-height:1.6; }
  .pgrid { display:grid; grid-template-columns:1fr 1fr; gap:16px; margin-top:12px; }
  .pcard { background:#F7F9FC; border-radius:10px; padding:14px 18px; font-size:13px; color:var(--ink2); }
  .pcard b.t { display:block; font-size:13.5px; margin-bottom:6px; color:var(--ink); }
  .pcard ul { margin-left:16px; } .pcard li { margin-bottom:4px; }
  .foot { margin-top:44px; padding-top:14px; border-top:1px solid var(--line); color:var(--faint); font-size:11.5px; }
  @media print { body { padding:20px; } .chart { page-break-inside:avoid; } }
</style>
</head>
<body>
  <div class="kicker">WHERE ARE WE? · WEEKLY</div>
  <h1>每周观察</h1>
  <div class="sub">数据截至 __ASOF__（周五收盘）· 生成于 __GEN__</div>

  <h2>一、本周全球市场回顾</h2>
  <div class="h2sub">主要股指 / 商品 / 债券 / 加密 · 按本周涨跌排序</div>
  <div id="c-assets" class="chart" style="height:460px"></div>
  <ul class="bullets">__BULLETS__</ul>
  <table><tr><th class="l">资产</th><th class="l">类别</th><th>最新</th><th>本周</th><th>年初至今</th><th class="l">截至</th></tr>
  __ASSET_ROWS__</table>
  <div class="note">海外指数与布伦特为公开行情（部分截至日早于周五，见"截至"列）；商品与海外敞口同时给出场内 ETF 口径，以便与组合对照。</div>

  <h2>二、当前定位</h2>
  <div class="h2sub">本周阶段变动：__STAGE_TXT__</div>
  <table><tr><th class="l">指数</th><th>大类</th><th>子状态</th><th>已持续</th><th>历史平均</th><th>PE 分位</th><th class="l">本周变动</th></tr>
  __PHASE_TBL__</table>

  <h3>沪深300 · 关键指标本周变动与解读</h3>
  <div id="c-gauge" class="chart" style="height:270px"></div>
  <table><tr><th class="l">指标</th><th>当前值</th><th>10 年分位</th><th>周变动</th><th class="l">解读</th></tr>
  __GAUGE_TBL__</table>

  <h2>三、策略表现与配置</h2>
  <div class="h2sub">11 资产池 · Top2 各半仓轮动 + A股六维评分闸门 · 双边万五已扣</div>

  <h3>3.1 业绩：近 10 年净值（对数轴）与今年以来</h3>
  <div id="c-perf" class="chart" style="height:340px"></div>
  <div class="fnote" style="font-size:11px;color:#8A97A8;margin:-4px 0 8px;">10年国债ETF 2017-08 上市，此前用 5年期国债ETF（511010）拼接。</div>
  <div class="grid2">
    <div><table><tr><th class="l">今年以来（YTD）</th><th>收益</th></tr>__YTD_TBL__</table></div>
    <div><div class="mgrid" style="grid-template-columns:repeat(2,1fr)">__MCELLS__</div></div>
  </div>

  <h3>3.2 本周信号与持仓</h3>
  <div class="sig">__SIG__（置信度 __CONF__）</div>
  <div class="wbar-track">__WBAR__</div>
  <div class="note">__ADJ__</div>

  <h3>3.3 六维打分详解（沪深300 · 本周 vs 上周）</h3>
  <div class="grid2">
    <div id="c-radar" class="chart" style="height:300px"></div>
    <div class="dgrid" style="grid-template-columns:1fr">__DIMS__</div>
  </div>

  <h3>3.4 策略构建方案</h3>
  <div class="pgrid">
    <div class="pcard"><b class="t">① 配置层 · 选什么（周频）</b>
      <ul><li>资产池：7 个股指 + 黄金ETF + 10年国债ETF + 纳指ETF</li>
      <li>打分：52 周相对强度 + PE 分位（仅股指）+ 距 3 年高点 + 低波动</li>
      <li>持仓：得分前 2 名各半仓；跌出前 4 名才换仓（缓冲降换手）</li></ul></div>
    <div class="pcard"><b class="t">② 闸门层 · A股要不要拿（周频）</b>
      <ul><li>沪深300 六维评分（上表）：政策/资金/基本面/技术/情绪/海外</li>
      <li>指标权重按当前市场状态的历史有效性自适应（无未来函数）</li>
      <li>评分 &lt; 0 时 A股仓位换短融ETF；黄金/国债/纳指不受影响</li></ul></div>
  </div>

  <div class="foot">Where are we? · 每周观察 ｜ 指数/ETF 为交易所收盘，海外指数为公开行情；回测含双边万五成本、信号滞后 1 周；
  参数全部先验、无样本内拟合。历史规律不构成投资建议。</div>

<script src="echarts.min.js"></script>
<script>
var D = __DATA__;
var UP = '#D23B3B', DOWN = '#0E9F6E', NAVY = '#0A1830', MUTED = '#5B6979', FAINT = '#8A97A8', GRID = '#EEF2F8';
function mk(id) { return echarts.init(document.getElementById(id)); }

var c1 = mk('c-assets');
c1.setOption({ animation: false,
  grid: { left: 90, right: 60, top: 10, bottom: 24 },
  tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' },
    formatter: function(ps) { var d = D.assets[ps[0].dataIndex];
      return d.name + '（' + d.grp + '）<br>本周 <b>' + (d.wk>0?'+':'') + d.wk + '%</b>' +
        (d.ytd==null?'':'<br>年初至今 ' + (d.ytd>0?'+':'') + d.ytd + '%'); } },
  xAxis: { type: 'value', axisLabel: { color: FAINT, fontSize: 10, formatter: '{value}%' },
    splitLine: { lineStyle: { color: GRID } } },
  yAxis: { type: 'category', inverse: true, data: D.assets.map(function(a){return a.name;}),
    axisLabel: { color: '#2A3646', fontSize: 11.5 }, axisTick: { show: false },
    axisLine: { lineStyle: { color: GRID } } },
  series: [{ type: 'bar', barWidth: '58%',
    data: D.assets.map(function(a){ return { value: a.wk, itemStyle: { color: a.wk >= 0 ? UP : DOWN } }; }),
    label: { show: true, position: 'right', fontSize: 10.5, color: MUTED,
      formatter: function(p){ return (p.value>0?'+':'') + p.value.toFixed(1) + '%'; } } }] });

var c2 = mk('c-gauge');
c2.setOption({ animation: false,
  grid: { left: 150, right: 50, top: 10, bottom: 24 },
  xAxis: { type: 'value', min: 0, max: 100, axisLabel: { color: FAINT, fontSize: 10, formatter: '{value}%' },
    splitLine: { lineStyle: { color: GRID } } },
  yAxis: { type: 'category', inverse: true, data: D.gauges.map(function(g){return g.name;}),
    axisLabel: { color: '#2A3646', fontSize: 11.5 }, axisTick: { show: false },
    axisLine: { lineStyle: { color: GRID } } },
  series: [{ type: 'bar', barWidth: '52%',
    data: D.gauges.map(function(g){ return { value: g.pct,
      itemStyle: { color: (g.pct <= 20 || g.pct >= 80) ? '#C77D2E' : '#2F6BFF' } }; }),
    markLine: { silent: true, symbol: 'none', label: { show: false },
      lineStyle: { color: 'rgba(10,24,48,.2)', type: 'dashed' }, data: [{ xAxis: 20 }, { xAxis: 80 }] },
    label: { show: true, position: 'right', fontSize: 10.5, color: MUTED,
      formatter: function(p){ return p.value + '%'; } } }] });

var c3 = mk('c-radar');
c3.setOption({ animation: false,
  legend: { bottom: 0, itemWidth: 10, itemHeight: 2, textStyle: { color: MUTED, fontSize: 11 } },
  radar: { indicator: D.radar_dims.map(function(n){return {name:n, max:100, min:0};}),
    radius: '62%', center: ['50%','48%'], axisName: { color: MUTED, fontSize: 11 },
    splitLine: { lineStyle: { color: 'rgba(10,24,48,.08)' } },
    splitArea: { areaStyle: { color: ['#FFFFFF','#FAFBFD'] } },
    axisLine: { lineStyle: { color: 'rgba(10,24,48,.08)' } } },
  series: [{ type: 'radar', symbol: 'circle', symbolSize: 3,
    data: [
      { value: D.radar_cur, name: '本周', lineStyle: { width: 2, color: NAVY },
        itemStyle: { color: NAVY }, areaStyle: { opacity: .12 } },
      { value: D.radar_prev, name: '上周', lineStyle: { width: 1.2, color: '#2F6BFF' },
        itemStyle: { color: '#2F6BFF' } }] }] });

var c4 = mk('c-perf');
c4.setOption({ animation: false,
  grid: { left: 52, right: 20, top: 30, bottom: 26 },
  legend: { top: 0, left: 0, itemWidth: 10, itemHeight: 2, textStyle: { color: MUTED, fontSize: 10.5 } },
  tooltip: { trigger: 'axis', valueFormatter: function(v){ return v==null?'—':(v*100).toFixed(0)+'%'; } },
  xAxis: { type: 'category', data: D.perf.dates, axisLabel: { color: FAINT, fontSize: 10, hideOverlap: true },
    axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } },
  yAxis: { type: 'log', logBase: 10, min: 'dataMin',
    axisLabel: { color: FAINT, fontSize: 10, formatter: function(v){ return ((v-1)*100).toFixed(0)+'%'; } },
    splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
  series: [
    { name: '本策略', type: 'line', data: D.perf.g.map(function(v){return 1+v;}), showSymbol: false, smooth: true,
      lineStyle: { width: 2.2, color: NAVY }, itemStyle: { color: NAVY }, z: 5 },
    { name: '沪深300', type: 'line', data: D.perf.n300.map(function(v){return 1+v;}), showSymbol: false, smooth: true,
      lineStyle: { width: 1.1, color: 'rgba(10,24,48,.4)' }, itemStyle: { color: 'rgba(10,24,48,.4)' } },
    { name: '10年国债ETF', type: 'line', data: D.perf.nbond.map(function(v){return 1+v;}), showSymbol: false, smooth: true,
      lineStyle: { width: 1.1, color: '#5B8C7A' }, itemStyle: { color: '#5B8C7A' } },
    { name: '黄金ETF', type: 'line', data: D.perf.ngold.map(function(v){return 1+v;}), showSymbol: false, smooth: true,
      lineStyle: { width: 1.1, color: '#B08D57' }, itemStyle: { color: '#B08D57' } }] });
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
