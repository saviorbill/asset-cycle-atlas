# -*- coding: utf-8 -*-
"""地缘政治风险指数 GPR（Caldara & Iacoviello，月度，1900 起）→ 应用数据/gpr_monthly.csv
公开数据源，用于黄金/白银六维评分的避险维度（补上 VIX/STLFSI 之前的早期历史）。
失败时保留旧文件，不阻断 run.py。
"""
import io
import os
import sys
import urllib.request

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import APP_DATA  # noqa: E402

URL = "https://www.matteoiacoviello.com/gpr_files/data_gpr_export.xls"
OUT = os.path.join(APP_DATA, "gpr_monthly.csv")


def main():
    try:
        req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
        raw = urllib.request.urlopen(req, timeout=300).read()
        d = pd.read_excel(io.BytesIO(raw))
        # GPRH = 1900 起历史口径（GPR 新版仅 1985 起）
        col = "GPRH" if "GPRH" in d.columns else "GPR"
        out = d[["month", col]].rename(columns={"month": "date", col: "gpr"}).dropna()
        out["date"] = pd.to_datetime(out["date"])
        out["gpr"] = pd.to_numeric(out["gpr"], errors="coerce")
        out = out.dropna()
        out.to_csv(OUT, index=False)
        print("GPR 月频 → %s（%d 行，%s → %s）" % (OUT, len(out), out["date"].min().date(), out["date"].max().date()))
    except Exception as e:  # noqa: BLE001
        print("[warn] GPR 拉取失败（保留旧文件）：%s" % str(e)[:100])


if __name__ == "__main__":
    main()
