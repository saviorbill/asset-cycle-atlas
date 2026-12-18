# -*- coding: utf-8 -*-
"""通用 ETF/LOF 四维筛选器：规模适中 + 综合费率最低 + 跟踪误差较低 + 溢价率最低。

规则（适用于同类跟踪同一指数的 ETF/LOF）：
  1. 规模适中：20亿 ≤ 最新规模 ≤ 300亿（避免迷你基清盘风险与超大额申赎受限），上市满 120 日；
  2. 流动性：近 20 日日均成交额 ≥ 0.3 亿元；
  3. 费率门槛：管理+托管综合费率 ≤ 同类最低费率 + 0.20%（且 ≤ 1.0%）；
  4. 跟踪误差：近 60 日复权净值收益相对同类中位数收益的年化偏离度（剔除跟踪异常者）；
  5. 溢价率：近 20 日「收盘价 / 单位净值 − 1」均值（QDII 额度紧张时尤其关键）；
  6. 综合得分 = 40%×费率得分 + 30%×低溢价得分 + 30%×低跟踪误差得分（同类内分位，越高越优）。

结果缓存：应用数据/cache/etf_selections.json
"""
import glob
import json
import os
import sys
import time

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR, CACHE_DIR  # noqa: E402
import update_tushare as ut  # noqa: E402

OUT = os.path.join(CACHE_DIR, "etf_selections.json")

CATEGORIES = {
    "纳指ETF": dict(pattern=r"纳斯达克100|纳指100", exclude=r"联接|科技|生物|行业|期货", min_aum=30.0, max_aum=250.0, fallback="513100.SH"),
    "国债ETF": dict(pattern=r"国债ETF|10年期国债|30年国债", exclude=r"联接|可转债|信用|短融|国开|政金", min_aum=10.0, max_aum=300.0, fallback="511260.SH"),
    "黄金ETF": dict(pattern=r"黄金ETF", exclude=r"联接|黄金股|上海金|期货", min_aum=10.0, max_aum=400.0, fallback="518880.SH"),
    "短融ETF": dict(pattern=r"短融ETF|短融.*ETF", exclude=r"联接", min_aum=10.0, max_aum=1500.0, fallback="511360.SH"),
}


def load_env():
    fp = os.path.expanduser("~/.ashare_env")
    if os.path.exists(fp):
        for line in open(fp, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ[k.strip()] = v.strip().strip('"').strip("'")


def get_pro():
    load_env()
    pro = ut.get_pro()
    pro._DataApi__http_url = os.environ["TUSHARE_API_URL"]
    return pro


def latest_shares():
    out = {}
    for fp in sorted(glob.glob(os.path.join(DATA_DIR, "ml_data", "fund_share", "*.parquet"))):
        df = pd.read_parquet(fp)
        for _, r in df.iterrows():
            out[r["ts_code"]] = float(r["fd_share"])
    return out


def screen_category(cat, pro, shares, min_list_days=120):
    cfg = CATEGORIES[cat]
    eb = pd.read_csv(os.path.join(DATA_DIR, "etf_basic.csv"))
    m = (eb["name"].str.contains(cfg["pattern"], na=False, regex=True)
         & ~eb["name"].str.contains(cfg["exclude"], na=False, regex=True)
         & eb["list_date"].notna())
    eb = eb[m].copy()
    eb["fee"] = pd.to_numeric(eb["m_fee"], errors="coerce").fillna(0.8) + pd.to_numeric(eb["c_fee"], errors="coerce").fillna(0.2)
    cutoff = (pd.Timestamp.today() - pd.Timedelta(days=min_list_days * 1.5)).strftime("%Y%m%d")
    eb = eb[eb["list_date"].astype(int) <= int(cutoff)]
    start = (pd.Timestamp.today() - pd.Timedelta(days=100)).strftime("%Y%m%d")

    rows = []
    nav_rets = {}
    for _, c in eb.iterrows():
        code = c["ts_code"]
        try:
            fd = ut.call(pro, "fund_daily", ts_code=code, start_date=start)
            nv = ut.call(pro, "fund_nav", ts_code=code, start_date=start)
            if fd is None or nv is None or len(fd) < 10 or len(nv) < 10:
                continue
            fd["trade_date"] = fd["trade_date"].astype(str)
            nv["nav_date"] = nv["nav_date"].astype(str)
            nv = nv.sort_values("nav_date").drop_duplicates("nav_date", keep="last")
            nav_last = float(nv["unit_nav"].iloc[-1])
            aum = round(shares.get(code, 0.0) * nav_last / 1e4, 1)
            amt20 = float(fd.sort_values("trade_date")["amount"].iloc[-20:].median() / 100000.0)

            m = fd.merge(nv[["nav_date", "unit_nav"]], left_on="trade_date", right_on="nav_date").dropna(subset=["close", "unit_nav"])
            m = m[m["unit_nav"] > 0].sort_values("trade_date")
            if len(m) < 10:
                continue
            prem20 = float((m["close"].iloc[-20:] / m["unit_nav"].iloc[-20:] - 1).mean() * 100)
            prem_last = float((m["close"].iloc[-1] / m["unit_nav"].iloc[-1] - 1) * 100)

            adj = nv.set_index("nav_date")["adj_nav"].astype(float)
            r_adj = adj.pct_change(fill_method=None).dropna()
            nav_rets[code] = r_adj.iloc[-60:]
            rows.append(dict(cat=cat, code=code, name=c["name"], fee=round(float(c["fee"]), 2),
                             aum=aum, prem20=round(prem20, 2), prem_last=round(prem_last, 2),
                             amt20=round(amt20, 2), asof=str(m["trade_date"].iloc[-1])))
        except Exception as e:
            print("  [%s] %s 跳过：%s" % (cat, code, str(e)[:60]))

    if not rows:
        return dict(cat=cat, code=cfg["fallback"], name="默认", reason="无可用数据，回退默认", candidates=[])
    df = pd.DataFrame(rows)
    med_ret = pd.DataFrame(nav_rets).median(axis=1)
    df["te60"] = [round(float((nav_rets[c] - med_ret).std() * np.sqrt(252) * 100), 3) if c in nav_rets and len(nav_rets[c]) >= 20 else np.nan for c in df["code"]]

    ok = df[(df["aum"] >= cfg["min_aum"]) & (df["aum"] <= cfg["max_aum"]) & (df["amt20"] >= 0.3)].copy()
    if not len(ok):
        ok = df.copy()
    min_fee = ok["fee"].min()
    ok = ok[ok["fee"] <= min_fee + 0.20]
    te_med = ok["te60"].median()
    ok = ok[ok["te60"].isna() | (ok["te60"] <= te_med + 0.5)].copy()

    # 同类内分位打分：费率 40% + 低溢价 30% + 低跟踪误差 30%
    ok["s_fee"] = (1 - ok["fee"].rank(pct=True)) * 100
    ok["s_prem"] = (1 - ok["prem20"].rank(pct=True)) * 100
    ok["s_te"] = (1 - ok["te60"].fillna(ok["te60"].median()).rank(pct=True)) * 100
    ok["score"] = (0.40 * ok["s_fee"] + 0.30 * ok["s_prem"] + 0.30 * ok["s_te"]).round(1)
    ok = ok.sort_values(["score", "prem20"], ascending=[False, True])

    best = ok.iloc[0].to_dict()
    cands = ok.to_dict("records")
    return dict(cat=cat, code=best["code"], name=best["name"], score=best["score"],
                fee=best["fee"], aum=best["aum"], prem20=best["prem20"], te60=best["te60"],
                fallback=cfg["fallback"], candidates=cands)


def select_all(cats=None, force=False):
    cached = json.load(open(OUT, encoding="utf-8")) if os.path.exists(OUT) else {}
    today = pd.Timestamp.today().strftime("%Y-%m-%d")
    if not force and cached.get("date") == today and cached.get("picks"):
        return cached
    pro = get_pro()
    shares = latest_shares()
    picks = dict(cached.get("picks", {}))
    for cat in (cats or list(CATEGORIES.keys())):
        res = screen_category(cat, pro, shares)
        res["date"] = today
        picks[cat] = res
        print("[%s] 选中 %s %s ｜ 综合分 %s ｜ 费率 %.2f%% ｜ 规模 %s 亿 ｜ 20日溢价 %+.2f%% ｜ 60日跟踪误差 %s%%" % (
            cat, res["code"], res["name"], res.get("score"), res.get("fee", 0), res.get("aum"),
            res.get("prem20", 0), res.get("te60")))
        for r in res.get("candidates", [])[:5]:
            print("    %-10s 得分%5.1f 费率%.2f%% 规模%6.1f亿 溢价%+6.2f%% 跟踪误差%.3f%% 日均额%.2f亿" % (
                r["code"], r["score"], r["fee"], r["aum"], r["prem20"], r["te60"] or 0, r["amt20"]))
    cache_selected_daily(pro, picks)
    payload = dict(date=today, picks=picks,
                   codes={cat: p["code"] for cat, p in picks.items() if p.get("code")})
    json.dump(payload, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return payload


def cache_selected_daily(pro, picks):
    """把入选 ETF（与回退默认不同者）的全历史日线缓存到 selected_etf_daily.parquet。"""
    alt_fp = os.path.join(DATA_DIR, "alt_etf_daily.csv")
    existing = set(pd.read_csv(alt_fp, usecols=["ts_code"])["ts_code"].unique()) if os.path.exists(alt_fp) else set()
    frames = []
    old = None
    pq_fp = os.path.join(CACHE_DIR, "selected_etf_daily.parquet")
    if os.path.exists(pq_fp):
        old = pd.read_parquet(pq_fp)
        frames.append(old)
    for cat, p in picks.items():
        code = p.get("code")
        fb = CATEGORIES[cat]["fallback"]
        if not code or code == fb:
            continue
        start = "20150101"
        if old is not None:
            sub_old = old[old["ts_code"] == code]
            if len(sub_old):
                last_d = str(sub_old["trade_date"].max())
                start = (pd.Timestamp(last_d) + pd.Timedelta(days=1)).strftime("%Y%m%d")
        df = ut.call(pro, "fund_daily", ts_code=code, start_date=start)
        if df is not None and len(df):
            df = df[["ts_code", "trade_date", "open", "close", "pct_chg", "amount"]].copy()
            df["trade_date"] = df["trade_date"].astype(str)
            frames.append(df)
            print("[缓存] %s %s 新增日线 %d 条" % (cat, code, len(df)))
    if frames:
        all_df = pd.concat(frames, ignore_index=True).drop_duplicates(["ts_code", "trade_date"], keep="last")
        all_df.to_parquet(pq_fp, index=False)


def get_etf_meta():
    """返回 {类别: {code, name, fee, aum, prem20, te60}}，供前端与报告展示。"""
    if os.path.exists(OUT):
        try:
            d = json.load(open(OUT, encoding="utf-8"))
            return {cat: {k: p.get(k) for k in ("code", "name", "fee", "aum", "prem20", "te60")}
                    for cat, p in d.get("picks", {}).items() if p.get("code")}
        except Exception:
            pass
    return {}


def get_etf_code(cat):
    """供 build_alloc / build_paper 读取当前选中的 ETF 代码（无缓存时回退默认）。"""
    if os.path.exists(OUT):
        try:
            d = json.load(open(OUT, encoding="utf-8"))
            p = d.get("picks", {}).get(cat, {})
            if p.get("code"):
                return p["code"]
        except Exception:
            pass
    return CATEGORIES.get(cat, {}).get("fallback")


if __name__ == "__main__":
    cats = sys.argv[1:] or ["纳指ETF"]
    select_all(cats, force=True)
