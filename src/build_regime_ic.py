# -*- coding: utf-8 -*-
"""分状态 IC 检验 → web/regime_ic.js

把历史按「上涨 / 下跌 / 震荡 / 高波动」四种状态切分，统计每个指标在每种状态下
与未来 4 周 / 13 周收益的秩相关（IC），回答「指标在哪种状态下有效」。
"""
import glob
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, CACHE_DIR, DATA_DIR, EVENTS_CSV, APP_DATA  # noqa: E402
import fred  # noqa: E402

OUT = os.path.join(ROOT, "web", "regime_ic.js")
INDICES = ["沪深300", "中证500", "中证1000", "中证2000", "创业板指", "科创50"]
ETF_PAT = {
    "沪深300": "^沪深300指数", "中证500": "^中证500指数", "中证1000": "^中证1000指数",
    "中证2000": "^中证2000指数", "创业板指": "^创业板指数", "科创50": "^上证科创板50成份指数",
}
VAL_CODE = {"沪深300": "000300.SH", "中证500": "000905.SH", "中证1000": "000852.SH",
            "中证2000": "932000.CSI", "创业板指": "399006.SZ", "科创50": "000688.SH"}
EVENT_DIR = {"资金面": 1.0, "国家队": 1.0, "高层定调": 1.0, "里程碑": 1.0,
             "制度": 0.6, "监管表态": 0.3, "执法": -1.0}
LABELS = {
    "mom13": "13 周动量", "ma52": "价格/52 周均线", "vol13": "13 周波动", "dd156": "距 3 年高点",
    "amt4": "ETF 成交额 4 周/52 周", "up20": "20 日上涨占比", "rev5": "5 日反转",
    "share4": "ETF 份额 4 周变化", "share13": "ETF 份额 13 周变化",
    "pol_f": "政策事件（快）", "pol_s": "政策事件（慢）",
    "glb_f": "全球风险因子", "glb_s": "海外中期因子",
    "pe_f": "指数 PE", "pe_s": "指数 PE（慢）", "pb_s": "指数 PB（慢）", "val10": "价格 10 年分位",
    "mkt_lowprice": "低价股占比", "mkt_conc_chg": "成交集中度变化", "mkt_amount_chg": "成交额/市值变化",
}
STATES = ["上涨", "下跌", "震荡", "高波动"]


def to_weekly(x, wd):
    s = x[~x.index.duplicated()].sort_index()
    return s.reindex(s.index.union(wd)).ffill().reindex(wd)


def zp(s, win=156):
    return (s.rolling(win, min_periods=max(26, win // 4)).rank(pct=True) - 0.5) * 2


def main():
    m = pd.read_parquet(os.path.join(CACHE_DIR, "market_daily.parquet"),
                        columns=["date", "total_mv", "amount", "concentration_top5"])
    m["date"] = pd.to_datetime(m["date"])
    wd = pd.Series(1, index=m["date"]).resample("W-FRI").last().index
    wd = wd[wd >= "2005-01-01"]
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    px = px[px > 0]
    mw = m.set_index("date").resample("W-FRI").last().reindex(wd)
    conc_chg = mw["concentration_top5"] - mw["concentration_top5"].shift(4)
    am_ratio = mw["amount"] / (mw["total_mv"] * 1e4)
    amount_chg = am_ratio / am_ratio.shift(4) - 1

    lowp = None
    _lp = os.path.join(CACHE_DIR, "market_lowprice.csv")
    if os.path.exists(_lp):
        lowp = to_weekly(pd.read_csv(_lp, parse_dates=["date"]).set_index("date")["lowp"], wd)

    ev = pd.read_csv(EVENTS_CSV, parse_dates=["date"])
    ev["dir"] = ev["type"].map(EVENT_DIR).fillna(0.0)
    daily = ev.groupby("date")["dir"].sum().reindex(ev.groupby("date")["dir"].sum().index.union(wd)).fillna(0.0).reindex(wd).fillna(0.0)
    pol_f = daily.ewm(halflife=8).mean()
    pol_s = daily.ewm(halflife=26).mean()

    fr = {}
    for sid in ["DFII10", "DTWEXBGS", "VIXCLS", "BAMLH0A0HYM2", "FEDFUNDS", "INDPRO", "PCOPPUSDM"]:
        rows = fred.series(sid)
        if rows:
            s = pd.Series({pd.Timestamp(d): (np.nan if v == "." else float(v)) for d, v in rows.items()}).sort_index()
            fr[sid] = to_weekly(s, wd)
    risk_parts = []
    if "DFII10" in fr: risk_parts.append(zp(fr["DFII10"] - fr["DFII10"].shift(4)))
    if "DTWEXBGS" in fr: risk_parts.append(zp(fr["DTWEXBGS"] - fr["DTWEXBGS"].shift(4)))
    if "VIXCLS" in fr: risk_parts.append(zp(fr["VIXCLS"]))
    if "BAMLH0A0HYM2" in fr: risk_parts.append(zp(fr["BAMLH0A0HYM2"] - fr["BAMLH0A0HYM2"].shift(4)))
    risk = pd.concat(risk_parts, axis=1).mean(axis=1, skipna=True) if risk_parts else None

    val = None
    vp = os.path.join(APP_DATA, "index_val.csv")
    if os.path.exists(vp):
        val = pd.read_csv(vp, parse_dates=["trade_date"])

    out = {}
    for name in INDICES:
        if name not in px.columns:
            continue
        s = px[name].astype(float).resample("W-FRI").last().reindex(wd).ffill()
        ret = s.pct_change()
        vol = ret.rolling(13).std() * np.sqrt(52)
        volp = vol.rolling(156, min_periods=52).rank(pct=True)
        r13 = s / s.shift(13) - 1
        state = pd.Series(index=wd, dtype=object)
        state[(volp > 0.8)] = "高波动"
        state[(volp <= 0.8) & (r13 > 0.03)] = "上涨"
        state[(volp <= 0.8) & (r13 < -0.03)] = "下跌"
        state[(volp <= 0.8) & (r13.abs() <= 0.03)] = "震荡"

        feats = [("mom13", s / s.shift(13) - 1), ("ma52", s / s.rolling(52).mean() - 1),
                 ("vol13", vol), ("dd156", s / s.rolling(156).max() - 1)]
        if lowp is not None: feats.append(("mkt_lowprice", lowp))
        feats += [("mkt_conc_chg", conc_chg), ("mkt_amount_chg", amount_chg)]
        feats += [("pol_f", pol_f), ("glb_f", risk)]
        pe = pb = None
        if val is not None:
            sub = val[val.ts_code == VAL_CODE.get(name)]
            if len(sub) > 250:
                sub = sub.sort_values("trade_date").set_index("trade_date")
                pe = to_weekly(pd.to_numeric(sub["pe"], errors="coerce"), wd)
                pb = to_weekly(pd.to_numeric(sub["pb"], errors="coerce"), wd)
        if pe is not None:
            feats.append(("pe_f", pe))
        f4 = s.shift(-4) / s - 1
        rows = []
        for iid, ser in feats:
            z = zp(ser)
            row = dict(id=iid, name=LABELS.get(iid, iid), st={})
            for st in STATES:
                mask = (state == st)
                df = pd.concat([z[mask], f4[mask]], axis=1).dropna()
                df.columns = ["z", "f"]
                if len(df) >= 30:
                    ic = df["z"].corr(df["f"], method="spearman")
                    row["st"][st] = dict(ic=round(float(ic), 3), n=int(len(df)))
                else:
                    row["st"][st] = dict(ic=None, n=int(len(df)))
            valid = [st for st in STATES if row["st"][st]["ic"] is not None and abs(row["st"][st]["ic"]) >= 0.05 and row["st"][st]["n"] >= 30]
            row["valid"] = valid
            rows.append(row)
        out[name] = rows

    payload = dict(asof=m["date"].max().strftime("%Y-%m-%d"), states=STATES,
                   indices=out,
                   method="按 13 周收益 ±3% 与波动分位 80% 划分上涨/下跌/震荡/高波动；IC 为指标与未来 4 周收益的秩相关；样本 <30 不计算。")
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("/* generated by src/build_regime_ic.py */\n")
        f.write("window.WAW.regimeIC=")
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")
    print("分状态 IC：%d 个指数 → %s（%.0f KB）" % (len(out), OUT, os.path.getsize(OUT) / 1024))
    for iid in ["mom13", "mkt_conc_chg", "mkt_lowprice", "pe_f"]:
        line = iid + "："
        for st in STATES:
            r = next((x for x in out.get("沪深300", []) if x["id"] == iid), None)
            if r:
                v = r["st"][st]["ic"]
                line += "%s %s  " % (st, "—" if v is None else ("%+.2f" % v))
        print("  " + line)


if __name__ == "__main__":
    main()
