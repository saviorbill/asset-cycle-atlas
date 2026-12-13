# -*- coding: utf-8 -*-
"""伦敦金 + 布伦特日线 → 应用数据/gold_brent.csv（黄金六维定价序列、金银比、全球验证共用）

- 黄金：新浪财经公开接口（伦敦金 XAU，日线全量，与 build_silver.py 同模式）
- 布伦特：2016-12-13 起用新浪国际期货布伦特主力连续（OIL，用户确认盘面口径）；
  更早期保留 FRED DCOILBRENTEU 现货（FRED 发布滞后且近期与期货背离大，不再用于近期定价）。
失败时保留旧文件，不阻断 run.py。须在 build_gold.py / build_silver_six.py 之前运行。
"""
import json
import os
import sys
import time
import urllib.request

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import APP_DATA  # noqa: E402
import fred  # noqa: E402

OUT = os.path.join(APP_DATA, "gold_brent.csv")
API_XAU = ("https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%20_XAU=/"
           "GlobalFuturesService.getGlobalFuturesDailyKLine?symbol=XAU")
API_OIL = ("https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%20_OIL=/"
           "GlobalFuturesService.getGlobalFuturesDailyKLine?symbol=OIL")
OIL_START = pd.Timestamp("2016-12-13")


def fetch_sina(url, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={
                "Referer": "https://finance.sina.com.cn", "User-Agent": "ashare-fupan/1.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                raw = r.read().decode("utf-8", "ignore")
            a, b = raw.find("["), raw.rfind("]")
            if a < 0 or b <= a:
                raise ValueError("返回内容不含数据数组")
            rows = json.loads(raw[a:b + 1])
            if not rows:
                raise ValueError("数据为空")
            return rows
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.2 * (i + 1))
    raise last


def main():
    gold = None
    try:
        rows = fetch_sina(API_XAU)
        g = pd.DataFrame([(k["date"], float(k["close"])) for k in rows
                          if k.get("date") and k.get("close")], columns=["date", "gold"])
        g["date"] = pd.to_datetime(g["date"])
        gold = g.drop_duplicates("date").set_index("date")["gold"].sort_index()
    except Exception as e:  # noqa: BLE001
        print("[warn] 伦敦金拉取失败：%s" % str(e)[:80])
    brent = None
    try:
        d = fred.series("DCOILBRENTEU")
        hist_b = pd.Series(dtype=float)
        if d:
            hist_b = pd.Series({pd.Timestamp(k): float(v) for k, v in d.items() if v not in (".", "")})
            hist_b = hist_b[hist_b.index < OIL_START].sort_index()
        oil = pd.Series(dtype=float)
        try:
            rows = fetch_sina(API_OIL)
            oil = pd.Series({pd.Timestamp(k["date"]): float(k["close"]) for k in rows
                             if k.get("date") and k.get("close")}).sort_index()
        except Exception as e:  # noqa: BLE001
            print("[warn] 新浪布油期货拉取失败：%s" % str(e)[:80])
        parts = [s for s in (hist_b, oil) if s is not None and len(s)]
        if parts:
            brent = pd.concat(parts)
            brent = brent[~brent.index.duplicated(keep="last")].sort_index()
    except Exception as e:  # noqa: BLE001
        print("[warn] 布伦特拼接失败：%s" % str(e)[:80])

    if gold is None and brent is None:
        print("[warn] 两路均失败，保留旧文件")
        return
    old = None
    if os.path.exists(OUT):
        old = pd.read_csv(OUT, parse_dates=["date"]).set_index("date").sort_index()
    # 索引取并集：旧文件含 1975-2006 历史（新浪只回 2006 起），绝不能截断
    idx = gold.index if gold is not None else brent.index
    if brent is not None:
        idx = idx.union(brent.index)
    if old is not None:
        idx = idx.union(old.index)
    df = pd.DataFrame(index=idx.sort_values())
    if gold is not None:
        df["gold"] = gold.reindex(df.index)
    if brent is not None:
        df["brent"] = brent.reindex(df.index)
    if old is not None:   # 历史段与失败路用旧文件补
        for c in ("gold", "brent"):
            if c in old.columns:
                df[c] = df[c].combine_first(old[c].reindex(df.index)) if c in df.columns \
                    else old[c].reindex(df.index)
    df["brent"] = df["brent"].ffill()
    df = df.dropna(how="all").reset_index().rename(columns={"index": "date"})
    df["date"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")
    df.to_csv(OUT, index=False)
    print("gold_brent → %s（%d 行，%s → %s；gold 最新 %s，brent 最新 %s）" % (
        OUT, len(df), df["date"].iloc[0], df["date"].iloc[-1],
        df.dropna(subset=["gold"])["date"].iloc[-1] if "gold" in df and df["gold"].notna().any() else "-",
        df.dropna(subset=["brent"])["date"].iloc[-1] if "brent" in df and df["brent"].notna().any() else "-"))


if __name__ == "__main__":
    main()
