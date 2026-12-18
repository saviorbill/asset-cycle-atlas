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


def read_eastmoney_sti():
    """东财富时新加坡海峡时报（secid=100.STI），与 Choice xlsx 同口径（2026-11-18 收盘 5054.89 完全一致）。"""
    import json
    import urllib.request
    url = ("https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=100.STI"
           "&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f53&klt=101&fqt=1&beg=20261101&end=20991231")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"})
    raw = json.loads(urllib.request.urlopen(req, timeout=10).read().decode("utf-8"))
    klines = ((raw or {}).get("data") or {}).get("klines") or []
    if not klines:
        return None
    rows = [(pd.Timestamp(k.split(",")[0]), float(k.split(",")[1])) for k in klines]
    return pd.Series(dict(rows)).sort_index()


def load_index(code):
    x = read_xlsx(code)
    g = read_global(code)
    if code == "STI":
        try:
            em = read_eastmoney_sti()
            if em is not None and len(em):
                if x is None or not len(x):
                    return em
                tail = em[em.index > x.index[-1]]
                if len(tail):
                    return pd.concat([x, tail])
        except Exception:
            pass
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
