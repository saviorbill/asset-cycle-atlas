# -*- coding: utf-8 -*-
"""补齐本地全A面板缺失的已退市/未入指股票历史行情（2015-12 ~ 最新），消除幸存者偏差。

- 分片缓存：应用数据/cache/delisted_shards/{daily,daily_basic,adj_factor}/{ticker}.parquet（断点续传）
- 合成输出：应用数据/cache/delisted_panel.parquet（与 panel_csi_all_full.parquet 同 schema，前复权锚定最后 adj_factor）
- 供 update_tushare.build_panel() 在每次重建主面板时自动合并。
"""
import concurrent.futures
import os
import sys
import threading
import time

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR, CACHE_DIR  # noqa: E402
import update_tushare as ut  # noqa: E402

SHARD_DIR = os.path.join(CACHE_DIR, "delisted_shards")
OUT_FP = os.path.join(CACHE_DIR, "delisted_panel.parquet")
START_DATE = "20151201"


def missing_tickers():
    sb = pd.read_csv(os.path.join(DATA_DIR, "stock_basic_all.csv"))
    p = pd.read_parquet(os.path.join(DATA_DIR, "panel_csi_all_full.parquet"), columns=["ticker"])
    have = set(p["ticker"].unique())
    return sorted(set(sb["ts_code"].dropna()) - have)


_RATE_LOCK = threading.Lock()
_LAST_CALL = [0.0]
_WORKERS = 4


def throttled_call(pro, ep, **kw):
    """4 线程共享全局限速（≤94 次/分），网络等待并行，失败短退避重试。"""
    fn = getattr(pro, ep)
    for att in range(4):
        with _RATE_LOCK:
            wait = max(0.0, 0.64 - (time.time() - _LAST_CALL[0]))
            if wait:
                time.sleep(wait)
            _LAST_CALL[0] = time.time()
        try:
            df = fn(**kw)
            return df if df is not None and len(df) else None
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            if any(k in msg for k in ("已过期", "token不对", "Token不对", "无效", "认证失败")):
                print("[致命] Tushare 凭证失效：%s" % msg[:60], flush=True)
                return None
            time.sleep(1.5 * (att + 1))
    return None


def fetch_one(pro, ep, cols, code):
    fp = os.path.join(SHARD_DIR, ep, code + ".parquet")
    if os.path.exists(fp):
        return pd.read_parquet(fp)
    end = (pd.Timestamp.today() - pd.Timedelta(days=1)).strftime("%Y%m%d")
    df = throttled_call(pro, ep, ts_code=code, start_date=START_DATE, end_date=end)
    if df is None or not len(df):
        return None
    df = df.drop_duplicates(subset=["ts_code", "trade_date"]).copy()
    for c in cols:
        if c not in df.columns:
            df[c] = None
    df = ut._numeric(df)[cols].sort_values("trade_date", ignore_index=True)
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    df.to_parquet(fp, index=False)
    return df


def build_delisted_panel(tickers):
    dly_parts, bas_parts, adj_parts = [], [], []
    for code in tickers:
        for ep, parts in (("daily", dly_parts), ("daily_basic", bas_parts), ("adj_factor", adj_parts)):
            fp = os.path.join(SHARD_DIR, ep, code + ".parquet")
            if os.path.exists(fp):
                parts.append(pd.read_parquet(fp))
    if not dly_parts:
        print("无退市股分片可合并")
        return None
    dly = pd.concat(dly_parts, ignore_index=True)
    bas = pd.concat(bas_parts, ignore_index=True) if bas_parts else pd.DataFrame(columns=ut.BASIC_COLS)
    adj = pd.concat(adj_parts, ignore_index=True) if adj_parts else pd.DataFrame(columns=["ts_code", "trade_date", "adj_factor"])

    df = dly.merge(bas.drop(columns=["close"], errors="ignore"), on=["ts_code", "trade_date"], how="left")
    df = df.merge(adj, on=["ts_code", "trade_date"], how="left")
    last_adj = adj.sort_values("trade_date").groupby("ts_code")["adj_factor"].last()
    df["adj_last"] = df["ts_code"].map(last_adj)
    ratio = (df["adj_factor"] / df["adj_last"]).fillna(1.0)

    vol = pd.to_numeric(df["vol"], errors="coerce")
    amt = pd.to_numeric(df["amount"], errors="coerce")
    out = pd.DataFrame()
    out["date"] = pd.to_datetime(df["trade_date"], format="%Y%m%d")
    out["ticker"] = df["ts_code"]
    out["close_raw"] = pd.to_numeric(df["close"], errors="coerce")
    for c in ["open", "high", "low", "close"]:
        out[c] = pd.to_numeric(df[c], errors="coerce") * ratio
    out["volume"] = vol * 100.0
    out["amount"] = amt * 1000.0
    out["vwap"] = np.where(vol > 0, amt * 10.0 / vol, np.nan) * ratio
    for c in ["total_mv", "turnover_rate", "pe", "pb", "ps", "ps_ttm",
              "dv_ratio", "dv_ttm", "total_share", "float_share", "free_share"]:
        out[c] = pd.to_numeric(df[c], errors="coerce") if c in df.columns else np.nan
    out = out.sort_values(["ticker", "date"], ignore_index=True)[ut.PANEL_COLS]
    out.to_parquet(OUT_FP, index=False)
    print("退市股面板已合成 → %s（%d 行，%d 只，%s ~ %s）" % (
        OUT_FP, len(out), out["ticker"].nunique(),
        out["date"].min().date(), out["date"].max().date()), flush=True)
    return out


def main():
    codes = missing_tickers()
    print("待补缺失股票 %d 只（起始日 %s）" % (len(codes), START_DATE), flush=True)
    pro = ut.get_pro()
    specs = [("daily", ut.DAILY_COLS), ("daily_basic", ut.BASIC_COLS), ("adj_factor", ["ts_code", "trade_date", "adj_factor"])]
    def work(code):
        got = False
        for ep, cols in specs:
            df = fetch_one(pro, ep, cols, code)
            if df is not None and len(df):
                got = True
        return int(got)

    ok_cnt = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=_WORKERS) as ex:
        for i, got in enumerate(ex.map(work, codes), 1):
            ok_cnt += got
            if i % 25 == 0 or i == len(codes):
                print("  进度 %d/%d（有数据 %d 只，%.1f%%）" % (i, len(codes), ok_cnt, ok_cnt / i * 100), flush=True)
    build_delisted_panel(codes)


if __name__ == "__main__":
    main()
