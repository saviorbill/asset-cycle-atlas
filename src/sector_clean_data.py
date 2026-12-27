# -*- coding: utf-8 -*-
"""板块轮动干净赛道数据层（全收益指数信号 + 固定 ETF 执行收益 + 短融现金收益）

- 赛道主表：应用数据/sector_clean_master.csv（37 个 A 股赛道 + 6 个港股赛道，ETF 与全收益指数一一固定）
- 信号口径：同一跟踪全收益指数收盘价计算相对沪深300的 120 日 / 20 日超额收益分位（80% / 20%）
- 执行口径：ETF 上市后使用固定那只 ETF 的真实 close/pre_close 与 open/pre_close；上市前用同指数全收益收益
- 现金收益：短融ETF（511360.SH）close/pre_close - 1
- 增量更新失败时保留本地缓存，保证构建可离线完成
"""
import json
import os
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from config import INDEX_CSV, CACHE_DIR, APP_DATA, ETF_DAILY_CSV

MASTER_CSV = os.path.join(APP_DATA, "sector_clean_master.csv")
IDX_PQ = os.path.join(CACHE_DIR, "sector_clean_index_close.parquet")
ETF_PQ = os.path.join(CACHE_DIR, "sector_clean_etf_daily.parquet")
FOMC_CSV = os.path.join(CACHE_DIR, "hk_fed_fomc_events.csv")
FAST_PQ = os.path.join(CACHE_DIR, "fast_hs300.parquet")
CASH_CODE = "511360.SH"
BOND_ETF_CODE = "511260.SH"
BOND_TRACK_KEY = "__BOND10__"

W_LONG, W_SHORT = 0.8, 0.2

ORIG_MAP = {
    "半导体设备": "半导体电子", "芯片": "半导体电子", "消费电子": "半导体电子",
    "通信设备": "计算机软件", "人工智能": "计算机软件", "软件": "计算机软件",
    "计算机": "半导体电子", "游戏": "计算机软件",
    "机器人": "机械装备", "工程机械": "机械装备", "军工": "军工农业其他", "农业养殖": "军工农业其他",
    "创新药": "医药生物", "医疗": "医药生物", "医药": "医药生物",
    "白酒": "食品饮料", "食品": "食品饮料", "主要消费": "消费传媒", "旅游": "消费传媒",
    "传媒": "消费传媒", "家电": "家用电器",
    "新能源车": "汽车", "电池": "新能源设备", "光伏": "新能源设备", "电力": "公用环保",
    "煤炭": "煤炭", "钢铁": "钢铁", "稀土": "有色金属", "有色金属": "有色金属",
    "油气石化": "石油石化", "化工": "基础化工", "建材": "建筑建材", "基建": "建筑建材",
    "房地产": "房地产", "银行": "银行", "证券": "非银金融", "非银保险": "非银金融",
}

HK_GROUPS = {
    "港股科技": ["港股互联网", "港股科技", "港股信息"],
    "港股医药": ["港股医药", "港股创新药", "港股医疗主题"],
    "港股消费": ["港股消费"],
    "港股汽车": ["港股汽车"],
    "港股红利": ["港股高股息", "港股高息精选"],
    "港股金融": ["港股非银", "港股内地金融"],
}
HK_TRACK_GROUP = {t: g for g, ts in HK_GROUPS.items() for t in ts}

SHORT_ETF = {
    "半导体设备": "半导体设备ETF", "芯片": "芯片ETF", "通信设备": "通信ETF", "人工智能": "人工智能ETF",
    "软件": "软件ETF", "计算机": "计算机ETF", "消费电子": "消费电子ETF", "机器人": "机器人ETF",
    "创新药": "创新药ETF", "医疗": "医疗ETF", "医药": "医药ETF", "白酒": "酒ETF",
    "食品": "食品ETF", "主要消费": "主要消费ETF", "旅游": "旅游ETF", "游戏": "游戏ETF",
    "传媒": "传媒ETF", "家电": "家电ETF", "新能源车": "新能源车ETF", "电池": "电池ETF",
    "光伏": "光伏ETF", "电力": "电力ETF", "煤炭": "煤炭ETF", "钢铁": "钢铁ETF",
    "稀土": "稀土ETF", "有色金属": "有色ETF", "油气石化": "油气ETF", "化工": "化工ETF",
    "建材": "建材ETF", "基建": "基建ETF", "房地产": "房地产ETF", "银行": "银行ETF",
    "证券": "证券ETF", "非银保险": "非银ETF", "军工": "军工ETF", "农业养殖": "养殖ETF",
    "工程机械": "工程机械ETF",
    "港股互联网": "港股互联网ETF", "港股科技": "港股科技ETF", "港股医药": "港股医药ETF",
    "港股消费": "港股消费ETF", "港股高股息": "港股高股息ETF", "港股非银": "港股非银ETF",
    "港股信息": "港股信息技术ETF", "港股创新药": "港股创新药ETF", "港股医疗主题": "港股医疗ETF",
    "港股汽车": "港股汽车ETF", "港股高息精选": "港股高息精选ETF", "港股内地金融": "港股内地金融ETF",
}


def _get_env(name):
    v = os.environ.get(name)
    if v:
        return v.strip()
    p = os.path.expanduser("~/.ashare_env")
    if os.path.exists(p):
        for line in open(p, encoding="utf-8"):
            line = line.strip()
            if line.startswith("export "):
                line = line[7:].strip()
            if "=" in line:
                k, val = line.split("=", 1)
                if k.strip() == name:
                    return val.strip().strip('"').strip("'")
    return None


def _ts_call(url, token, api_name, params, tries=4):
    if not token:
        return pd.DataFrame()
    for k in range(tries):
        try:
            body = json.dumps({"api_name": api_name, "token": token, "params": params}).encode()
            req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=35) as r:
                d = json.loads(r.read().decode())
            data = d.get("data")
            if data and data.get("items") is not None:
                return pd.DataFrame(data["items"], columns=data["fields"])
            if d.get("code") in (40001, 40002):
                return pd.DataFrame()
        except Exception:
            pass
        time.sleep(1.2 * (k + 1))
    return pd.DataFrame()


def update_clean_caches():
    token = _get_env("TUSHARE_TOKEN")
    url = _get_env("TUSHARE_API_URL") or "https://api.tushare.pro"
    if not token or not os.path.exists(MASTER_CSV):
        return False
    mdf = pd.read_csv(MASTER_CSV)
    idx_old = pd.read_parquet(IDX_PQ) if os.path.exists(IDX_PQ) else pd.DataFrame(columns=["date", "sig_close", "track", "sig_code"])
    etf_old = pd.read_parquet(ETF_PQ) if os.path.exists(ETF_PQ) else pd.DataFrame(columns=["date", "open", "close", "pre_close", "amount", "ret", "gap", "track", "etf_code"])
    idx_old["date"] = pd.to_datetime(idx_old["date"])
    etf_old["date"] = pd.to_datetime(etf_old["date"])

    now_d = pd.Timestamp.now()
    end_dt = now_d.normalize() if (now_d.hour * 60 + now_d.minute) >= (15 * 60 + 5) else (now_d.normalize() - pd.Timedelta(days=1))
    end_s = end_dt.strftime("%Y%m%d")

    def fetch_idx(code):
        sub = idx_old[idx_old["sig_code"] == code]
        start = (sub["date"].max() - pd.Timedelta(days=10)).strftime("%Y%m%d") if len(sub) else "20160101"
        df = _ts_call(url, token, "index_daily", {"ts_code": code, "start_date": start, "end_date": end_s})
        if df.empty or "close" not in df.columns:
            return None
        df["date"] = pd.to_datetime(df["trade_date"].astype(str), format="%Y%m%d")
        df["sig_close"] = pd.to_numeric(df["close"], errors="coerce")
        code_map = dict(zip(mdf["idx_code"], mdf["track"]))
        tr = code_map.get(code)
        if tr is None:
            return None
        return pd.DataFrame({"date": df["date"], "sig_close": df["sig_close"], "track": tr, "sig_code": code}).dropna()

    def fetch_etf(code, track_name=None):
        sub = etf_old[etf_old["etf_code"] == code]
        start = (sub["date"].max() - pd.Timedelta(days=10)).strftime("%Y%m%d") if len(sub) else "20160101"
        df = _ts_call(url, token, "fund_daily", {"ts_code": code, "start_date": start, "end_date": end_s})
        if df.empty or "close" not in df.columns:
            return None
        for c in ("open", "close", "pre_close", "amount"):
            df[c] = pd.to_numeric(df[c], errors="coerce")
        df["date"] = pd.to_datetime(df["trade_date"].astype(str), format="%Y%m%d")
        df = df.sort_values("date")
        df["ret"] = df["close"] / df["pre_close"] - 1.0
        df["gap"] = df["open"] / df["pre_close"] - 1.0
        tr = BOND_TRACK_KEY if code == BOND_ETF_CODE else (track_name or (code_map_etf.get(code, "")))
        df["track"] = tr
        df["etf_code"] = code
        return df[["date", "open", "close", "pre_close", "amount", "ret", "gap", "track", "etf_code"]].dropna(subset=["close", "pre_close"])

    code_map_etf = dict(zip(mdf["etf_code"], mdf["track"]))
    try:
        with ThreadPoolExecutor(max_workers=4) as ex:
            idx_new = [x for x in ex.map(fetch_idx, list(mdf["idx_code"])) if x is not None and len(x)]
            etf_codes = list(mdf["etf_code"]) + [CASH_CODE, BOND_ETF_CODE]
            etf_new = [x for x in ex.map(lambda c: fetch_etf(c), etf_codes) if x is not None and len(x)]
        if idx_new:
            out_i = pd.concat([idx_old] + idx_new, ignore_index=True).drop_duplicates(["date", "track"], keep="last").sort_values(["date", "track"])
            tmp = IDX_PQ + ".tmp"
            out_i.to_parquet(tmp, index=False)
            os.replace(tmp, IDX_PQ)
        if etf_new:
            out_e = pd.concat([etf_old] + etf_new, ignore_index=True).drop_duplicates(["date", "etf_code"], keep="last").sort_values(["date", "etf_code"])
            tmp = ETF_PQ + ".tmp"
            out_e.to_parquet(tmp, index=False)
            os.replace(tmp, ETF_PQ)
        return bool(idx_new or etf_new)
    except Exception as e:
        print("  [板块干净口径] 增量更新异常，使用本地缓存：%s" % str(e)[:80])
        return False


def load_clean_inputs(update=True):
    if update:
        try:
            update_clean_caches()
        except Exception as e:
            print("  [板块干净口径] 更新跳过：%s" % str(e)[:80])

    mdf = pd.read_csv(MASTER_CSV)
    tracks = sorted(mdf["track"].unique())
    mdf = mdf.set_index("track").loc[tracks].reset_index()

    sig = pd.read_parquet(IDX_PQ)
    etf = pd.read_parquet(ETF_PQ)
    sig["date"] = pd.to_datetime(sig["date"])
    etf["date"] = pd.to_datetime(etf["date"])
    piv_sig = sig.pivot(index="date", columns="track", values="sig_close").reindex(columns=tracks)

    cal = pd.DatetimeIndex(sorted(piv_sig.index.unique()))
    piv_sig = piv_sig.reindex(cal).ffill()
    sig_ret = piv_sig.pct_change(fill_method=None).fillna(0.0)

    etf_ret = pd.DataFrame(0.0, index=cal, columns=tracks)
    etf_gap = pd.DataFrame(0.0, index=cal, columns=tracks)
    has_etf = pd.DataFrame(False, index=cal, columns=tracks)
    etf_df_map = {t: g for t, g in etf.groupby("track")}
    for _, r in mdf.iterrows():
        t, ec = r["track"], r["etf_code"]
        ld = pd.to_datetime(str(r["list_date"]), format="%Y%m%d") if str(r["list_date"]).isdigit() else None
        e = etf_df_map.get(t)
        if e is None or e.empty:
            continue
        e = e[e["etf_code"] == ec].drop_duplicates("date").set_index("date").sort_index()
        if ld is None:
            ld = e.index.min()
        r_s, g_s = e["ret"].reindex(cal), e["gap"].reindex(cal)
        use = r_s.notna() & (cal >= ld)
        etf_ret.loc[use, t] = r_s[use]
        etf_gap.loc[use, t] = g_s[use]
        has_etf.loc[use, t] = True

    hyb_ret = pd.DataFrame(np.where(has_etf, etf_ret, sig_ret), index=cal, columns=tracks).fillna(0.0)
    hyb_gap = pd.DataFrame(np.where(has_etf, etf_gap, 0.0), index=cal, columns=tracks).fillna(0.0)

    idx_hs = pd.read_csv(INDEX_CSV, usecols=["date", "沪深300"])
    idx_hs["date"] = pd.to_datetime(idx_hs["date"])
    hs = idx_hs.set_index("date")["沪深300"].reindex(cal).ffill().dropna()
    cal = hs.index
    hs_ser = hs.reindex(cal)
    b_nav = hs / hs.iloc[0]

    rel = piv_sig.reindex(cal).div(b_nav, axis=0)
    sig_score = (W_LONG * (rel / rel.shift(120) - 1).rank(axis=1, pct=True)
                 + W_SHORT * (rel / rel.shift(20) - 1).rank(axis=1, pct=True)) * 100
    rs120 = (rel / rel.shift(120) - 1) * 100
    rs20 = (rel / rel.shift(20) - 1) * 100

    cash_df = pd.read_csv(ETF_DAILY_CSV, usecols=["ts_code", "trade_date", "close", "pre_close"])
    cash_df = cash_df[cash_df.ts_code == CASH_CODE].copy()
    cash_df["date"] = pd.to_datetime(cash_df.trade_date.astype(str), format="%Y%m%d")
    cash_r = (cash_df.set_index("date")["close"] / cash_df.set_index("date")["pre_close"] - 1).reindex(cal)
    cash_etf = etf[etf["etf_code"] == CASH_CODE].drop_duplicates("date").set_index("date").sort_index()["ret"].reindex(cal)
    cash_r = cash_r.fillna(cash_etf).fillna(0.0)

    fast = pd.read_parquet(FAST_PQ)["fast"].reindex(cal).ffill() if os.path.exists(FAST_PQ) else pd.Series(0.0, index=cal)

    return dict(
        cal=cal, tracks=tracks, mdf=mdf, piv_sig=piv_sig.reindex(cal), sig_ret=sig_ret,
        hyb_ret=hyb_ret, hyb_gap=hyb_gap, cash_r=cash_r, b_nav=b_nav, hs_ser=hs_ser,
        fast=fast, sig_sub_clean=sig_score, rs120=rs120, rs20=rs20,
        etf_of=dict(zip(mdf.track, mdf.etf_code)), name_of=dict(zip(mdf.track, mdf.etf_name)),
        mkt_of=dict(zip(mdf.track, mdf.market)), short_etf=SHORT_ETF,
    )


def load_fed_signal(cal):
    if not os.path.exists(FOMC_CSV):
        return None
    ev = pd.read_csv(FOMC_CSV)
    ev["date"] = pd.to_datetime(ev["date"])
    ev = ev.sort_values("date").set_index("date")
    ev["s1_calc"] = (pd.to_numeric(ev["cut_y1_bp"], errors="coerce") >= 50) & (pd.to_numeric(ev["stmt_sc"], errors="coerce") > -3)
    sh = ev.copy()
    sh.index = sh.index + pd.Timedelta(days=1)
    idx = sh.index.union(cal)
    s1_ser = sh["s1_calc"].astype(float).reindex(idx).sort_index().ffill().reindex(cal).fillna(0.0).astype(bool)
    cut_ser = pd.to_numeric(sh["cut_y1_bp"], errors="coerce").reindex(idx).sort_index().ffill().reindex(cal)
    return dict(ev=ev, s1_daily=s1_ser, cut_y1_daily=cut_ser)


def load_bond_series(cal):
    """读取 10 年国债ETF（511260）日收益、开盘跳空与收盘价序列（自动增量缓存已含该基金）。"""
    frames = []
    if os.path.exists(ETF_PQ):
        e = pd.read_parquet(ETF_PQ)
        e = e[e["etf_code"] == BOND_ETF_CODE]
        if len(e):
            frames.append(e[["date", "close", "ret", "gap"]])
    base = pd.read_csv(ETF_DAILY_CSV, usecols=["ts_code", "trade_date", "close", "pre_close", "open"])
    base = base[base["ts_code"] == BOND_ETF_CODE].copy()
    if len(base):
        base["date"] = pd.to_datetime(base["trade_date"].astype(str), format="%Y%m%d")
        for c in ("close", "pre_close", "open"):
            base[c] = base[c].astype(float)
        base["ret"] = base["close"] / base["pre_close"] - 1.0
        base["gap"] = base["open"] / base["pre_close"] - 1.0
        frames.append(base[["date", "close", "ret", "gap"]])
    df = pd.concat(frames, ignore_index=True).drop_duplicates("date", keep="last").sort_values("date").set_index("date")
    return df["ret"].reindex(cal), df["gap"].reindex(cal), df["close"].reindex(cal)
