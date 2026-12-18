# -*- coding: utf-8 -*-
"""首页「收益与风险」统计表 → web/riskret.js

替代原 build_ret.py 双热力图：YTD / 1Y / 3Y / 5Y / 10Y 五档统一口径统计
区间收益率、年化回报、年化波动、最大回撤、夏普比率、索提诺比率。
- 统一截止日 end = 16 个资产各自最新交易日的最小值（跨市场休市按 ≤end 最近收盘对齐）；
- 无风险利率 rf = 窗口起始日的 1 年期中债国债收益率（应用数据/cgb_1y_daily.csv，
  由 src/fetch_cgb_rf.py 或手动 akshare bond_china_yield 更新）；人民币统一口径、避免久期错配；
- 年化回报 = (期末/期初)^(365.25/自然天数) − 1（YTD 不足一年亦折算，页面同时展示区间收益）；
- 年化波动 = 日收益标准差 × √252；下行波动 = √(mean(min(r,0)²)) × √252；
- 夏普 = (年化回报 − rf) / 年化波动；索提诺 = (年化回报 − rf) / 下行波动；
- 历史不足窗口 90% 的资产显示 None；
- 比特币 2017-08-17 前无币安行情，用 Blockchain.com 跨交易所美元均价日线补齐（缓存 btc_long_daily.csv），
  并按 7×24 交易以 365 日年化波动，其余资产按 252 日年化。
"""
import glob
import json
import os
import sys
import urllib.request

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, DATA_DIR, APP_DATA  # noqa: E402

OUT = os.path.join(ROOT, "web", "riskret.js")

IDX = {
    "沪深300": ("cn", "沪深300"),
    "恒生指数": ("gl", "HSI"), "日经225": ("gl", "N225"), "韩国综合": ("gl", "KS11"),
    "印度SENSEX": ("gl", "SENSEX"), "德国DAX": ("gl", "GDAXI"), "法国CAC40": ("gl", "FCHI"),
    "英国富时100": ("gl", "FTSE"), "加拿大TSX": ("gl", "SPTSX"),
    "巴西IBOV": ("gl", "IBOVESPA"), "澳洲ASX200": ("gl", "AS51"), "标普500": ("gl", "SPX"),
    "黄金": ("gold", None), "白银": ("silver", None), "布伦特原油": ("brent", None), "比特币": ("btc", None),
}
ORDER = ["标普500", "德国DAX", "法国CAC40", "英国富时100", "加拿大TSX",
         "日经225", "澳洲ASX200", "韩国综合", "印度SENSEX", "恒生指数", "沪深300",
         "巴西IBOV", "黄金", "白银", "布伦特原油", "比特币"]
PERIODS = [("ytd", "YTD", None), ("y1", "1Y", 1), ("y3", "3Y", 3),
           ("y5", "5Y", 5), ("y10", "10Y", 10)]


def load_series():
    px_cn = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    out = {}
    for name, (src, code) in IDX.items():
        try:
            if src == "cn":
                s = px_cn[code].replace(0, np.nan)
            elif src == "gl":
                fs = sorted(glob.glob(os.path.join(DATA_DIR, "ml_data", "index_global", "*.parquet")))
                d = pd.concat([pd.read_parquet(f, columns=["ts_code", "trade_date", "close"]) for f in fs],
                              ignore_index=True)
                d = d[d.ts_code == code]
                d["trade_date"] = pd.to_datetime(d["trade_date"].astype(str))
                s = d.drop_duplicates("trade_date").set_index("trade_date")["close"]
            elif src in ("gold", "brent"):
                s = pd.read_csv(os.path.join(APP_DATA, "gold_brent.csv"),
                                parse_dates=["date"]).set_index("date")[src]
            elif src == "silver":
                s = pd.read_csv(os.path.join(APP_DATA, "silver_daily.csv"),
                                parse_dates=["date"]).set_index("date")["close"]
            elif src == "btc":
                s = load_btc_long()
            else:
                continue
            s = pd.to_numeric(s, errors="coerce").dropna().sort_index()
            if len(s) > 300:
                out[name] = s
        except Exception as e:  # noqa: BLE001
            print("[warn] %s 读取失败：%s" % (name, str(e)[:60]))
    return out


def load_btc_long():
    cache = os.path.join(APP_DATA, "btc_long_daily.csv")
    hist = None
    try:
        url = "https://api.blockchain.info/charts/market-price?timespan=12years&format=json&sampled=false"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            vals = json.loads(r.read().decode("utf-8"))["values"]
        hist = pd.DataFrame(vals)
        hist["date"] = pd.to_datetime(hist["x"], unit="s", utc=True).dt.tz_localize(None).dt.normalize()
        hist = hist[["date", "y"]].rename(columns={"y": "close"})
        hist.to_csv(cache, index=False)
    except Exception as e:  # noqa: BLE001
        print("[warn] Blockchain.com 比特币历史拉取失败，沿用缓存：%s" % str(e)[:60])
        if os.path.exists(cache):
            hist = pd.read_csv(cache, parse_dates=["date"])
    bn = pd.read_csv(os.path.join(APP_DATA, "btc_daily.csv"), parse_dates=["date"])[["date", "close"]]
    if hist is not None and len(hist):
        first_bn = bn["date"].min()
        hist = hist[(hist["date"] < first_bn) & (hist["close"] > 0)]
        out = pd.concat([hist, bn], ignore_index=True)
    else:
        out = bn
    return out.drop_duplicates("date").sort_values("date").set_index("date")["close"]


def calc_row(s, start, end, rf, ppy=252):
    p0 = s.asof(start)
    p1 = s.asof(end)
    if not np.isfinite(p0) or not np.isfinite(p1) or p0 <= 0:
        return None
    first = s.index[0]
    if first > start + pd.Timedelta(days=int((end - start).days * 0.10)):
        return None
    sub = s.loc[max(start, first - pd.Timedelta(days=10)):end].dropna()
    sub = sub[sub.index >= first]
    if len(sub) < 20:
        return None
    r_d = sub.pct_change(fill_method=None).dropna()
    yrs = (end - start).days / 365.25
    total = p1 / p0 - 1.0
    cagr = (p1 / p0) ** (1.0 / yrs) - 1.0
    vol = float(r_d.std() * np.sqrt(ppy))
    dvol = float(np.sqrt((r_d.clip(upper=0) ** 2).mean()) * np.sqrt(ppy))
    path = pd.concat([pd.Series([p0], index=[start]), sub])
    mdd = float((path / path.cummax() - 1).min())
    rf_d = float(rf) / 100.0
    return dict(total=round(total * 100, 1), cagr=round(cagr * 100, 1),
                vol=round(vol * 100, 1), mdd=round(mdd * 100, 1),
                sharpe=round((cagr - rf_d) / vol, 2) if vol > 1e-6 else None,
                sortino=round((cagr - rf_d) / dvol, 2) if dvol > 1e-6 else None)


def load_rf(end):
    fp = os.path.join(APP_DATA, "cgb_1y_daily.csv")
    df = pd.read_csv(fp, parse_dates=["date"]).set_index("date")["y1"] if os.path.exists(fp) else None
    if df is None or df.empty or pd.isna(df.index.max()) or df.index.max() < end - pd.Timedelta(days=5):
        try:
            import time
            import akshare as ak
            frames = [df.rename("y1")] if (df is not None and not df.empty) else []
            y0 = 2016 if (df is None or df.empty or pd.isna(df.index.max())) else df.index.max().year
            for y in range(y0, end.year + 1):
                d = ak.bond_china_yield(start_date="%d0101" % y, end_date="%d1231" % y)
                sub = d[d["曲线名称"].str.contains("国债")][["日期", "1年"]].copy()
                sub.columns = ["date", "y1"]
                frames.append(sub)
                time.sleep(0.5)
            all_df = pd.concat(frames, ignore_index=True)
            all_df["date"] = pd.to_datetime(all_df["date"])
            all_df["y1"] = pd.to_numeric(all_df["y1"], errors="coerce")
            df = all_df.dropna().drop_duplicates("date").sort_values("date").set_index("date")["y1"]
            df.to_csv(fp)
        except Exception as e:  # noqa: BLE001
            print("[warn] 国债收益率更新失败，沿用缓存：%s" % str(e)[:60])
    if df is None or df.empty:
        print("[warn] 无国债收益率缓存，无风险利率暂按 1.5%% 常数处理")
        df = pd.Series(1.5, index=pd.date_range("2005-01-01", end, freq="B"), name="y1")
    return df


def main():
    series = load_series()
    assets = [a for a in ORDER if a in series]
    end = min(s.index.max() for s in series.values())
    rf_df = load_rf(end)
    periods = {}
    for key, label, n in PERIODS:
        start = pd.Timestamp(end.year, 1, 1) if n is None else end - pd.DateOffset(years=n)
        rf = float(rf_df.asof(start))
        rows = []
        for a in assets:
            r = calc_row(series[a], start, end, rf, ppy=365 if a == "比特币" else 252)
            rows.append(dict(name=a, **(r or dict(total=None, cagr=None, vol=None, mdd=None, sharpe=None, sortino=None))))
        periods[key] = dict(label=label, start=start.strftime("%Y-%m-%d"), end=end.strftime("%Y-%m-%d"),
                            rf=round(rf, 2), rows=rows)
    out = dict(asof=end.strftime("%Y-%m-%d"), rf_latest=round(float(rf_df.iloc[-1]), 2),
               rf_date=rf_df.index[-1].strftime("%Y-%m-%d"), periods=periods,
               method="统一截止日 %s；无风险利率 = 窗口期初 1 年期中债国债收益率（当前 %.2f%%）；"
                      "年化回报按自然日复利折算；波动与回撤基于日收盘价（比特币 2017-08 前取 Blockchain.com 均价、按 365 日年化）；"
                      "收益为价格指数、未含股息。"
                      % (end.strftime("%Y-%m-%d"), float(rf_df.iloc[-1])))
    js = "window.WAW = window.WAW || {};\nwindow.WAW.riskret=%s;" % json.dumps(
        out, ensure_ascii=False, separators=(",", ":"))
    open(OUT, "w", encoding="utf-8").write(js)
    print("收益与风险表 → %s（截止 %s，%d 资产 × 5 期）" % (OUT, out["asof"], len(assets)))
    for k, p in periods.items():
        print("  %-4s %s ~ %s rf=%.2f%% | 标普500 总收益 %+.1f%% 夏普 %s 索提诺 %s"
              % (p["label"], p["start"], p["end"], p["rf"],
                 p["rows"][0]["total"], p["rows"][0]["sharpe"], p["rows"][0]["sortino"]))


if __name__ == "__main__":
    main()
