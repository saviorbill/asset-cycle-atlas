# -*- coding: utf-8 -*-
"""比特币日线 → 应用数据/btc_daily.csv + web/btc.js

数据源：币安公共行情镜像 data-api.binance.vision（免注册、免 key）。
国内网络实测可直连；币安主站 api.binance.com 与 CoinGecko/Coinbase/Kraken 均超时。

增量更新：只补缺失日期（每次会重取最后一天，覆盖当日未收盘的 K 线）。
网络失败时保留旧数据并正常退出，不阻断 run.py 的整条管线。
"""
import csv
import datetime as _dt
import json
import os
import re
import sys
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import BTC_CSV  # noqa: E402

API = "https://data-api.binance.vision/api/v3/klines"
SYMBOL = "BTCUSDT"
FIRST_DAY = date(2017, 8, 17)          # BTCUSDT 日线最早一天
FIELDS = ["date", "open", "high", "low", "close", "volume"]
OUT_JS = os.path.join(ROOT, "web", "btc.js")


def _ms(d):
    return int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp() * 1000)


def _get(url, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "ashare-fupan/1.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:                     # noqa: BLE001
            last = e
            time.sleep(1.2 * (i + 1))
    raise last


def load_rows():
    """返回 {date_str: [open, high, low, close, volume]}"""
    rows = {}
    if not os.path.exists(BTC_CSV):
        return rows
    with open(BTC_CSV, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("date"):
                rows[r["date"]] = [r["open"], r["high"], r["low"], r["close"], r["volume"]]
    return rows


def fetch(start):
    """从 start 起按 1000 根/次翻页，返回 {date_str: [kline...]}"""
    out = {}
    cur = start
    today = date.today()
    while cur <= today:
        url = "%s?symbol=%s&interval=1d&startTime=%d&limit=1000" % (API, SYMBOL, _ms(cur))
        data = _get(url)
        if not isinstance(data, list) or not data:
            break
        for k in data:
            d = datetime.fromtimestamp(k[0] / 1000, tz=timezone.utc).date()
            if d >= start:
                out[d.isoformat()] = k[1:6]          # open, high, low, close, volume
        last_d = datetime.fromtimestamp(data[-1][0] / 1000, tz=timezone.utc).date()
        if len(data) < 1000 or last_d >= today:
            break
        cur = last_d + timedelta(days=1)
        time.sleep(0.2)
    return out


def save(rows):
    tmp = BTC_CSV + ".tmp"
    os.makedirs(os.path.dirname(BTC_CSV), exist_ok=True)
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        for d in sorted(rows):
            o, h, l, c, v = rows[d]
            w.writerow([d, "%.2f" % float(o), "%.2f" % float(h), "%.2f" % float(l),
                        "%.2f" % float(c), "%.4f" % float(v)])
    os.replace(tmp, BTC_CSV)


def write_js(rows):
    ds = sorted(rows)
    if not ds:
        return None
    payload = {
        "symbol": SYMBOL,
        "asof": ds[-1],
        "dates": ds,
        "close": [round(float(rows[d][3]), 2) for d in ds],
    }
    with open(OUT_JS, "w", encoding="utf-8") as f:
        f.write("window.WAW=window.WAW||{};\nwindow.WAW.btc=")
        json.dump(payload, f, separators=(",", ":"))
        f.write(";\n")
    return payload


def bump_version(asset):
    """把 index.html 里 asset?v=... 刷新成当前时间，避免浏览器缓存旧数据。"""
    idx = os.path.join(ROOT, "web", "index.html")
    if not os.path.exists(idx):
        return
    with open(idx, encoding="utf-8") as f:
        s = f.read()
    ver = _dt.datetime.now().strftime("%Y%m%d%H%M")
    new = re.sub(r"(%s)\?v=[0-9A-Za-z]+" % re.escape(asset), r"\g<1>?v=" + ver, s)
    if new != s:
        with open(idx, "w", encoding="utf-8") as f:
            f.write(new)


def main():
    rows = load_rows()
    old_n = len(rows)
    if rows:
        start = datetime.strptime(max(rows), "%Y-%m-%d").date()
    else:
        start = FIRST_DAY
    try:
        fresh = fetch(start)
        rows.update(fresh)
        print("币安镜像：新增/更新 %d 根日线（本地原有 %d 根）" % (len(fresh), old_n))
    except Exception as e:                         # noqa: BLE001
        print("[警告] 比特币行情拉取失败，保留旧数据：%s" % e)
    if not rows:
        print("[警告] 本地没有比特币数据，跳过 btc.js")
        return
    save(rows)
    payload = write_js(rows)
    bump_version("btc.js")
    ds = payload["dates"]
    print("比特币 %d 根日线，%s ~ %s，最新收盘 %.2f → %s（%.0f KB）" %
          (len(ds), ds[0], ds[-1], payload["close"][-1], OUT_JS,
           os.path.getsize(OUT_JS) / 1024))


if __name__ == "__main__":
    main()
