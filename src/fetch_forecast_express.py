# -*- coding: utf-8 -*-
"""用 Tushare 的 forecast_vip / express_vip 按报告期拉取业绩预告 / 业绩快报（2017 ~ 今）。"""
import os
import time
import requests
import pandas as pd
from concurrent.futures import ThreadPoolExecutor, as_completed

NF = "/Users/kunrongcai/Desktop/资产数据/A股数据/应用数据/cache/new_factors"


def _env():
    for line in open(os.path.expanduser("~/.ashare_env"), encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ[k.strip()] = v.strip().strip('"').strip("'")
    return os.environ["TUSHARE_TOKEN"], os.environ["TUSHARE_API_URL"]


def main():
    TOK, URL = _env()
    periods = []
    for y in range(2017, 2027):
        for md in ("0331", "0630", "0930", "1231"):
            p = "%d%s" % (y, md)
            if pd.Timestamp(p) <= pd.Timestamp.today():
                periods.append(p)

    def one(api, period):
        for att in range(4):
            try:
                r = requests.post(URL, json={"api_name": api, "token": TOK, "params": {"period": period}, "fields": ""}, timeout=60)
                d = r.json()
                if d.get("code") == 0:
                    data = d.get("data") or {}
                    df = pd.DataFrame(data.get("items") or [], columns=data.get("fields") or [])
                    df["period"] = period
                    return api, period, df
            except Exception:
                pass
            time.sleep(1.2)
        return api, period, None

    jobs = [(api, p) for api in ("forecast_vip", "express_vip") for p in periods]
    res = {"forecast_vip": [], "express_vip": []}
    fails = 0
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(one, a, p) for a, p in jobs]
        for i, f in enumerate(as_completed(futs)):
            api, p, df = f.result()
            if df is None:
                fails += 1
            elif len(df):
                res[api].append(df)
            if (i + 1) % 20 == 0:
                print("%d/%d" % (i + 1, len(jobs)), flush=True)
    for api, dfs in res.items():
        if dfs:
            allx = pd.concat(dfs, ignore_index=True).drop_duplicates()
            allx.to_parquet(os.path.join(NF, api + ".parquet"), index=False)
            print(api, allx.shape, "period", allx["period"].min(), allx["period"].max(), "失败段", fails)
    print("done, fails:", fails)


if __name__ == "__main__":
    main()
