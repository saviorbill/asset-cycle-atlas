# -*- coding: utf-8 -*-
"""增量抓取候选新因子数据（限速 0.65s/次，支持断点续传）→ 应用数据/cache/new_factors/"""
import os
import sys
import time

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import CACHE_DIR  # noqa: E402
import update_tushare as ut  # noqa: E402

OUT_DIR = os.path.join(CACHE_DIR, "new_factors")
os.makedirs(OUT_DIR, exist_ok=True)


def load_env():
    fp = os.path.expanduser("~/.ashare_env")
    for line in open(fp, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ[k.strip()] = v.strip().strip('"').strip("'")


def get_pro():
    load_env()
    pro = ut.get_pro()
    pro._DataApi__http_url = os.environ["TUSHARE_API_URL"]
    return pro


def fetch_monthly(api_name, date_col, start_ym="202401"):
    pro = get_pro()
    fp = os.path.join(OUT_DIR, api_name + ".parquet")
    if os.path.exists(fp):
        os.remove(fp)  # 旧文件存在月度5000行截断，重建为10天分段
    chunks = pd.date_range(start_ym + "01", pd.Timestamp.today(), freq="10D")
    for i, c0 in enumerate(chunks):
        b = c0.strftime("%Y%m%d")
        e = min(c0 + pd.Timedelta(days=9), pd.Timestamp.today()).strftime("%Y%m%d")
        df = ut.call(pro, api_name, start_date=b, end_date=e)
        if df is not None and len(df):
            df.to_parquet(os.path.join(OUT_DIR, "%s_%s.parquet" % (api_name, b)), index=False)
        if (i + 1) % 10 == 0:
            print("%s %s (%d/%d)" % (api_name, b, i + 1, len(chunks)), flush=True)
        time.sleep(0.65)
    parts = [pd.read_parquet(p) for p in sorted(__import__("glob").glob(os.path.join(OUT_DIR, api_name + "_*.parquet")))]
    if parts:
        pd.concat(parts, ignore_index=True).drop_duplicates().to_parquet(fp, index=False)
        print("%s 合并完成：%d 行" % (api_name, sum(len(x) for x in parts)), flush=True)


def fetch_daily_by_date(api_name, start_ymd="20240101", extra=None):
    pro = get_pro()
    fp = os.path.join(OUT_DIR, api_name + ".parquet")
    old = pd.read_parquet(fp) if os.path.exists(fp) else pd.DataFrame()
    cal = pd.read_csv(os.path.join(os.path.dirname(CACHE_DIR), "index_daily.csv"), usecols=["date"])["date"].str.replace("-", "")
    days = [d for d in sorted(cal.unique()) if start_ymd <= d <= pd.Timestamp.today().strftime("%Y%m%d")]
    done = set(old["trade_date"].astype(str).unique()) if len(old) else set()
    for i, d in enumerate(days):
        if d in done:
            continue
        kw = {"trade_date": d}
        if extra:
            kw.update(extra)
        df = ut.call(pro, api_name, **kw)
        if df is not None and len(df):
            old = pd.concat([old, df], ignore_index=True).drop_duplicates().reset_index(drop=True)
            old.to_parquet(fp, index=False)
        if (i + 1) % 25 == 0:
            print("%s %s (%d/%d)，累计 %d 行" % (api_name, d, i + 1, len(days), len(old)), flush=True)
        time.sleep(0.65)


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "report_rc"
    if which == "report_rc":
        fetch_monthly("report_rc", "report_date", "202401")
    elif which == "stk_surv":
        fetch_monthly("stk_surv", "surv_date", "202301")
    elif which == "limit_list_d":
        fetch_daily_by_date("limit_list_d", "20240101", {"limit_type": "U"})
    elif which == "top_inst":
        fetch_daily_by_date("top_inst", "20240101")
