# -*- coding: utf-8 -*-
"""QDII 场内日线与净值增量更新（写入 A股数据/qdii/，行级去重，失败保留旧文件）。

token 与 URL 仅从环境变量或 ~/.ashare_env 读取，绝不硬编码。
"""
import os
from concurrent.futures import ThreadPoolExecutor
import time
import warnings

import pandas as pd
import requests

from config import DATA_DIR

QDII_DIR = os.path.join(DATA_DIR, "qdii")
DAILY_PQ = os.path.join(QDII_DIR, "qdii_fund_daily.parquet")
NAV_PQ = os.path.join(QDII_DIR, "qdii_fund_nav.parquet")
SHARE_PQ = os.path.join(QDII_DIR, "qdii_fund_share.parquet")


def _env():
    env = dict(os.environ)
    fp = os.path.expanduser("~/.ashare_env")
    if os.path.exists(fp):
        for line in open(fp, encoding="utf-8"):
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.replace("export ", "", 1).split("=", 1)
            env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    return env.get("TUSHARE_TOKEN", "").strip(), env.get("TUSHARE_API_URL", "https://tus.sxdata.top/tu_share/")


def _post(url, tok, api_name, params, fields, tries=3):
    for k in range(tries):
        try:
            r = requests.post(url, json={"api_name": api_name, "token": tok, "params": params, "fields": fields}, timeout=(8, 25))
            j = r.json()
            if j.get("code") == 0 and j.get("data"):
                return pd.DataFrame(j["data"].get("items") or [], columns=j["data"]["fields"])
        except Exception:
            pass
        time.sleep(1.5 * (k + 1))
    return None


def update_qdii_all():
    tok, url = _env()
    if not tok or not os.path.exists(DAILY_PQ):
        print("[QDII] 缺少 token 或本地底表，跳过增量更新")
        return False
    old_d = pd.read_parquet(DAILY_PQ)
    old_n = pd.read_parquet(NAV_PQ)
    codes = sorted(old_d["ts_code"].unique())
    today = pd.Timestamp.today().strftime("%Y%m%d")
    d_last = str(old_d["trade_date"].max())
    n_last = str(old_n["nav_date"].astype(str).max())
    d_start = (pd.Timestamp(d_last) - pd.Timedelta(days=20)).strftime("%Y%m%d")
    n_start = (pd.Timestamp(n_last) - pd.Timedelta(days=20)).strftime("%Y%m%d")
    if d_last >= today and n_last >= today:
        print("[QDII] 已是最新 (%s)" % d_last)
        return True

    new_ds, new_ns = [], []

    def work(c):
        out_d = _post(url, tok, "fund_daily", {"ts_code": c, "start_date": d_start, "end_date": today},
                      "ts_code,trade_date,open,high,low,close,pre_close,vol,amount")
        out_n = _post(url, tok, "fund_nav", {"ts_code": c, "start_date": n_start, "end_date": today},
                      "ts_code,nav_date,unit_nav,accum_nav,adj_nav,net_asset")
        return c, out_d, out_n

    with ThreadPoolExecutor(max_workers=5) as ex:
        for c, od, on in ex.map(work, codes):
            if od is not None and len(od):
                new_ds.append(od)
            if on is not None and len(on):
                new_ns.append(on)

    if new_ds:
        nd = pd.concat([old_d] + new_ds, ignore_index=True)
        nd["trade_date"] = nd["trade_date"].astype(str).str.replace(r"\.0$", "", regex=True)
        nd = nd.drop_duplicates(["ts_code", "trade_date"], keep="last").sort_values(["ts_code", "trade_date"]).reset_index(drop=True)
        nd.to_parquet(DAILY_PQ + ".tmp", index=False)
        os.replace(DAILY_PQ + ".tmp", DAILY_PQ)
    if new_ns:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", FutureWarning)
            nn = pd.concat([old_n] + new_ns, ignore_index=True)
        nn["nav_date"] = nn["nav_date"].astype(str).str.replace(r"\.0$", "", regex=True)
        nn = nn.drop_duplicates(["ts_code", "nav_date"], keep="last").sort_values(["ts_code", "nav_date"]).reset_index(drop=True)
        nn.to_parquet(NAV_PQ + ".tmp", index=False)
        os.replace(NAV_PQ + ".tmp", NAV_PQ)

    if os.path.exists(SHARE_PQ):
        old_s = pd.read_parquet(SHARE_PQ)
        qset = set(pd.read_csv(os.path.join(QDII_DIR, "fund_basic.csv"), usecols=["ts_code", "is_qdii"]).query("is_qdii == True")["ts_code"])
        sh_new = _post(url, tok, "fund_share", {"trade_date": today}, "ts_code,trade_date,fd_share")
        if sh_new is None or not len(sh_new):
            for back in (1, 2, 3, 4, 5):
                dt_s = (pd.Timestamp.today() - pd.Timedelta(days=back)).strftime("%Y%m%d")
                sh_new = _post(url, tok, "fund_share", {"trade_date": dt_s}, "ts_code,trade_date,fd_share")
                if sh_new is not None and len(sh_new):
                    break
        if sh_new is not None and len(sh_new):
            sh_new = sh_new[sh_new.ts_code.isin(qset)]
            s_all = pd.concat([old_s, sh_new], ignore_index=True)
            s_all["trade_date"] = s_all["trade_date"].astype(str).str.replace(r"\.0$", "", regex=True)
            s_all = s_all.drop_duplicates(["ts_code", "trade_date"], keep="last").sort_values(["ts_code", "trade_date"]).reset_index(drop=True)
            s_all.to_parquet(SHARE_PQ + ".tmp", index=False)
            os.replace(SHARE_PQ + ".tmp", SHARE_PQ)

    nd2 = pd.read_parquet(DAILY_PQ)
    print("[QDII] 增量更新完成：daily max=%s rows=%d（新增批次 %d）" % (nd2.trade_date.max(), len(nd2), len(new_ds)))
    return True


if __name__ == "__main__":
    update_qdii_all()
