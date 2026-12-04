# -*- coding: utf-8 -*-
"""首页与 A股温度计 → web/home.js

三块：
  1. world       七个市场的年内涨跌幅（地图打点）
  2. commodities 黄金 / 原油 / 比特币（比特币暂缺）
  3. thermo      市场温度计：基本面 / 资金面 / 情绪面 / 技术面
  4. bear_overlay 沪深300 各轮熊市从高点归零后的叠加
"""
import datetime
import glob
import json
import os
import re
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import (INDEX_CSV, OVERSEAS_DIR, DATA_DIR, CACHE_DIR, GOLD_BRENT_CSV,  # noqa: E402
                     BTC_CSV, SILVER_CSV)

OUT = os.path.join(ROOT, "web", "home.js")
WIN = 1250


def _xlsx(code):
    fp = os.path.join(OVERSEAS_DIR, "K线导出_%s_日线数据.xlsx" % code)
    if not os.path.exists(fp):
        return None
    d = pd.read_excel(fp)
    dt = pd.to_datetime(d["交易时间"], errors="coerce")
    v = pd.to_numeric(d["收盘价"], errors="coerce")
    s = pd.DataFrame({"d": dt, "v": v}).dropna().sort_values("d").set_index("d")["v"]
    return s


def _global(code):
    fs = sorted(glob.glob(os.path.join(DATA_DIR, "ml_data", "index_global", "*.parquet")))
    if not fs:
        return None
    d = pd.concat([pd.read_parquet(f, columns=["ts_code", "trade_date", "close"]) for f in fs],
                  ignore_index=True)
    d = d[d.ts_code == code]
    if not len(d):
        return None
    d["d"] = pd.to_datetime(d["trade_date"].astype(str))
    return d.sort_values("d").set_index("d")["close"].astype(float)


def ytd(s):
    """年内涨跌幅：以上一年最后一个交易日收盘为基准（国际通行口径）。

    注意：index_global parquet 缺 2026 年 1 月整月（12-31 → 02-12），
    用「年内第一条」当基准会把 2 月中的点位当年初，必须用去年收盘。
    """
    if s is None or not len(s):
        return None
    s = s.dropna()
    last = s.index[-1]
    prev = s[s.index < "%d-01-01" % last.year]
    if not len(prev):
        return None
    base = float(prev.iloc[-1])
    v = round(float(s.iloc[-1] / base - 1) * 100, 1)
    return (0.0 if v == 0 else v), round(float(s.iloc[-1]), 1)


def build_world():
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    specs = [
        ("cn300", "沪深300", "中国", 31.23, 121.47, px.get("沪深300"), "a-share", "left"),
        ("hk", "恒生指数", "中国香港", 22.32, 114.17, _xlsx("HSI"), None, "left"),
        ("jp", "日经225", "日本", 35.68, 139.69, _xlsx("N225"), "jp", "bottom"),
        ("kr", "韩国综合", "韩国", 37.57, 126.98, _xlsx("KS11"), None, "top"),
        ("in", "印度SENSEX", "印度", 19.08, 72.88, _xlsx("SENSEX"), None, "left"),
        ("de", "德国DAX", "德国", 50.11, 8.68, _global("GDAXI"), None, "right"),
        ("fr", "法国CAC40", "法国", 48.86, 2.35, _xlsx("FCHI"), None, "left"),
        ("uk", "英国富时100", "英国", 51.51, -0.13, _xlsx("FTSE"), None, "top"),
        ("tw", "台湾加权", "中国台湾", 25.03, 121.57, _xlsx("TWII"), None, "bottom"),
        ("sg", "新加坡STI", "新加坡", 1.35, 103.82, _xlsx("STI"), None, "bottom"),
        ("ca", "加拿大TSX", "加拿大", 43.65, -79.38, _global("SPTSX"), None, "left"),
        ("br", "巴西IBOVESPA", "巴西", -23.55, -46.63, _global("IBOVESPA"), None, "right"),
        ("au", "澳洲ASX200", "澳大利亚", -33.87, 151.21, _global("AS51"), None, "bottom"),
    ]
    # 地图标签用的短名（国旗已经表明国家，标签只留指数名）
    SHORT = {"cn300": "沪深300", "hk": "恒生指数", "jp": "日经225", "kr": "韩国综合",
             "in": "印度SENSEX", "de": "德国DAX", "fr": "法国CAC40", "uk": "富时100",
             "tw": "台湾加权", "sg": "新加坡STI", "ca": "S&P/TSX", "br": "IBOVESPA", "au": "ASX200"}
    out = []
    for key, name, country, lat, lon, s, href, pos in specs:
        y = ytd(s)
        if y is None:
            continue
        out.append(dict(key=key, name=name, short=SHORT.get(key, name), country=country,
                        lat=lat, lon=lon, ytd=y[0], last=y[1], href=href, pos=pos,
                        primary=(key == "cn300")))

    # 美国三大指数合成一个点位，悬浮/标签里列三个
    us = []
    for code, nm in [("SPX", "标普500"), ("IXIC", "纳斯达克"), ("DJIA", "道琼斯")]:
        y = ytd(_xlsx(code))
        if y:
            us.append(dict(name=nm, ytd=y[0], last=y[1]))
    if us:
        out.append(dict(key="us", name="美国", short="标普500", country="美国", lat=40.7, lon=-74.0,
                        ytd=us[0]["ytd"], last=us[0]["last"], href="us", pos="right",
                        primary=False, group=us))
    return out


def build_commodities():
    out = []
    g = None
    if os.path.exists(GOLD_BRENT_CSV):
        g = pd.read_csv(GOLD_BRENT_CSV, parse_dates=["date"]).set_index("date").sort_index()
        if "gold" in g.columns:
            y = ytd(g["gold"].dropna())
            if y:
                out.append(dict(key="gold", name="黄金", unit="美元/盎司", ytd=y[0], last=y[1]))
    # 白银紧跟在黄金下面
    if os.path.exists(SILVER_CSV):
        sv = pd.read_csv(SILVER_CSV, parse_dates=["date"]).set_index("date").sort_index()["close"]
        y = ytd(pd.to_numeric(sv, errors="coerce").dropna())
        if y:
            out.append(dict(key="silver", name="白银", unit="美元/盎司", ytd=y[0], last=y[1]))
    if g is not None and "brent" in g.columns:
        y = ytd(g["brent"].dropna())
        if y:
            out.append(dict(key="brent", name="布伦特原油", unit="美元/桶", ytd=y[0], last=y[1]))
    # 比特币：币安公共镜像，缺失时保留「未上线」占位
    y = None
    if os.path.exists(BTC_CSV):
        b = pd.read_csv(BTC_CSV, parse_dates=["date"]).set_index("date").sort_index()["close"]
        y = ytd(pd.to_numeric(b, errors="coerce").dropna())
    out.append(dict(key="btc", name="比特币", unit="美元",
                    ytd=y[0] if y else None, last=y[1] if y else None))
    return out


def _pct(df):
    return df.rolling(WIN, min_periods=250).rank(pct=True) * 100


def build_thermo():
    m = pd.read_parquet(os.path.join(CACHE_DIR, "market_daily.parquet"))
    m["date"] = pd.to_datetime(m["date"])
    pre = os.path.join(CACHE_DIR, "market_daily_pre2016.parquet")
    if os.path.exists(pre):
        p = pd.read_parquet(pre)
        p["date"] = pd.to_datetime(p["date"])
        p["total_mv"] = pd.to_numeric(p["total_mv"], errors="coerce") / 1e4
        keep = [c for c in m.columns if c in p.columns]
        m = pd.concat([p[keep], m], ignore_index=True).drop_duplicates("date")
    m = m.sort_values("date").set_index("date")

    tech = _pct(m["above200_ratio"] * 100)                      # 广度：越高越热
    fund = _pct(m["pe_median"])                                  # 估值：越贵越热
    flow_amt = _pct(m["amount"] / (m["total_mv"] * 1e4) * 100)   # 成交额/市值
    fp = os.path.join(CACHE_DIR, "margin_full.csv")
    if os.path.exists(fp):
        mg = pd.read_csv(fp, parse_dates=["trade_date"])
        rz = mg.groupby("trade_date")["rzye"].sum()
        flow_m = _pct((rz / (m["total_mv"] * 1e4) * 100).reindex(m.index))
        flow = pd.concat([flow_amt, flow_m], axis=1).mean(axis=1)
    else:
        flow = flow_amt

    # 情绪面：直接读已生成的 sentiment.js
    sent = None
    sp = os.path.join(ROOT, "web", "sentiment.js")
    if os.path.exists(sp):
        raw = open(sp, encoding="utf-8").read()
        k = raw.find("window.WAW.sentiment=")
        sd = json.loads(raw[k + len("window.WAW.sentiment="):].rstrip().rstrip(";"))
        sent = pd.Series(sd["score"], index=pd.to_datetime(sd["dates"]))
        sent = sent.reindex(m.index).ffill()

    parts = {"技术面": tech, "基本面": fund, "资金面": flow}
    if sent is not None:
        parts["情绪面"] = sent
    df = pd.DataFrame(parts)
    score = df.mean(axis=1, skipna=True)
    score = score.dropna()

    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")["沪深300"].dropna()
    px = px[px > 0]
    fwd = (px.shift(-244) / px - 1).reindex(score.index)

    def stat(mask):
        v = fwd[mask].dropna()
        if not len(v):
            return None
        return dict(n=int(len(v)), mean=round(float(v.mean()) * 100, 1),
                    med=round(float(v.median()) * 100, 1),
                    win=round(float((v > 0).mean()) * 100, 1))

    last = score.index[-1]
    start = max(score.index[0], last - pd.Timedelta(days=365 * 10))
    s = score[score.index >= start]
    out = dict(
        dates=[d.strftime("%Y-%m-%d") for d in s.index],
        score=[round(float(x), 1) for x in s.values],
        comps={k: [None if pd.isna(x) else round(float(x), 1) for x in v.reindex(s.index).values]
               for k, v in df.items()},
        current=dict(score=round(float(score.iloc[-1]), 1),
                     pct=round(float((score < score.iloc[-1]).mean() * 100), 0)),
        stats=dict(hi=stat(score >= 90), lo=stat(score <= 10)),
        hi_frac=round(float((score >= 90).mean() * 100), 1),
        lo_frac=round(float((score <= 10).mean() * 100), 1),
    )
    return out


def build_bear_overlay():
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")["沪深300"].dropna()
    px = px[px > 0]
    v = px.values
    segs, trend = [], None
    ext_px, ext_i, last_i = v[0], 0, 0
    for i in range(1, len(v)):
        p = v[i]
        if trend is None:
            if p > ext_px * 1.2:
                trend = "bull"; segs.append(("bull", last_i, ext_i)); last_i, ext_px, ext_i = ext_i, p, i
            elif p < ext_px * 0.8:
                trend = "bear"; segs.append(("bear", last_i, ext_i)); last_i, ext_px, ext_i = ext_i, p, i
            elif p > ext_px:
                ext_px, ext_i = p, i
            continue
        if trend == "bull":
            if p > ext_px:
                ext_px, ext_i = p, i
            elif p <= ext_px * 0.8:
                segs.append(("bull", last_i, ext_i)); last_i, ext_px, ext_i = ext_i, p, i; trend = "bear"
        else:
            if p < ext_px:
                ext_px, ext_i = p, i
            elif p >= ext_px * 1.2:
                segs.append(("bear", last_i, ext_i)); last_i, ext_px, ext_i = ext_i, p, i; trend = "bull"
    segs.append((trend or "bull", last_i, len(v) - 1))

    out = []
    for k, i0, i1 in segs:
        if k != "bear":
            continue
        seg = v[i0:i1 + 1]
        if len(seg) < 20:
            continue
        out.append(dict(
            label="%s–%s" % (px.index[i0].strftime("%y"), px.index[i1].strftime("%y")),
            start=px.index[i0].strftime("%Y-%m-%d"), end=px.index[i1].strftime("%Y-%m-%d"),
            days=int(len(seg)),
            vals=[round(float(x / seg[0] - 1) * 100, 2) for x in seg],
            current=bool(i1 >= len(v) - 5),
        ))
    return out


def bump_version(asset):
    """把 index.html 里 asset?v=... 刷新成当前时间，避免浏览器缓存旧数据。"""
    idx = os.path.join(ROOT, "web", "index.html")
    if not os.path.exists(idx):
        return
    with open(idx, encoding="utf-8") as f:
        s = f.read()
    ver = datetime.datetime.now().strftime("%Y%m%d%H%M")
    new = re.sub(r"(%s)\?v=[0-9A-Za-z]+" % re.escape(asset), r"\g<1>?v=" + ver, s)
    if new != s:
        with open(idx, "w", encoding="utf-8") as f:
            f.write(new)


def main():
    payload = dict(asof=pd.read_csv(INDEX_CSV, usecols=["date"])["date"].max()[:10],
                   world=build_world(), commodities=build_commodities(),
                   thermo=build_thermo(), bear_overlay=build_bear_overlay())
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("/* generated by src/build_home.py — do not edit */\n")
        f.write("window.WAW=window.WAW||{};window.WAW.home=")
        f.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
        f.write(";\n")
    bump_version("home.js")
    print("→ %s" % OUT)
    print("地图：%s" % "、".join("%s %+.1f%%" % (w["name"], w["ytd"]) for w in payload["world"]))
    t = payload["thermo"]
    print("温度计：当前 %.0f（历史 %.0f%% 分位）" % (t["current"]["score"], t["current"]["pct"]))
    for k, v in t["stats"].items():
        if v:
            print("  %s：未来 1 年 均值 %+.1f%% 中位 %+.1f%% 胜率 %.0f%% n=%d" %
                  ("≥90" if k == "hi" else "≤10", v["mean"], v["med"], v["win"], v["n"]))
    print("熊市段：%d 段，最后一段 %s（%d 日）" %
          (len(payload["bear_overlay"]), payload["bear_overlay"][-1]["label"],
           payload["bear_overlay"][-1]["days"]))


if __name__ == "__main__":
    main()
