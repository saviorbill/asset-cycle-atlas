# -*- coding: utf-8 -*-
"""抓取商品期权日线（DCE/CZCE/SHFE）→ ml_data/opt_cmdty/opt_YYYYMMDD.parquet"""
import os
import sys
import time

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR, CMDTY_DIR  # noqa: E402

OUT = os.path.join(CMDTY_DIR, "opt_cmdty")
os.makedirs(OUT, exist_ok=True)


def main():
    for line in open(os.path.expanduser("~/.ashare_env")):
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.strip().split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("\"'"))
    import update_tushare as ut
    pro = ut.get_pro()

    # 用期货交易日历确定日期
    cal = pd.read_parquet(os.path.join(CMDTY_DIR, "fut_cmdty", "map_RB.SHF.parquet"))
    dates = sorted(cal.trade_date.astype(str).unique())
    dates = [d for d in dates if "20230101" <= d <= "20261210"]
    print("待抓取交易日 %d 天" % len(dates), flush=True)

    for i, d in enumerate(dates):
        fp = os.path.join(OUT, "opt_%s.parquet" % d)
        if os.path.exists(fp):
            continue
        frames = []
        for ex in ["DCE", "CZCE", "SHFE"]:
            df = ut.call(pro, "opt_daily", trade_date=d, exchange=ex)
            if df is not None and len(df):
                frames.append(df)
        if frames:
            pd.concat(frames, ignore_index=True).to_parquet(fp, index=False)
        if (i + 1) % 30 == 0:
            print("进度 %d/%d（%s）" % (i + 1, len(dates), d), flush=True)
    print("商品期权日线抓取完成", flush=True)


if __name__ == "__main__":
    main()
