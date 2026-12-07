# -*- coding: utf-8 -*-
"""World Bank 商品价格（Pink Sheet）月频金银 → 应用数据/wb_metals_monthly.csv
用于黄金/白银六维评分的长历史回测（1960 起月频，与本地日频拼接）。
URL 中哈希段每年随世界银行更新变化；失败时保留旧文件，不阻断 run.py。
"""
import io
import os
import sys
import urllib.request

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import APP_DATA  # noqa: E402

URL = ("https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e"
       "-0050012026/related/CMO-Historical-Data-Monthly.xlsx")
OUT = os.path.join(APP_DATA, "wb_metals_monthly.csv")


def main():
    try:
        req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
        raw = urllib.request.urlopen(req, timeout=90).read()
        d = pd.read_excel(io.BytesIO(raw), sheet_name="Monthly Prices", skiprows=4)
        d = d.rename(columns={d.columns[0]: "ym"})
        d = d[d["ym"].astype(str).str.match(r"^\d{4}M\d{2}$")]
        d["date"] = pd.to_datetime(d["ym"].str.replace("M", "-") + "-01")
        out = d[["date", "Gold", "Silver"]].rename(columns={"Gold": "gold_wb", "Silver": "silver_wb"})
        out["gold_wb"] = pd.to_numeric(out["gold_wb"], errors="coerce")
        out["silver_wb"] = pd.to_numeric(out["silver_wb"], errors="coerce")
        out = out.dropna(how="all", subset=["gold_wb", "silver_wb"])
        out.to_csv(OUT, index=False)
        print("WB 月频金银 → %s（%d 行，%s → %s）" %
              (OUT, len(out), out["date"].min().date(), out["date"].max().date()))
    except Exception as e:  # noqa: BLE001
        print("[warn] WB 商品价格拉取失败（保留旧文件）：%s" % str(e)[:100])


if __name__ == "__main__":
    main()
