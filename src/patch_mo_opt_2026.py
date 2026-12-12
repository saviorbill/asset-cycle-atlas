# -*- coding: utf-8 -*-
"""补齐 2026 年金融期权日线中 MO 断更的交易日（update_opt 按全表最大日期判断会漏掉单品种断更）"""
import os
import shutil
import sys

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import update_tushare as ut  # noqa: E402


def main():
    fp = os.path.join(ut.OPT_DIR, "opt_daily_2026.parquet")
    old = pd.read_parquet(fp)
    old["trade_date"] = old["trade_date"].astype(str)
    pro = ut.get_pro()
    cal = ut.call(pro, "trade_cal", exchange="SSE", start_date="20261101", end_date=ut._end_date(), is_open="1")
    days = sorted(cal["cal_date"].astype(str).tolist())
    mo_days = set(old[old.ts_code.str.startswith("MO")]["trade_date"].unique())
    missing = [d for d in days if d not in mo_days]
    if not missing:
        print("MO 2026 年日线已完整")
        return
    print("待补交易日：", missing)
    frames = []
    for d in missing:
        for ex in sorted(ut.OPT_EXCH):
            df = ut.call(pro, "opt_daily", trade_date=d, exchange=ex)
            if df is not None and len(df):
                frames.append(df)
    if not frames:
        print("接口未返回新数据")
        return
    new = pd.concat(frames, ignore_index=True)
    new["trade_date"] = new["trade_date"].astype(str)
    for c in old.columns:
        if c not in new.columns:
            new[c] = None
    shutil.copy2(fp, fp + ".bak_20261212")
    out = pd.concat([old, new[old.columns]], ignore_index=True).drop_duplicates(["ts_code", "trade_date"], keep="last")
    out.to_parquet(fp, index=False)
    mo_new = out[out.ts_code.str.startswith("MO")]
    print("补齐完成：新增 %d 行，MO 覆盖至 %s（共 %d 行）" % (len(new), mo_new.trade_date.max(), len(mo_new)))


if __name__ == "__main__":
    main()
