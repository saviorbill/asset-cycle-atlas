"""海外指数统一读取：Choice xlsx 长历史 + Tushare index_global 最新行情（日收益链式拼接）

背景：指数/K线导出_*.xlsx 为一次性导出的长历史文件（停在 2026-11-18），
而 update_tushare.py global 维护的 ml_data/index_global 持续更新。
直接优先读 xlsx 会让首页地图、美股/日股页停留在旧日期；这里以 xlsx 末值为锚，
用 index_global 的日收益向后链式延伸，既保留长历史又避免两源微小价差造成跳空。
"""
import glob
import os

import pandas as pd

from config import OVERSEAS_DIR, DATA_DIR

_TUSHARE_CACHE = None
TUSHARE_CODE = {"DJIA": "DJI"}


def read_xlsx(code):
    fp = os.path.join(OVERSEAS_DIR, "K线导出_%s_日线数据.xlsx" % code)
    if not os.path.exists(fp):
        return None
    d = pd.read_excel(fp)
    if "交易时间" not in d.columns or "收盘价" not in d.columns:
        return None
    dt = pd.to_datetime(d["交易时间"], errors="coerce")
    v = pd.to_numeric(d["收盘价"], errors="coerce")
    s = pd.Series(v.values, index=dt).dropna().sort_index()
    s = s[s > 0]
    return s[~s.index.duplicated(keep="last")] if len(s) else None


def read_global(code):
    global _TUSHARE_CACHE
    tc = TUSHARE_CODE.get(code, code)
    if _TUSHARE_CACHE is None:
        fs = sorted(glob.glob(os.path.join(DATA_DIR, "ml_data", "index_global", "*.parquet")))
        if not fs:
            _TUSHARE_CACHE = {}
        else:
            d = pd.concat([pd.read_parquet(f, columns=["ts_code", "trade_date", "close"]) for f in fs],
                          ignore_index=True)
            d["d"] = pd.to_datetime(d["trade_date"].astype(str), errors="coerce")
            d["close"] = pd.to_numeric(d["close"], errors="coerce")
            d = d.dropna(subset=["d", "close"])
            d = d[d.close > 0].sort_values("d").drop_duplicates(["ts_code", "d"], keep="last")
            _TUSHARE_CACHE = {k: g.set_index("d")["close"].sort_index() for k, g in d.groupby("ts_code")}
    return _TUSHARE_CACHE.get(tc)


def load_index(code):
    x = read_xlsx(code)
    g = read_global(code)
    if x is None or not len(x):
        return g
    if g is None or not len(g):
        return x
    tail = g[g.index > x.index[-1]]
    if tail.empty:
        return x
    base_g = g[g.index <= x.index[-1]]
    if not len(base_g):
        return x
    anchor = float(base_g.iloc[-1])
    prev = pd.concat([pd.Series([anchor], index=[base_g.index[-1]]), tail])
    ext = float(x.iloc[-1]) * (prev / prev.shift(1)).dropna().cumprod()
    return pd.concat([x, ext])
