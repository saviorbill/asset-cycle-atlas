# -*- coding: utf-8 -*-
"""伦敦银现货日线（新浪财经公开接口）→ 应用数据/silver_daily.csv

免 key、国内可直连；一次返回 2006 年以来的全部日线。
网络失败时保留旧数据，不阻断 run.py。
"""
import csv
import json
import os
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import SILVER_CSV  # noqa: E402

API = ("https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%20_XAG=/"
       "GlobalFuturesService.getGlobalFuturesDailyKLine?symbol=XAG")


def fetch(tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(API, headers={
                "Referer": "https://finance.sina.com.cn",
                "User-Agent": "ashare-fupan/1.0",
            })
            with urllib.request.urlopen(req, timeout=20) as r:
                raw = r.read().decode("utf-8", "ignore")
            a, b = raw.find("["), raw.rfind("]")
            if a < 0 or b <= a:
                raise ValueError("返回内容不含数据数组")
            rows = json.loads(raw[a:b + 1])
            if not isinstance(rows, list) or not rows:
                raise ValueError("数据为空")
            return rows
        except Exception as e:                      # noqa: BLE001
            last = e
            time.sleep(1.2 * (i + 1))
    raise last


def main():
    try:
        rows = fetch()
        out = []
        for k in rows:
            try:
                out.append([k["date"], "%.3f" % float(k["close"])])
            except Exception:                       # noqa: BLE001
                continue
        out.sort(key=lambda x: x[0])
        tmp = SILVER_CSV + ".tmp"
        os.makedirs(os.path.dirname(SILVER_CSV), exist_ok=True)
        with open(tmp, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["date", "close"])
            w.writerows(out)
        os.replace(tmp, SILVER_CSV)
        print("白银 %d 根日线，%s ~ %s，最新 %.2f → %s" %
              (len(out), out[0][0], out[-1][0], float(out[-1][1]), SILVER_CSV))
    except Exception as e:                          # noqa: BLE001
        if os.path.exists(SILVER_CSV):
            print("[警告] 白银行情拉取失败，保留旧数据：%s" % e)
        else:
            print("[警告] 白银行情拉取失败且无本地数据：%s" % e)


if __name__ == "__main__":
    main()
