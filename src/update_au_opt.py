# -*- coding: utf-8 -*-
"""沪金 AU 期权与标的期货主力数据增量更新 → DATA_DIR/ml_data/opt_cmdty_au/（独立目录，不混入金融期权 PCR 库）

每周六随 update_tushare.py all 自动调用；也可手动运行：
    /usr/bin/python3 src/update_au_opt.py
"""
import os
import re
import sys
import time
import glob

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR, CMDTY_DIR  # noqa: E402

OUT_DIR = os.path.join(DATA_DIR, "ml_data", "opt_cmdty_au")
BASIC_FP = os.path.join(OUT_DIR, "au_basic.parquet")
FUT_FP = os.path.join(OUT_DIR, "au_fut_daily.parquet")
MAP_FP = os.path.join(OUT_DIR, "au_fut_mapping.parquet")
CODE_RE = re.compile(r"^AU(\d{3,4})-?([CP])-?(\d+(?:\.\d+)?)\.")


def _safe_call(ut, pro, api_name, tag, retries=2, gap=3.5, **params):
    """直连 HTTP 请求（硬超时 60s），失败后长冷却再重试，禁止 ut.call 超时线程叠加导致网关拥塞。"""
    import requests
    url = ut.API_URL
    token = os.environ.get("TUSHARE_TOKEN", "").strip()
    fields = ""
    for att in range(retries):
        time.sleep(gap)
        try:
            r = requests.post(url, json={"api_name": api_name, "token": token, "params": params, "fields": fields}, timeout=60)
            j = r.json()
            if isinstance(j, dict) and j.get("code") == 0 and j.get("data"):
                return pd.DataFrame(j["data"]["items"], columns=j["data"]["fields"])
            print("[au_opt] %s 返回非零 code=%s" % (tag, j.get("code") if isinstance(j, dict) else "?"), flush=True)
        except Exception as exc:
            print("[au_opt] %s 第%d次异常: %s" % (tag, att + 1, str(exc)[:60]), flush=True)
        time.sleep(75)
    print("[au_opt] %s 拉取失败，保留本地已有数据" % tag, flush=True)
    return None


def _ym4_from_code(ts):
    m = CODE_RE.match(str(ts))
    if not m:
        return None
    ym, cp, k = m.groups()
    ym4 = ym if len(ym) == 4 else ("2" + ym)
    return ym4, cp, float(k)


def seed_local():
    """首次初始化：从本地已落地的 fut_cmdty 与商品期权日线拷入 AU 种子，避免重拉三年行情。"""
    os.makedirs(OUT_DIR, exist_ok=True)
    if not os.path.exists(MAP_FP):
        mp = pd.read_parquet(os.path.join(CMDTY_DIR, "fut_cmdty", "map_AU.SHF.parquet"))
        mp.to_parquet(MAP_FP, index=False)
    if not os.path.exists(FUT_FP):
        mp = pd.read_parquet(MAP_FP)
        futs = sorted(mp.mapping_ts_code.unique())
        frames = []
        for ft in futs:
            bp = os.path.join(CMDTY_DIR, "fut_cmdty", "bar_%s.parquet" % ft)
            if os.path.exists(bp):
                b = pd.read_parquet(bp, columns=["ts_code", "trade_date", "close", "settle"])
                frames.append(b)
        if frames:
            f = pd.concat(frames, ignore_index=True).drop_duplicates(["ts_code", "trade_date"])
            f["trade_date"] = f.trade_date.astype(str)
            f.to_parquet(FUT_FP, index=False)
    opt_files = sorted(glob.glob(os.path.join(OUT_DIR, "au_opt_*.parquet")))
    if not opt_files:
        raw_fp = "/tmp/opt_lottery/raw_local9.parquet"
        src_frames = []
        if os.path.exists(raw_fp):
            r = pd.read_parquet(raw_fp, columns=["ts_code", "trade_date", "open", "close", "settle", "vol"])
            src_frames.append(r[r.ts_code.astype(str).str.startswith("AU")])
        else:
            for fp in sorted(glob.glob(os.path.join(CMDTY_DIR, "opt_cmdty", "opt_*.parquet"))):
                d = pd.read_parquet(fp, columns=["ts_code", "trade_date", "open", "close", "settle", "vol"])
                src_frames.append(d[d.ts_code.astype(str).str.startswith("AU")])
        for fp in sorted(glob.glob("/tmp/lottery3/shfe_opt/opt_*.parquet")):
            d = pd.read_parquet(fp, columns=["ts_code", "trade_date", "open", "close", "settle", "vol"])
            src_frames.append(d[d.ts_code.astype(str).str.startswith("AU")])
        if src_frames:
            big = pd.concat(src_frames, ignore_index=True).drop_duplicates(["ts_code", "trade_date"])
            big["trade_date"] = big.trade_date.astype(str)
            big["year"] = big.trade_date.str[:4]
            for y, g in big.groupby("year"):
                g.drop(columns=["year"]).to_parquet(os.path.join(OUT_DIR, "au_opt_%s.parquet" % y), index=False)


def ensure_basic_from_bars():
    """由行情推断已摘牌合约到期日（最后出现交易日）；存续合约由 opt_basic 官方补全。"""
    parts = [pd.read_parquet(f, columns=["ts_code", "trade_date"]) for f in sorted(glob.glob(os.path.join(OUT_DIR, "au_opt_*.parquet")))]
    d = pd.concat(parts, ignore_index=True)
    d["trade_date"] = d.trade_date.astype(str)
    last_map = d.groupby("ts_code")["trade_date"].max().to_dict()
    max_d = max(last_map.values())
    rows = []
    for ts, ld in last_map.items():
        p = _ym4_from_code(ts)
        if not p:
            continue
        rows.append(dict(ts_code=ts, call_put=p[1], exercise_price=p[2], last_seen=ld))
    b_new = pd.DataFrame(rows)
    old = pd.read_parquet(BASIC_FP) if os.path.exists(BASIC_FP) else pd.DataFrame(columns=b_new.columns)
    b = b_new.merge(old[["ts_code", "maturity_date", "list_date"]], on="ts_code", how="left") if len(old) else b_new.assign(maturity_date=None, list_date=None)
    # 已确定早于最新交易日 10 天以上摘牌的，last_seen 即真实到期日
    cut_d = (pd.Timestamp(str(max_d)) - pd.Timedelta(days=10)).strftime("%Y%m%d")
    need_fill = []
    mats, ldates = [], []
    for r in b.itertuples():
        md = r.maturity_date if isinstance(r.maturity_date, str) and len(r.maturity_date) == 8 else None
        ld = r.list_date if isinstance(r.list_date, str) else None
        if md is None:
            if r.last_seen < cut_d:
                md = r.last_seen
            else:
                need_fill.append(r.ts_code)
        mats.append(md)
        ldates.append(ld)
    b["maturity_date"] = mats
    b["list_date"] = ldates
    b["opt_multiplier"] = 1000.0
    return b, need_fill


def run(pro=None):
    import update_tushare as ut
    if pro is None:
        pro = ut.get_pro()
    os.makedirs(OUT_DIR, exist_ok=True)
    seed_local()
    today = pd.Timestamp.now().strftime("%Y%m%d")

    # 1. 主力映射增量
    try:
        mp = pd.read_parquet(MAP_FP)
        mp["trade_date"] = mp.trade_date.astype(str)
        last_d = mp.trade_date.max()
        start_d = (pd.Timestamp(last_d) - pd.Timedelta(days=10)).strftime("%Y%m%d")
        inc = _safe_call(ut, pro, "fut_mapping", "fut_mapping", start_date=start_d, end_date=today, ts_code="AU.SHF")
        if inc is not None and len(inc):
            inc["trade_date"] = inc.trade_date.astype(str)
            mp = pd.concat([mp, inc], ignore_index=True).drop_duplicates(["ts_code", "trade_date"], keep="last").sort_values("trade_date")
            mp.to_parquet(MAP_FP, index=False)
    except Exception as e:
        print("[au_opt] 主力映射更新跳过: %s" % str(e)[:80], flush=True)
        mp = pd.read_parquet(MAP_FP)

    # 2. 期货合约日线增量（只处理 2023 年以来当过主力且未更新到最新的合约）
    try:
        fut = pd.read_parquet(FUT_FP)
        fut["trade_date"] = fut.trade_date.astype(str)
        fmax = fut.groupby("ts_code")["trade_date"].max().to_dict()
        mp["trade_date"] = mp.trade_date.astype(str)
        # 期货合约集合 = 主力映射合约 ∪ 已上市期权合约对应标的月份期货（必须包含非主力月，否则期权链标的价缺失）
        opt_futs = set()
        for of in glob.glob(os.path.join(OUT_DIR, "au_opt_*.parquet")):
            odf = pd.read_parquet(of, columns=["ts_code"])
            for t in odf.ts_code.astype(str).unique():
                if t.startswith("AU") and len(t) >= 8:
                    ym4 = t[2:6]
                    if ym4.isdigit():
                        opt_futs.add("AU" + ym4 + ".SHF")
        use_codes = sorted(set(mp[mp.trade_date >= "20230101"].mapping_ts_code.unique()) | opt_futs)
        todo = []
        for ft in use_codes:
            ld = fmax.get(ft)
            sd = (pd.Timestamp(ld) - pd.Timedelta(days=5)).strftime("%Y%m%d") if ld else "20220101"
            if ld is None or ld < today:
                todo.append((ft, sd))
        frames = []
        for ft, sd in todo:
            # 注意：本网关 fut_daily 传 start_date/end_date 会返回空，统一只传 ts_code 拉全历史后本地合并去重
            df = _safe_call(ut, pro, "fut_daily", ft, retries=2, ts_code=ft)
            if df is not None and len(df):
                df["trade_date"] = df.trade_date.astype(str)
                df = df[(df.trade_date >= "20220101") & (df.trade_date <= today)]
                if len(df):
                    frames.append(df[["ts_code", "trade_date", "close", "settle"]])
        if frames:
            add = pd.concat(frames, ignore_index=True)
            add["trade_date"] = add.trade_date.astype(str)
            fut = pd.concat([fut, add], ignore_index=True).drop_duplicates(["ts_code", "trade_date"], keep="last").sort_values(["ts_code", "trade_date"])
            tmp = FUT_FP + ".tmp"
            fut.to_parquet(tmp, index=False)
            os.replace(tmp, FUT_FP)
    except Exception as e:
        print("[au_opt] 期货日线更新跳过: %s" % str(e)[:80], flush=True)

    # 3. 期权日线按交易日增量
    try:
        trade_days = sorted(d for d in mp.trade_date.astype(str).unique() if "20230101" <= d <= today)
        exist_max = "20230101"
        for f in sorted(glob.glob(os.path.join(OUT_DIR, "au_opt_*.parquet"))):
            d = pd.read_parquet(f, columns=["trade_date"])
            if len(d):
                exist_max = max(exist_max, str(d.trade_date.max()))
        missing = [d for d in trade_days if d > exist_max]
        if missing:
            print("[au_opt] 期权日线补 %d 个交易日：%s ~ %s" % (len(missing), missing[0], missing[-1]), flush=True)
        new_by_year = {}
        for dstr in missing:
            df = _safe_call(ut, pro, "opt_daily", dstr, retries=3, gap=3.0, trade_date=dstr, exchange="SHFE")
            if df is None or not len(df):
                continue
            df = df[df.ts_code.astype(str).str.startswith("AU")].copy()
            if not len(df):
                continue
            df["trade_date"] = df.trade_date.astype(str)
            keep = [c for c in ("ts_code", "trade_date", "open", "close", "settle", "vol") if c in df.columns]
            df = df[keep]
            new_by_year.setdefault(dstr[:4], []).append(df)
        for y, frames in new_by_year.items():
            fp = os.path.join(OUT_DIR, "au_opt_%s.parquet" % y)
            old = pd.read_parquet(fp) if os.path.exists(fp) else None
            add = pd.concat(frames, ignore_index=True)
            out = add if old is None else pd.concat([old, add], ignore_index=True)
            out = out.drop_duplicates(["ts_code", "trade_date"], keep="last").sort_values(["trade_date", "ts_code"])
            tmp = fp + ".tmp"
            out.to_parquet(tmp, index=False)
            os.replace(tmp, fp)
    except Exception as e:
        print("[au_opt] 期权日线更新跳过: %s" % str(e)[:80], flush=True)

    # 4. 合约主表补全（存续未到期系列用官方 opt_basic 补真实到期日）
    b, need_fill = ensure_basic_from_bars()
    if need_fill:
        series_need = sorted(set("OP" + ts.split(".")[0][:6] + ".SHF" for ts in need_fill))
        fmap = {}
        for oc in series_need:
            df = _safe_call(ut, pro, "opt_basic", "basic_" + oc, retries=2, gap=3.0, opt_code=oc)
            if df is not None and len(df) and "maturity_date" in df.columns:
                for r in df.itertuples():
                    fmap[r.ts_code] = (str(r.maturity_date), str(r.list_date) if hasattr(r, "list_date") and pd.notna(r.list_date) else None)
        md_list, ld_list = [], []
        for r in b.itertuples():
            md, ld = r.maturity_date, r.list_date
            if r.ts_code in fmap:
                md = fmap[r.ts_code][0]
                ld = ld or fmap[r.ts_code][1]
            md_list.append(md)
            ld_list.append(ld)
        b["maturity_date"] = md_list
        b["list_date"] = ld_list
    b = b.dropna(subset=["maturity_date"]).copy()
    b["maturity_date"] = b.maturity_date.astype(str)
    b["opt_multiplier"] = 1000.0
    b = b[["ts_code", "call_put", "exercise_price", "maturity_date", "list_date", "opt_multiplier"]]
    b.to_parquet(BASIC_FP, index=False)
    print("[au_opt] 更新完成：合约主表 %d 条，最后行情日 %s" % (len(b), max(pd.read_parquet(f, columns=['trade_date']).trade_date.astype(str).max() for f in glob.glob(os.path.join(OUT_DIR, 'au_opt_*.parquet')))), flush=True)


if __name__ == "__main__":
    run()
