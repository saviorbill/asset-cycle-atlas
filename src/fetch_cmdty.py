# -*- coding: utf-8 -*-
"""抓取商品期货主力映射与主力合约日线 → ml_data/fut_cmdty/（海龟策略实验用）"""
import os
import sys
import time

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR, CMDTY_DIR  # noqa: E402

OUT = os.path.join(CMDTY_DIR, "fut_cmdty")
os.makedirs(OUT, exist_ok=True)

SYMS = ["CU.SHF", "AL.SHF", "ZN.SHF", "AU.SHF", "AG.SHF", "RB.SHF", "I.DCE", "J.DCE", "JM.DCE",
        "SC.INE", "RU.SHF", "BU.SHF", "TA.ZCE", "MA.ZCE", "L.DCE",
        "M.DCE", "Y.DCE", "P.DCE", "SR.ZCE", "CF.ZCE", "C.DCE", "A.DCE", "LH.DCE", "LC.GFE", "PS.GFE"]


def main():
    for line in open(os.path.expanduser("~/.ashare_env")):
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.strip().split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip("\"'"))
    import update_tushare as ut
    pro = ut.get_pro()

    basics = []
    for ex in ["SHFE", "DCE", "CZCE", "INE", "GFEX"]:
        b = ut.call(pro, "fut_basic", exchange=ex, fut_type="1")
        if b is not None:
            basics.append(b)
    pd.concat(basics, ignore_index=True).to_parquet(os.path.join(OUT, "fut_basic_cmdty.parquet"), index=False)
    print("合约基础信息已缓存", flush=True)

    maps = []
    for s in SYMS:
        fp = os.path.join(OUT, "map_%s.parquet" % s)
        if os.path.exists(fp):
            m = pd.read_parquet(fp)
        else:
            m = ut.call(pro, "fut_mapping", ts_code=s, start_date="20100101", end_date="20261210")
            if m is None:
                print("[warn] mapping 空：%s" % s, flush=True)
                continue
            m.to_parquet(fp, index=False)
        maps.append(m)
        print("映射 %-7s %4d 行" % (s, len(m)), flush=True)
    mp = pd.concat(maps, ignore_index=True)
    contracts = sorted(mp.mapping_ts_code.unique())
    todo = [c for c in contracts if not os.path.exists(os.path.join(OUT, "bar_%s.parquet" % c))]
    print("共 %d 个主力合约，待抓 %d 个" % (len(contracts), len(todo)), flush=True)
    ok = 0
    for i, c in enumerate(todo):
        df = ut.call(pro, "fut_daily", ts_code=c)
        if df is not None and len(df):
            df.to_parquet(os.path.join(OUT, "bar_%s.parquet" % c), index=False)
            ok += 1
        if (i + 1) % 50 == 0:
            print("  进度 %d/%d（成功 %d）" % (i + 1, len(todo), ok), flush=True)
    print("完成：新增 %d 个合约日线" % ok, flush=True)


if __name__ == "__main__":
    main()
