# -*- coding: utf-8 -*-
"""P0 · point-in-time 周频因子面板 → 应用数据/cache/factor_panel.parquet

纪律（借 Aier-2025/index-timing-research 协议）：
- 周频信号在周五收盘后生成，下一交易日执行；
- T 日盘后发布的字段（两融、期指、期权、ETF 份额、指数估值、涨跌停）统一 shift(1 个交易日)
  再重采样到周五，保证周五收盘时只用得到周四及以前的盘后数据；
- 价格、政策事件 T0 可用，不 shift；
- 每个因子在 FACTOR_META 登记来源、滞后、方向假设；方向只作先验记录，最终以训练窗口 IC 定。

输出：
  cache/factor_panel.parquet   index=周五日期，columns=因子
  docs/因子面板-数据字典.md
"""
import glob
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, CACHE_DIR, DATA_DIR, EVENTS_CSV, APP_DATA, MARGIN_CSV, LIMIT_DAILY_CSV  # noqa: E402
import fred  # noqa: E402

OUT = os.path.join(CACHE_DIR, "factor_panel.parquet")
DICT_OUT = os.path.join(ROOT, "docs", "因子面板-数据字典.md")

INDICES = ["沪深300", "上证50", "创业板指", "科创50", "中证500", "中证1000", "中证2000"]
VAL_CODE = {"沪深300": "000300.SH", "上证50": "000016.SH", "中证500": "000905.SH",
            "中证1000": "000852.SH", "创业板指": "399006.SZ", "科创50": "000688.SH"}
ETF_PAT = {"沪深300": "^沪深300指数", "中证500": "^中证500指数", "中证1000": "^中证1000指数",
           "中证2000": "^中证2000指数", "创业板指": "^创业板指数", "科创50": "^上证科创板50成份指数"}
EVENT_DIR = {"资金面": 1.0, "国家队": 1.0, "高层定调": 1.0, "里程碑": 1.0,
             "制度": 0.6, "监管表态": 0.3, "执法": -1.0}

# 因子登记：cn 中文名 / src 数据来源 / lag 可得滞后 / prior 方向先验（+ 越高越看多）
FACTOR_META = {
    # —— 市场级 · 预期类（盘后数据，T+1）——
    "marg_bal_chg4":  dict(cn="融资余额 4 周变化率", src="margin_full.rzye", lag="T+1", prior="+"),
    "marg_buy_ratio4": dict(cn="融资买入/全A成交额（4 周均）", src="margin_full.rzmre / market_daily.amount", lag="T+1", prior="+"),
    "pcr_vol4":       dict(cn="期权成交量 PCR（4 周均）", src="opt_daily+opt_basic", lag="T+1", prior="-"),
    "pcr_oi":         dict(cn="期权持仓量 PCR", src="opt_daily+opt_basic", lag="T+1", prior="-"),
    "mf_main":        dict(cn="主力资金净流入（20 日日均−120 日日均，市值标准化）", src="alt_moneyflow_tushare", lag="T+1", prior="+"),
    "m1m2_gap_chg":   dict(cn="M1−M2 剪刀差 12 个月变化", src="AFG 宏观（m1_yoy/m2_yoy）", lag="M+1", prior="+"),
    "m1_yoy_chg":     dict(cn="M1 同比 12 个月变化", src="AFG 宏观（m1_yoy）", lag="M+1", prior="+"),
    "sf_gov12_chg":   dict(cn="财政发力强度（政府债融资 12 月滚动和变化）", src="AFG 宏观（sf_gov）", lag="M+1", prior="+"),
    "if_basis4":      dict(cn="IF 主力基差率（4 周均）", src="fut_daily IF.CFX settle / 沪深300", lag="T+1", prior="+"),
    "limit_ratio4":   dict(cn="涨停家数占比（4 周均）", src="limit_daily", lag="T+1", prior="+"),
    "limit_net4":     dict(cn="净涨停家数（4 周均）", src="limit_daily", lag="T+1", prior="+"),
    "share4_300":     dict(cn="沪深300 ETF 份额 4 周变化", src="fund_share+etf_basic", lag="T+1", prior="+"),
    # —— 市场级 · 政策/估值/海外 ——
    "pol_f":          dict(cn="政策事件脉冲（8 周半衰）", src="policy_events.csv", lag="T0", prior="+"),
    "pe300_pct":      dict(cn="沪深300 PE 3 年滚动分位", src="index_val.csv", lag="T+1", prior="-"),
    "glb_f":          dict(cn="全球风险因子（美债/美元/VIX/Baa 信用利差）", src="FRED（公开接口）", lag="T+1", prior="-"),
    # —— 市场级 · 状态温度计（不用于预测，只做状态判定）——
    "mom13_300":      dict(cn="沪深300 13 周动量", src="index_daily", lag="T0", prior="state"),
    "vol13_300":      dict(cn="沪深300 13 周波动", src="index_daily", lag="T0", prior="state"),
    "amt_mv4":        dict(cn="全A 成交额/总市值（4 周均）", src="market_daily", lag="T+1", prior="state"),
    "up20":           dict(cn="20 日上涨天数占比", src="index_daily", lag="T0", prior="state"),
}


def wk_last(s, wd, lag1=True):
    """日频 → 周频（周五）。lag1=True 表示盘后字段先 shift(1) 再取样。"""
    s = s[~s.index.duplicated()].sort_index()
    if lag1:
        s = s.shift(1)
    return s.reindex(s.index.union(wd)).ffill().reindex(wd)


def zrank(s, win=156):
    return (s.rolling(win, min_periods=max(26, win // 4)).rank(pct=True) - 0.5) * 2


def load_opt_pcr(wd):
    """期权 PCR：按 opt_basic 的 call_put 汇总每日成交量/持仓量。"""
    d = os.path.join(DATA_DIR, "ml_data", "opt_basic")
    f = glob.glob(d + "/*.parquet") + glob.glob(d + "/*.csv")
    if not f:
        return None, None
    ob = pd.read_parquet(f[0]) if f[0].endswith(".parquet") else pd.read_csv(f[0])
    cp = dict(zip(ob["ts_code"], ob["call_put"]))
    frames = []
    for p in sorted(glob.glob(os.path.join(DATA_DIR, "ml_data", "opt_daily", "*.parquet"))):
        frames.append(pd.read_parquet(p, columns=["ts_code", "trade_date", "vol", "oi"]))
    od = pd.concat(frames, ignore_index=True)
    od["cp"] = od["ts_code"].map(cp)
    od = od[od["cp"].isin(["C", "P"])]
    od["trade_date"] = pd.to_datetime(od["trade_date"].astype(str))
    g = od.groupby(["trade_date", "cp"])[["vol", "oi"]].sum().unstack("cp")
    vol_pcr = g[("vol", "P")] / g[("vol", "C")].replace(0, np.nan)
    oi_pcr = g[("oi", "P")] / g[("oi", "C")].replace(0, np.nan)
    return wk_last(vol_pcr, wd).rolling(4, min_periods=2).mean(), wk_last(oi_pcr, wd)


def load_if_basis(wd, spot):
    frames = []
    for p in sorted(glob.glob(os.path.join(DATA_DIR, "ml_data", "fut_daily", "*.parquet"))):
        df = pd.read_parquet(p, columns=["ts_code", "trade_date", "settle"])
        frames.append(df[df.ts_code == "IF.CFX"])
    if not frames:
        return None
    fut = pd.concat(frames, ignore_index=True)
    fut["trade_date"] = pd.to_datetime(fut["trade_date"].astype(str))
    s = fut.drop_duplicates("trade_date").set_index("trade_date")["settle"].sort_index()
    basis = s / spot.reindex(s.index).ffill() - 1
    return wk_last(basis, wd).rolling(4, min_periods=2).mean()


def load_etf_share300(wd):
    b = pd.read_csv(os.path.join(DATA_DIR, "etf_basic.csv"))
    codes = set(b.loc[b["benchmark"].astype(str).str.match(ETF_PAT["沪深300"]), "ts_code"])
    frames = []
    for f in sorted(glob.glob(os.path.join(DATA_DIR, "ml_data", "fund_share", "*.parquet"))):
        frames.append(pd.read_parquet(f, columns=["ts_code", "trade_date", "fd_share"]))
    fs = pd.concat(frames, ignore_index=True)
    fs["trade_date"] = pd.to_datetime(fs["trade_date"].astype(str))
    sh = fs[fs.ts_code.isin(codes)].groupby("trade_date")["fd_share"].sum()
    w = wk_last(sh, wd)
    return w / w.shift(4) - 1


def main():
    m = pd.read_parquet(os.path.join(CACHE_DIR, "market_daily.parquet"),
                        columns=["date", "total_mv", "amount"])
    m["date"] = pd.to_datetime(m["date"])
    wd = pd.Series(1, index=m["date"]).resample("W-FRI").last().index
    wd = wd[wd >= "2010-01-01"]

    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    px = px[px > 0]
    pw = {c: px[c].resample("W-FRI").last().reindex(wd).ffill() for c in INDICES if c in px.columns}

    cols = {}

    # 两融（T+1）
    mg = pd.read_csv(MARGIN_CSV, parse_dates=["trade_date"])
    g = mg.groupby("trade_date")[["rzye", "rzmre"]].sum()
    rzye_w = wk_last(g["rzye"], wd)
    cols["marg_bal_chg4"] = rzye_w / rzye_w.shift(4) - 1
    amt_d = m.set_index("date")["amount"]
    ratio = (g["rzmre"] / amt_d.reindex(g.index).replace(0, np.nan))
    cols["marg_buy_ratio4"] = wk_last(ratio, wd).rolling(4, min_periods=2).mean()

    # 期权 PCR（T+1）
    pv, po = load_opt_pcr(wd)
    if pv is not None:
        cols["pcr_vol4"], cols["pcr_oi"] = pv, po

    # 主力资金净流入（T+1，天风口径：大单+超大单净额的 20 日/120 日日均差，市值标准化）
    try:
        mf = pd.read_csv(os.path.join(DATA_DIR, "alt_moneyflow_tushare.csv"),
                         usecols=["trade_date", "buy_lg_amount", "sell_lg_amount",
                                  "buy_elg_amount", "sell_elg_amount"])
        mf["trade_date"] = pd.to_datetime(mf["trade_date"].astype(str))
        mf["main"] = (mf["buy_lg_amount"] + mf["buy_elg_amount"]
                      - mf["sell_lg_amount"] - mf["sell_elg_amount"])
        main_d = mf.groupby("trade_date")["main"].sum() * 1e4   # 万元 → 元
        mv_d = m.set_index("date")["total_mv"] * 1e4
        main_n = (main_d / mv_d.reindex(main_d.index).ffill()).dropna()
        cols["mf_main"] = wk_last(main_n.rolling(20).mean() - main_n.rolling(120).mean(), wd)


    except Exception as e:  # noqa: BLE001
        print("[warn] 主力资金因子失败：%s" % e)
    # AFG 宏观挑战者（2026-12-07 工厂检验通过：m1m2_gap_chg / m1_yoy_chg / sf_gov12_chg；月频披露滞后按 3 周）
    _af = os.path.join(APP_DATA, "afg_macro_monthly.csv")
    if os.path.exists(_af):
        try:
            af = pd.read_csv(_af, parse_dates=["date"]).set_index("date")

            def afw(col):
                return wk_last(pd.to_numeric(af[col], errors="coerce").dropna(), wd, lag1=False).shift(3)

            if {"m1_yoy", "m2_yoy"} <= set(af.columns):
                m1, m2 = afw("m1_yoy"), afw("m2_yoy")
                cols["m1m2_gap_chg"] = (m1 - m2).diff(52)
                cols["m1_yoy_chg"] = m1.diff(52)
            if "sf_gov" in af.columns:
                cols["sf_gov12_chg"] = afw("sf_gov").rolling(52, min_periods=26).sum().diff(52)
        except Exception as e:  # noqa: BLE001
            print("[warn] AFG 面板因子失败：%s" % e)


    # 期指基差（T+1）
    ifb = load_if_basis(wd, px["沪深300"])
    if ifb is not None:
        cols["if_basis4"] = ifb

    # 涨跌停（T+1）
    lm = pd.read_csv(LIMIT_DAILY_CSV, parse_dates=["trade_date"]).set_index("trade_date").sort_index()
    tot = (lm["limit_up_n"] + lm["limit_down_n"]).replace(0, np.nan)
    cols["limit_ratio4"] = wk_last(lm["limit_up_n"] / tot, wd).rolling(4, min_periods=2).mean()
    cols["limit_net4"] = wk_last(lm["limit_up_n"] - lm["limit_down_n"], wd).rolling(4, min_periods=2).mean()

    # ETF 份额（T+1）
    cols["share4_300"] = load_etf_share300(wd)

    # 政策脉冲（T0）
    ev = pd.read_csv(EVENTS_CSV, parse_dates=["date"])
    ev["dir"] = ev["type"].map(EVENT_DIR).fillna(0.0)
    d0 = ev.groupby("date")["dir"].sum()
    d0 = d0.reindex(d0.index.union(wd)).fillna(0.0).reindex(wd).fillna(0.0)
    cols["pol_f"] = d0.ewm(halflife=8).mean()

    # 沪深300 PE 分位（T+1）
    vp = os.path.join(APP_DATA, "index_val.csv")
    if os.path.exists(vp):
        val = pd.read_csv(vp, parse_dates=["trade_date"])
        pe = val[val.ts_code == VAL_CODE["沪深300"]].set_index("trade_date")["pe"].sort_index()
        cols["pe300_pct"] = zrank(wk_last(pe, wd), 156)

    # 全球风险因子（T+1 近似：FRED 周频对齐；信用利差用 Moody's Baa−10Y，公开长历史）
    risk = []
    for sid, sign in [("DFII10", 1), ("DTWEXBGS", 1), ("VIXCLS", 1)]:
        rows = fred.series(sid)
        if not rows:
            continue
        s = pd.Series({pd.Timestamp(d): (np.nan if v == "." else float(v)) for d, v in rows.items()}).sort_index()
        risk.append(zrank(wk_last(s, wd), 156) * sign)
    _baa, _dgs = fred.series("DBAA"), fred.series("DGS10")
    if _baa and _dgs:
        baa = pd.Series({pd.Timestamp(d): (np.nan if v == "." else float(v)) for d, v in _baa.items()}).sort_index()
        dgs = pd.Series({pd.Timestamp(d): (np.nan if v == "." else float(v)) for d, v in _dgs.items()}).sort_index()
        cs = (baa - dgs.reindex(baa.index).ffill()).dropna()
        risk.append(zrank(wk_last(cs, wd), 156))
    if risk:
        cols["glb_f"] = pd.concat(risk, axis=1).mean(axis=1, skipna=True)

    # 状态温度计
    s300 = pw["沪深300"]
    ret = s300.pct_change()
    cols["mom13_300"] = s300 / s300.shift(13) - 1
    cols["vol13_300"] = ret.rolling(13).std() * np.sqrt(52)
    mv = wk_last(m.set_index("date")["total_mv"], wd)
    amt = wk_last(amt_d, wd)
    cols["amt_mv4"] = (amt / mv.replace(0, np.nan)).rolling(4, min_periods=2).mean()
    d300 = px["沪深300"]
    up = (d300.diff() > 0).astype(float)
    cols["up20"] = wk_last(up, wd, lag1=False).rolling(4, min_periods=2).mean()

    panel = pd.DataFrame(cols, index=wd)

    # 指数级特征（P2 用）：相对强弱 / 估值分位 / 波动 / 动量
    idx_cols = {}
    eq_ret13 = pd.DataFrame({c: pw[c] / pw[c].shift(13) - 1 for c in pw}).mean(axis=1)
    for c in pw:
        idx_cols["rs13_" + c] = (pw[c] / pw[c].shift(13) - 1) - eq_ret13
        idx_cols["mom13_" + c] = pw[c] / pw[c].shift(13) - 1
        idx_cols["vol13_" + c] = pw[c].pct_change().rolling(13).std() * np.sqrt(52)
        idx_cols["dd156_" + c] = pw[c] / pw[c].rolling(156, min_periods=52).max() - 1
    if os.path.exists(vp):
        for c, code in VAL_CODE.items():
            pe = val[val.ts_code == code].set_index("trade_date")["pe"].sort_index()
            if len(pe):
                idx_cols["pe_pct_" + c] = zrank(wk_last(pe, wd), 156)
    panel = pd.concat([panel, pd.DataFrame(idx_cols, index=wd)], axis=1)

    panel.index.name = "date"
    panel.to_parquet(OUT)
    print("因子面板：%d 周 × %d 因子 → %s（%.0f KB）" % (
        len(panel), panel.shape[1], OUT, os.path.getsize(OUT) / 1024))
    cov = panel.notna().sum()
    first = panel.apply(lambda s: s.first_valid_index())
    for c in panel.columns:
        print("  %-18s 覆盖 %4d 周  起 %s" % (c, cov[c], first[c].date() if first[c] is not None else "—"))

    # 数据字典
    lines = ["# 因子面板 · 数据字典", "",
             "> 由 `src/build_factor_panel.py` 生成。周频（W-FRI），信号周五收盘后生成、下一交易日执行。",
             "> 盘后字段统一 shift(1 个交易日) 再取样，保证 point-in-time。", "",
             "| 因子 | 含义 | 来源 | 滞后 | 方向先验 |", "|---|---|---|---|---|"]
    for k, v in FACTOR_META.items():
        lines.append("| `%s` | %s | %s | %s | %s |" % (k, v["cn"], v["src"], v["lag"], v["prior"]))
    lines += ["", "指数级特征（`rs13_*/mom13_*/vol13_*/dd156_*/pe_pct_*`）：相对 8 指数等权的 13 周超额、"
              "13 周动量、13 周波动、距 3 年高点、PE 3 年分位；价格类 T0，估值 T+1。"]
    open(DICT_OUT, "w", encoding="utf-8").write("\n".join(lines))
    print("→ %s" % DICT_OUT)


if __name__ == "__main__":
    main()
