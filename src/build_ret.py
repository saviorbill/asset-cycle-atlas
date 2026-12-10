# -*- coding: utf-8 -*-
"""资产回报率矩阵（首页，与资产相关性并置）→ web/ret.js

与 build_corr.py 同资产池同口径：左图 = 近 12 个完整月月度收益，右图 = 近 10 个自然年年度收益。
输出：assets / months(YYYY-MM) / mret(16×12, %) / years / yret(16×10, %)
已注册 run.py（build_corr 之后）。
"""
import glob
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, DATA_DIR, APP_DATA  # noqa: E402

OUT = os.path.join(ROOT, "web", "ret.js")

IDX = {
    "沪深300": ("cn", "沪深300"),
    "恒生指数": ("gl", "HSI"), "日经225": ("gl", "N225"), "韩国综合": ("gl", "KS11"),
    "印度SENSEX": ("gl", "SENSEX"), "德国DAX": ("gl", "GDAXI"), "法国CAC40": ("gl", "FCHI"),
    "英国富时100": ("gl", "FTSE"), "加拿大TSX": ("gl", "SPTSX"),
    "巴西IBOV": ("gl", "IBOVESPA"), "澳洲ASX200": ("gl", "AS51"), "标普500": ("gl", "SPX"),
    "黄金": ("gold", None), "白银": ("silver", None), "布伦特原油": ("brent", None), "比特币": ("btc", None),
}
ORDER = ["标普500", "德国DAX", "法国CAC40", "英国富时100", "加拿大TSX",
             "日经225", "澳洲ASX200", "韩国综合", "印度SENSEX", "恒生指数", "沪深300",
             "巴西IBOV",
             "黄金", "白银", "布伦特原油", "比特币"]


def load_series():
    px_cn = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    out = {}
    for name, (src, code) in IDX.items():
        try:
            if src == "cn":
                s = px_cn[code].replace(0, np.nan)
            elif src == "gl":
                fs = sorted(glob.glob(os.path.join(DATA_DIR, "ml_data", "index_global", "*.parquet")))
                d = pd.concat(pd.read_parquet(f, columns=["ts_code", "trade_date", "close"]) for f in fs)
                d = d[d.ts_code == code]
                d["trade_date"] = pd.to_datetime(d["trade_date"].astype(str))
                s = d.drop_duplicates("trade_date").set_index("trade_date")["close"]
            elif src == "gold":
                s = pd.read_csv(os.path.join(APP_DATA, "gold_brent.csv"), parse_dates=["date"]).set_index("date")["gold"]
            elif src == "silver":
                s = pd.read_csv(os.path.join(APP_DATA, "silver_daily.csv"), parse_dates=["date"]).set_index("date")["close"]
            elif src == "brent":
                s = pd.read_csv(os.path.join(APP_DATA, "gold_brent.csv"), parse_dates=["date"]).set_index("date")["brent"]
            else:
                s = pd.read_csv(os.path.join(APP_DATA, "btc_daily.csv"), parse_dates=["date"]).set_index("date")["close"]
            s = pd.to_numeric(s, errors="coerce").dropna()
            if len(s) > 300:
                out[name] = s
        except Exception as e:  # noqa: BLE001
            print("[warn] %s 失败：%s" % (name, str(e)[:60]))
    return out


def main():
    series = load_series()
    assets = [a for a in ORDER if a in series]
    me = {n: s.resample("ME").last() for n, s in series.items()}
    now = max(v.index.max() for v in me.values())
    # 近 12 个完整月（不含当月）
    months = pd.date_range(end=now, periods=13, freq="ME")[:12]
    # 月度收益：两个月末的比值
    mret = []
    for a in assets:
        row = []
        mm = me[a].reindex(months).ffill()   # 部分市场月末非交易日，向前取值避免收益丢失
        for i in range(1, 13):
            try:
                v = mm.iloc[i] / mm.iloc[i - 1] - 1
                row.append(round(float(v) * 100, 1) if pd.notna(v) else None)
            except Exception:  # noqa: BLE001
                row.append(None)
        mret.append(row)
    # 近 10 个自然年（首末比，2026 为年初至今）
    y0 = now.year - 9
    years = list(range(y0, now.year + 1))
    yret = []
    for a in assets:
        s = series[a]
        row = []
        for y in years:
            sy = s[s.index.year == y]
            if len(sy) < 10:
                row.append(None)
                continue
            prev = s[s.index < pd.Timestamp("%d-01-01" % y)]
            base = prev.iloc[-1] if len(prev) else sy.iloc[0]
            row.append(round(float(sy.iloc[-1] / base - 1) * 100, 1))
        yret.append(row)
    out = dict(assets=assets,
               months=[m.strftime("%Y-%m") for m in months[1:]],
               mret=mret, years=years, yret=yret,
               note="左：近 12 个完整月月度收益（%）；右：近 10 个自然年收益（%），末年按年初至今计。"
                    "资产池与相关性矩阵一致；收益为价格指数，未含股息。")
    js = "window.WAW = window.WAW || {};\nwindow.WAW.ret=%s;" % json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    open(OUT, "w", encoding="utf-8").write(js)
    print("回报率矩阵 → %s（%d 资产 × %d 月 / %d 年，%.0f KB）"
          % (OUT, len(assets), len(months) - 1, len(years), len(js) / 1024))


if __name__ == "__main__":
    main()
