# -*- coding: utf-8 -*-
"""用 Tushare 网关补 report_rc（券商研报盈利预测）历史：2017-01 ~ 今。

- 9 天一段（单次返回上限内），断点续传，已覆盖的月份跳过
- 落到 应用数据/cache/new_factors/report_rc_backfill/
- 最后合并进 应用数据/cache/new_factors/report_rc_all.parquet
"""
import os
import time
import glob
import requests
import pandas as pd

ENV = os.path.expanduser("~/.ashare_env")
CACHE = "/Users/kunrongcai/Desktop/资产数据/A股数据/应用数据/cache/new_factors"
BK = os.path.join(CACHE, "report_rc_backfill")
os.makedirs(BK, exist_ok=True)
BASE = os.path.join(CACHE, "report_rc.parquet")
OUT = os.path.join(CACHE, "report_rc_all.parquet")


def _env():
    for line in open(ENV, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ[k.strip()] = v.strip().strip('"').strip("'")
    return os.environ["TUSHARE_TOKEN"], os.environ["TUSHARE_API_URL"]


from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

_lock = threading.Lock()
_done = 0


def main():
    TOK, URL = _env()
    old = pd.read_parquet(BASE) if os.path.exists(BASE) else pd.DataFrame()
    months_done = set(old["report_date"].astype(str).str[:6]) if len(old) else set()
    end = pd.Timestamp.today().normalize()
    chunks = []
    d = pd.Timestamp("2017-01-01")
    while d <= end:
        e = min(d + pd.Timedelta(days=8), end)
        if d.strftime("%Y%m") not in months_done:
            chunks.append((d.strftime("%Y%m%d"), e.strftime("%Y%m%d")))
        d = e + pd.Timedelta(days=1)
    todo = [(b, e) for b, e in chunks if not os.path.exists(os.path.join(BK, "report_rc_%s.parquet" % b))]
    print("需补 %d 段（跳过已覆盖 %d 个月 / %d 段已下载）" % (len(todo), len(months_done), len(chunks) - len(todo)), flush=True)

    def one(be):
        global _done
        b, e = be
        fp = os.path.join(BK, "report_rc_%s.parquet" % b)
        for att in range(5):
            try:
                r = requests.post(URL, json={"api_name": "report_rc", "token": TOK,
                                             "params": {"start_date": b, "end_date": e}, "fields": ""}, timeout=40)
                d0 = r.json()
                if d0.get("code") == 0:
                    data = d0.get("data") or {}
                    items = data.get("items") or []
                    df = pd.DataFrame(items, columns=data.get("fields") or [])
                    tmp = fp + ".tmp"
                    df.to_parquet(tmp, index=False)
                    os.replace(tmp, fp)
                    with _lock:
                        _done += 1
                        if _done % 10 == 0:
                            print("%3d/%d 完成  %s" % (_done, len(todo), b), flush=True)
                    return len(df)
            except Exception:
                pass
            time.sleep(1.0)
        with _lock:
            print("失败: %s ~ %s" % (b, e), flush=True)
        return 0

    got = 0
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(one, be) for be in todo]
        for f in as_completed(futs):
            got += f.result()
    parts = [old] + [pd.read_parquet(p) for p in sorted(glob.glob(os.path.join(BK, "report_rc_*.parquet")))]
    allx = pd.concat([p for p in parts if len(p)], ignore_index=True).drop_duplicates()
    allx.to_parquet(OUT, index=False)
    print("合并完成：%d 行，%s ~ %s" % (len(allx), allx["report_date"].min(), allx["report_date"].max()), flush=True)


if __name__ == "__main__":
    main()
