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
    if not basics:
        print("[warn] 期货基础信息拉取失败（Tushare 不可用），保留本地缓存继续。", flush=True)
        return
    pd.concat(basics, ignore_index=True).to_parquet(os.path.join(OUT, "fut_basic_cmdty.parquet"), index=False)
    print("合约基础信息已缓存", flush=True)

    today = pd.Timestamp.now().strftime("%Y%m%d")
    maps = []
    map_updated = False
    for s in SYMS:
        fp = os.path.join(OUT, "map_%s.parquet" % s)
        if os.path.exists(fp):
            m = pd.read_parquet(fp)
            last_d = int(m.trade_date.max())
            start_d = (pd.Timestamp(str(last_d)) - pd.Timedelta(days=10)).strftime("%Y%m%d")
            inc = ut.call(pro, "fut_mapping", ts_code=s, start_date=start_d, end_date=today)
            if inc is not None and len(inc):
                merged = pd.concat([m, inc], ignore_index=True).drop_duplicates(
                    ["ts_code", "trade_date"], keep="last").sort_values("trade_date")
                if len(merged) != len(m) or int(merged.trade_date.max()) > last_d:
                    merged.to_parquet(fp, index=False)
                    m = merged
                    map_updated = True
        else:
            m = ut.call(pro, "fut_mapping", ts_code=s, start_date="20100101", end_date=today)
            if m is None:
                print("[warn] mapping 空：%s" % s, flush=True)
                continue
            m.to_parquet(fp, index=False)
            map_updated = True
        maps.append(m)
        print("映射 %-7s %4d 行（至 %s）" % (s, len(m), m.trade_date.max()), flush=True)
    mp = pd.concat(maps, ignore_index=True)
    contracts = sorted(mp.mapping_ts_code.unique())
    recent_cut = (pd.Timestamp.now() - pd.Timedelta(days=20)).strftime("%Y%m%d")
    recent_codes = set(mp[mp.trade_date >= recent_cut].mapping_ts_code.unique())
    todo = []
    for c in contracts:
        bfp = os.path.join(OUT, "bar_%s.parquet" % c)
        if not os.path.exists(bfp):
            todo.append(c)
        elif c in recent_codes:
            bmax = pd.read_parquet(bfp, columns=["trade_date"]).trade_date.max()
            if int(bmax) < int(m.trade_date.max()):
                todo.append(c)
    print("共 %d 个主力合约，待补抓 %d 个" % (len(contracts), len(todo)), flush=True)
    ok = 0
    for i, c in enumerate(todo):
        df = ut.call(pro, "fut_daily", ts_code=c)
        if df is not None and len(df):
            df.to_parquet(os.path.join(OUT, "bar_%s.parquet" % c), index=False)
            ok += 1
        if (i + 1) % 50 == 0:
            print("  进度 %d/%d（成功 %d）" % (i + 1, len(todo), ok), flush=True)
    if ok > 0 or map_updated:
        for derived in ("carry_panel.parquet", "curve_panel.parquet"):
            dfp = os.path.join(OUT, derived)
            if os.path.exists(dfp):
                os.remove(dfp)
                print("已清除派生缓存 %s" % derived, flush=True)
    print("完成：新增/更新 %d 个合约日线" % ok, flush=True)


if __name__ == "__main__":
    main()
