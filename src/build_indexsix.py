# -*- coding: utf-8 -*-
"""分指数六维快慢频打分 V2 → web/sixdim.js

与 V1 的区别：
- 六个维度全部按「选定指数」计算，不使用全 A 聚合
- 资金面用该指数相关 ETF 的份额变化（含国家队买入/卖出代理）与成交额
- 海外面用全球因子 × 指数滚动敏感度（beta）
- 政策面用政策事件脉冲 × 指数滚动敏感度
- 指标权重 = 滚动 IC（样本外）自适应，IC 失效自动降到地板权重
- 每个指数独立回测：分档收益、IC、规则净值（10 年）
- 快频/慢频两套雷达 + 战略仓位映射与战术权重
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

OUT = os.path.join(ROOT, "web", "sixdim.js")
INDICES = ["沪深300", "中证500", "中证1000", "中证2000", "创业板指", "科创50"]
HZ = {"20": 4, "60": 12, "120": 24}
DIMS = ["POL", "CAP", "BAS", "TEC", "SEN", "GLB"]
SLOW_DIMS = ["POL", "CAP", "BAS", "GLB"]
DIM_CN = {"POL": "政策面", "CAP": "资金面", "BAS": "基本面", "TEC": "技术面", "SEN": "情绪面", "GLB": "海外面"}
EVENT_DIR = {"资金面": 1.0, "国家队": 1.0, "高层定调": 1.0, "里程碑": 1.0,
             "制度": 0.6, "监管表态": 0.3, "执法": -1.0}
ETF_PAT = {
    "沪深300": "^沪深300指数", "中证500": "^中证500指数", "中证1000": "^中证1000指数",
    "中证2000": "^中证2000指数", "创业板指": "^创业板指数", "科创50": "^上证科创板50成份指数",
}
VAL_CODE = {"沪深300": "000300.SH", "中证500": "000905.SH", "中证1000": "000852.SH",
            "中证2000": "932000.CSI", "创业板指": "399006.SZ", "科创50": "000688.SH"}
CHALLENGERS = {"mkt_lowprice", "mkt_conc_chg", "mkt_amount_chg",
               "if_basis4", "limit_net4", "pcr_oi", "marg_bal_chg4", "mf_main",
               "m1m2_gap_chg", "m1_yoy_chg", "sf_gov12_chg"}
LABELS = {
    "mkt_lowprice": "低价股占比（<5 元，挑战者）",
    "mkt_conc_chg": "成交集中度 4 周变化（挑战者）",
    "mkt_amount_chg": "成交额/市值 4 周变化（挑战者）",
    "pe_f": "指数 PE（真实估值）", "pe_s": "指数 PE（慢频）", "pb_s": "指数 PB（慢频）",
    "pol_f": "政策事件（8 周衰减）× 指数敏感度", "pol_s": "政策事件（26 周衰减）× 指数敏感度",
    "share4": "ETF 份额 4 周变化（国家队/申购赎回）", "share13": "ETF 份额 13 周变化",
    "amt4": "ETF 成交额 4 周/52 周", "amt13": "ETF 成交额 13 周/52 周",
    "val5": "价格 5 年分位（估值代理）", "val10": "价格 10 年分位（估值代理）",
    "val3": "价格 3 年分位（估值代理）",
    "mom13": "13 周动量", "ma52": "价格/52 周均线", "vol13": "13 周已实现波动", "dd156": "距 3 年高点",
    "up20": "20 日上涨天数占比", "rev5": "5 日反转",
    "glb_f": "全球风险因子 × 指数敏感度", "glb_s": "海外中期因子 × 指数敏感度",
    "if_basis4": "IF 主力基差率（挑战者）", "limit_net4": "净涨停家数（挑战者）",
    "pcr_oi": "期权持仓 PCR（挑战者）", "marg_bal_chg4": "融资余额 4 周变化（挑战者）",
    "mf_main": "主力资金净流入增量（挑战者）",
    "m1m2_gap_chg": "M1−M2 剪刀差 12 个月变化（挑战者）",
    "m1_yoy_chg": "M1 同比 12 个月变化（挑战者）",
    "sf_gov12_chg": "财政发力强度（挑战者）",
}


def to_weekly(x, wd):
    s = x[~x.index.duplicated()].sort_index()
    return s.reindex(s.index.union(wd)).ffill().reindex(wd)


def zscore_pct(s, win):
    s = s.astype(float)
    return (s.rolling(win, min_periods=max(26, win // 4)).rank(pct=True) - 0.5) * 2


def load_etf():
    b = pd.read_csv(os.path.join(DATA_DIR, "etf_basic.csv"))
    bm = b["benchmark"].astype(str)
    codes = {k: set(b.loc[bm.str.match(p), "ts_code"]) for k, p in ETF_PAT.items()}
    frames = []
    for f in sorted(glob.glob(os.path.join(DATA_DIR, "ml_data", "fund_share", "*.parquet"))):
        frames.append(pd.read_parquet(f, columns=["ts_code", "trade_date", "fd_share"]))
    fs = pd.concat(frames, ignore_index=True)
    fs["trade_date"] = pd.to_datetime(fs["trade_date"].astype(str))
    shares = {}
    for k, cs in codes.items():
        sub = fs[fs.ts_code.isin(cs)]
        if len(sub):
            shares[k] = sub.groupby("trade_date")["fd_share"].sum()
    etf = pd.read_csv(os.path.join(DATA_DIR, "alt_etf_daily.csv"),
                      usecols=["ts_code", "trade_date", "amount"])
    etf["trade_date"] = pd.to_datetime(etf["trade_date"].astype(str))
    amount = {}
    for k, cs in codes.items():
        sub = etf[etf.ts_code.isin(cs)]
        if len(sub):
            amount[k] = sub.groupby("trade_date")["amount"].sum()
    return shares, amount


def main():
    m = pd.read_parquet(os.path.join(CACHE_DIR, "market_daily.parquet"),
                        columns=["date", "total_mv", "amount", "concentration_top5"])
    m["date"] = pd.to_datetime(m["date"])
    wd = pd.Series(1, index=m["date"]).resample("W-FRI").last().index
    wd = wd[wd >= "2005-01-01"]

    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    px = px[px > 0]
    pw = {c: px[c].resample("W-FRI").last().reindex(wd).ffill() for c in INDICES if c in px.columns}

    shares, amount = load_etf()
    margin = None
    _mp = os.path.join(CACHE_DIR, "margin_full.csv")
    if os.path.exists(_mp):
        mg = pd.read_csv(_mp, parse_dates=["trade_date"])
        margin = mg.groupby("trade_date")["rzye"].sum()
    val_df = None
    _vp = os.path.join(APP_DATA, "index_val.csv")
    if os.path.exists(_vp):
        try:
            val_df = pd.read_csv(_vp, parse_dates=["trade_date"])
        except Exception:
            val_df = None
    fp = None
    _fp = os.path.join(CACHE_DIR, "factor_panel.parquet")
    if os.path.exists(_fp):
        try:
            fp = pd.read_parquet(_fp)
        except Exception:
            fp = None

    ev = pd.read_csv(EVENTS_CSV, parse_dates=["date"])
    ev["dir"] = ev["type"].map(EVENT_DIR).fillna(0.0)
    daily = ev.groupby("date")["dir"].sum()
    daily = daily.reindex(daily.index.union(wd)).fillna(0.0).reindex(wd).fillna(0.0)
    pol_f = daily.ewm(halflife=8).mean()
    pol_s = daily.ewm(halflife=26).mean()

    fr = {}
    for sid in ["DFII10", "DTWEXBGS", "VIXCLS", "DBAA", "DGS10", "FEDFUNDS", "INDPRO", "PCOPPUSDM"]:
        rows = fred.series(sid)
        if rows:
            s = pd.Series({pd.Timestamp(d): (np.nan if v == "." else float(v)) for d, v in rows.items()}).sort_index()
            fr[sid] = to_weekly(s, wd)

    def z(s, win=156):
        return zscore_pct(s, win)

    # 全球因子：风险因子（越高越 risk-off）与中期因子
    risk_parts = []
    if "DFII10" in fr:
        risk_parts.append(z(fr["DFII10"] - fr["DFII10"].shift(4)))
    if "DTWEXBGS" in fr:
        risk_parts.append(z(fr["DTWEXBGS"] - fr["DTWEXBGS"].shift(4)))
    if "VIXCLS" in fr:
        risk_parts.append(z(fr["VIXCLS"]))
    # 信用利差：Moody's Baa − 10Y 国债（公开长历史；ICE BofA 高收益利差 2023 年起被 FRED 限流，弃用）
    if "DBAA" in fr and "DGS10" in fr:
        cs = fr["DBAA"] - fr["DGS10"]
        risk_parts.append(z(cs - cs.shift(4)))
    risk = pd.concat(risk_parts, axis=1).mean(axis=1, skipna=True) if risk_parts else None

    slow_parts = []
    if "FEDFUNDS" in fr:
        slow_parts.append(-z(fr["FEDFUNDS"], 260))
    if "INDPRO" in fr:
        slow_parts.append(z(fr["INDPRO"] / fr["INDPRO"].shift(52) - 1, 260))
    if "PCOPPUSDM" in fr:
        slow_parts.append(z(fr["PCOPPUSDM"] / fr["PCOPPUSDM"].shift(52) - 1, 260))
    glb_slow = pd.concat(slow_parts, axis=1).mean(axis=1, skipna=True) if slow_parts else None

    # 市场环境（全A，作为共同背景展示）
    mw = m.set_index("date").resample("W-FRI").last().reindex(wd)
    def pct100(x, win=156):
        return x.rolling(win, min_periods=52).rank(pct=True) * 100
    env = {}
    if margin is not None:
        mm = to_weekly(margin, wd) / (mw["total_mv"] * 1e4)
        env["margin_mv"] = dict(name="融资余额 / 总市值", value=round(float(mm.iloc[-1]) * 100, 3),
                                pct=None if pd.isna(pct100(mm).iloc[-1]) else round(float(pct100(mm).iloc[-1])))
    am_ratio = mw["amount"] / (mw["total_mv"] * 1e4)
    env["amount_mv"] = dict(name="成交额 / 总市值", value=round(float(am_ratio.iloc[-1]) * 100, 2),
                            pct=None if pd.isna(pct100(am_ratio).iloc[-1]) else round(float(pct100(am_ratio).iloc[-1])))
    conc = mw["concentration_top5"]
    env["conc"] = dict(name="成交集中度 前 5 名", value=round(float(conc.iloc[-1]) * 100, 1),
                       pct=None if pd.isna(pct100(conc).iloc[-1]) else round(float(pct100(conc).iloc[-1])))

    # 挑战者：成交集中度变化、成交额/市值变化、低价股占比
    conc_chg = conc - conc.shift(4)
    # 成交额/市值拼接 pre2016 面板（2005 起）：把状态 IC 历史库拉长，
    # 覆盖 2008/2011/2015 极端行情（诊断：高波动态样本 74 → 227 周）；env 展示口径不变
    am_ratio_long = am_ratio
    _mp16 = os.path.join(CACHE_DIR, "market_daily_pre2016.parquet")
    if os.path.exists(_mp16):
        try:
            m05 = pd.read_parquet(_mp16, columns=["date", "total_mv", "amount"])
            m05["date"] = pd.to_datetime(m05["date"])
            mall = pd.concat([m05, m]).drop_duplicates("date").sort_values("date")
            am_ratio_long = to_weekly(mall.set_index("date")["amount"]
                                      / (mall.set_index("date")["total_mv"] * 1e4), wd)
        except Exception as e:  # noqa: BLE001
            print("[warn] pre2016 换手拼接失败：%s" % e)
    amount_chg = am_ratio_long / am_ratio_long.shift(4) - 1
    lowp = None
    try:
        _lp = os.path.join(CACHE_DIR, "market_lowprice.csv")
        if os.path.exists(_lp):
            _d = pd.read_csv(_lp, parse_dates=["date"]).set_index("date")["lowp"]
            if _d.index[-1] >= m["date"].max():
                lowp = to_weekly(_d, wd)
        if lowp is None:
            pnl = pd.read_parquet(os.path.join(DATA_DIR, "panel_csi_all_full.parquet"), columns=["date", "close"])
            pnl["date"] = pd.to_datetime(pnl["date"])
            g = pnl.assign(low=(pnl["close"] < 5)).groupby("date")["low"].mean()
            g.to_csv(_lp, header=["lowp"])
            lowp = to_weekly(g, wd)
    except Exception as e:                        # noqa: BLE001
        print("[warn] 低价股占比计算失败：%s" % e)
        lowp = None

    ROLL_WIN = int(os.environ.get("WAW_ROLL_WIN", "0"))  # 0=expanding（默认，线上口径）；>0=滚动窗口周数（实验用）

    def state_weights(zdf, fwd, state):
        """按市场状态给指标加权：只用该状态下的历史 IC，每 4 周重估，权重非负。
        WAW_ROLL_WIN>0 时只用最近 ROLL_WIN 周样本（rolling），否则用全部历史（expanding）。"""
        W = pd.DataFrame(np.nan, index=zdf.index, columns=zdf.columns)
        last = None
        n = len(zdf.index)
        for k in range(n):
            if k >= 156 and (k - 156) % 4 == 0:
                st = state.iloc[k]
                lo = max(0, k - ROLL_WIN) if ROLL_WIN else 0
                row = {}
                for c in zdf.columns:
                    z = zdf[c].iloc[lo:k]
                    f = fwd.iloc[lo:k]
                    m = (state.iloc[lo:k] == st)
                    df = pd.concat([z[m], f[m]], axis=1).dropna()
                    if len(df) >= 30:
                        ic = df.iloc[:, 0].corr(df.iloc[:, 1], method="spearman")
                        row[c] = 0.0 if (np.isnan(ic) or ic <= 0.02) else float(ic - 0.02)
                    else:
                        row[c] = np.nan
                last = row
            if last is not None:
                W.iloc[k] = [last.get(c, np.nan) for c in zdf.columns]
        # 权重缺失或全零 → 等权回退（只用当时可用的指标）
        for k in range(n):
            row = W.iloc[k]
            if row.isna().all() or row.sum(skipna=True) <= 0:
                W.iloc[k] = [1.0 if pd.notna(zdf[c].iloc[k]) else 0.0 for c in zdf.columns]
        return W

    results = []
    all_ind = []          # 指标池（供评分表与权重）
    for name in INDICES:
        if name not in pw:
            continue
        s = pw[name].astype(float)
        ret = s.pct_change()
        vol = ret.rolling(13).std() * np.sqrt(52)

        def beta_to(factor, win=104):
            """指数对因子的滚动敏感度（相关系数），只用过去数据。"""
            if factor is None:
                return None
            return ret.rolling(win, min_periods=52).corr(factor).clip(-1, 1)

        sh = to_weekly(shares[name], wd) if name in shares else None
        am = to_weekly(amount[name], wd) if name in amount else None

        fast, slow = [], []
        fast += [
            ("mom13", "TEC", +1, s / s.shift(13) - 1),
            ("ma52", "TEC", +1, s / s.rolling(52).mean() - 1),
            ("vol13", "TEC", -1, vol),
            ("dd156", "TEC", +1, s / s.rolling(156).max() - 1),
        ]
        if am is not None:
            amr = am.rolling(4).sum() / am.rolling(52).sum()
            fast += [("amt4", "SEN", -1, amr),
                     ("up20", "SEN", +1, (ret > 0).rolling(20).mean() - 0.5),
                     ("rev5", "SEN", -1, s / s.shift(5) - 1)]
        if sh is not None:
            fast += [("share4", "CAP", +1, sh / sh.shift(4) - 1)]
        if risk is not None:
            b = beta_to(risk)
            fast += [("glb_f", "GLB", -1, risk * (b.clip(0.2, 1.2) if b is not None else 1))]
        bpol = beta_to(pol_f)
        fast += [("pol_f", "POL", +1, pol_f * (bpol.clip(0, 1) if bpol is not None else 1))]
        if lowp is not None:
            fast += [("mkt_lowprice", "SEN", +1, lowp)]
        fast += [("mkt_conc_chg", "SEN", +1, conc_chg),
                 ("mkt_amount_chg", "CAP", +1, amount_chg)]
        # 预期类挑战者（P1 因子面板，方向为先验反向/正向，权重 ×0.5）
        if fp is not None:
            for cid, dim, sgn in [("if_basis4", "CAP", -1), ("limit_net4", "SEN", -1),
                                  ("pcr_oi", "SEN", +1), ("marg_bal_chg4", "CAP", -1),
                                  ("mf_main", "CAP", +1),
                                  ("m1m2_gap_chg", "CAP", +1), ("m1_yoy_chg", "CAP", +1),
                                  ("sf_gov12_chg", "POL", +1)]:
                if cid in fp.columns:
                    fast += [(cid, dim, sgn, fp[cid].reindex(wd))]

        # 慢频
        val_pe = val_pb = None
        if val_df is not None:
            sub = val_df[val_df.ts_code == VAL_CODE.get(name)]
            if len(sub) > 250:
                sub = sub.sort_values("trade_date").set_index("trade_date")
                val_pe = pd.to_numeric(sub["pe"], errors="coerce")
                val_pb = pd.to_numeric(sub["pb"], errors="coerce")
        if val_pe is not None:
            fast += [("pe_f", "BAS", -1, to_weekly(val_pe, wd))]
            slow += [("pe_s", "BAS", -1, to_weekly(val_pe, wd)),
                     ("pb_s", "BAS", -1, to_weekly(val_pb, wd))]
        else:
            slow += [("val10", "BAS", -1, s.rolling(520, min_periods=156).rank(pct=True) - 0.5)]
        if sh is not None:
            slow += [("share13", "CAP", +1, sh / sh.shift(13) - 1)]
        if glb_slow is not None:
            bs = beta_to(glb_slow)
            slow += [("glb_s", "GLB", +1, glb_slow * (bs.clip(0.2, 1.2) if bs is not None else 1))]
        slow += [("pol_s", "POL", +1, pol_s * (bpol.clip(0, 1) if bpol is not None else 1))]

        # 市场状态（用于分状态加权）：13 周涨跌 ±3%，波动分位 80% 以上为高波动
        r13 = s / s.shift(13) - 1
        volp = vol.rolling(156, min_periods=52).rank(pct=True)
        regime = pd.Series(index=wd, dtype=object)
        regime[volp > 0.8] = "高波动"
        regime[(volp <= 0.8) & (r13 > 0.03)] = "上涨"
        regime[(volp <= 0.8) & (r13 < -0.03)] = "下跌"
        regime[(volp <= 0.8) & (r13.abs() <= 0.03)] = "震荡"

        # 标准化 + 分状态 IC 权重
        zz, ww = {}, {}
        for iid, dim, sign, ser in fast:
            zz[iid] = (z(ser, 156) * sign).rename(iid)
        f4 = s.shift(-4) / s - 1
        ww_df = state_weights(pd.DataFrame(zz), f4, regime)
        for iid in zz:
            _w = ww_df[iid]
            if iid in CHALLENGERS:
                _w = _w * 0.5          # 挑战者权重打折
            ww[iid] = _w.rename(iid)

        zz_s, ww_s = {}, {}
        for iid, dim, sign, ser in slow:
            zz_s[iid] = (z(ser, 260) * sign).rename(iid)
        f13 = s.shift(-13) / s - 1
        ww_s_df = state_weights(pd.DataFrame(zz_s), f13, regime)
        for iid in zz_s:
            _w = ww_s_df[iid]
            if iid in CHALLENGERS:
                _w = _w * 0.5
            ww_s[iid] = _w.rename(iid)

        def dim_score(zdf, wdf, dims, dim):
            ids = [i for i, d, _, _ in dims if d == dim]
            if not ids:
                return None
            z_sub = pd.concat([zdf[i] for i in ids], axis=1)
            w_sub = pd.concat([wdf[i] for i in ids], axis=1)
            num = (z_sub * w_sub).sum(axis=1, skipna=True)
            den = w_sub.where(z_sub.notna()).sum(axis=1, skipna=True)
            return num / den

        fdim = {d: dim_score(zz, ww, fast, d) for d in DIMS}
        sdim = {d: dim_score(zz_s, ww_s, slow, d) for d in SLOW_DIMS}
        F = pd.concat([v for v in fdim.values() if v is not None], axis=1).mean(axis=1, skipna=True)
        S = pd.concat([v for v in sdim.values() if v is not None], axis=1).mean(axis=1, skipna=True)
        C = pd.concat([F, S], axis=1).mean(axis=1, skipna=True)
        cov = pd.concat([v.notna() for v in list(fdim.values()) + list(sdim.values()) if v is not None],
                        axis=1).sum(axis=1) / (len(DIMS) + len(SLOW_DIMS))

        # 指标状态（滚动 IC 均值，最近 26 周）
        def ind_rows(zdf, wdf, dims, icdf=None):
            out = []
            for iid, dim, sign, _ in dims:
                zl = zdf[iid]
                if pd.isna(zl.iloc[-1]):
                    continue
                # 当前权重 = 最近一周的原始权重归一化前的值
                out.append(dict(id=iid, name=LABELS.get(iid, iid), dim=dim, chal=(iid in CHALLENGERS),
                                z=round(float(zl.iloc[-1]), 2),
                                w=round(float(wdf[iid].iloc[-1]), 3),
                                status=None))
            return out
        det_fast = ind_rows(zz, ww, fast)
        det_slow = ind_rows(zz_s, ww_s, slow)
        # 状态：最近 26 周 IC 均值
        for row, zdf, wdf, fwd in [(r, zz, ww, f4) for r in det_fast] + [(r, zz_s, ww_s, f13) for r in det_slow]:
            iid = row["id"]
            ic = zdf[iid].rolling(104, min_periods=52).corr(fwd).shift(4 if fwd is f4 else 13)
            ic = ic.replace([np.inf, -np.inf], np.nan)
            m26 = ic.iloc[-26:].mean()
            row["ic"] = None if pd.isna(m26) else round(float(m26), 3)
            row["status"] = "数据不足" if (m26 is None or pd.isna(m26)) else ("失效" if m26 < 0.01 else "有效")

        # 状态与雷达
        val_pct = s.rolling(520, min_periods=156).rank(pct=True)
        mom = s / s.shift(13) - 1
        vpct = vol.rolling(156, min_periods=52).rank(pct=True)

        def state_at(i):
            v, mo = val_pct.iloc[i], mom.iloc[i]
            if np.isnan(v) or np.isnan(mo):
                return None
            if v < 0.4:
                return "修复" if mo > 0 else "收缩"
            return "扩张" if mo > 0 else "回落"

        states = pd.Series([state_at(i) for i in range(len(wd))], index=wd)
        cur_state = states.dropna().iloc[-1]

        def snap(dict_series, i=-1):
            return {k: (None if v is None or pd.isna(v.iloc[i]) else round(float(v.iloc[i]), 2)) for k, v in dict_series.items()}

        def avg(dict_series):
            out = {}
            for k, v in dict_series.items():
                out[k] = None if v is None else round(float(v.iloc[max(0, len(v) - 52):].dropna().mean()), 2) if v.iloc[max(0, len(v) - 52):].notna().any() else None
            return out

        radar = dict(
            fast=dict(cur=snap(fdim), prev=snap(fdim, -2), avg=avg(fdim)),
            slow=dict(cur=snap(sdim), prev=snap(sdim, -2), avg=avg(sdim)),
        )

        # 回测 10 年：分档 + 规则净值
        def backtest(score, fwd, hweeks):
            df = pd.concat([score, fwd], axis=1).dropna()
            df.columns = ["s", "f"]
            df = df[df.index >= df.index[-1] - pd.Timedelta(days=365 * 10)]
            if len(df) < 104:
                return None
            q = pd.qcut(df["s"], 5, labels=False, duplicates="drop")
            bands = []
            for b in range(5):
                sel = df[q == b]["f"]
                if len(sel) < 10:
                    continue
                bands.append(dict(label=["极弱", "偏弱", "中性", "偏强", "极强"][b] if b < 5 else str(b),
                                  n=int(len(sel)), mean=round(float(sel.mean()) * 100, 1),
                                  win=round(float((sel > 0).mean()) * 100, 1)))
            ic = round(float(df["s"].corr(df["f"], method="spearman")), 3)
            pos = (score >= 0).shift(1)
            rule = (ret * pos).dropna()
            rule = rule[rule.index >= rule.index[-1] - pd.Timedelta(days=365 * 10)]
            bench = ret.reindex(rule.index).dropna()

            def perf(x):
                nav = (1 + x).cumprod()
                yrs = len(x) / 52.0
                cagr = nav.iloc[-1] ** (1 / yrs) - 1 if yrs > 0 else np.nan
                vola = x.std() * np.sqrt(52)
                return dict(cagr=round(float(cagr) * 100, 1) if not np.isnan(cagr) else None,
                            sharpe=None if vola == 0 else round(float(x.mean() * 52 / vola), 2),
                            mdd=round(float((nav / nav.cummax() - 1).min()) * 100, 1))
            tail = rule.index[-260:]
            navr = (1 + rule).cumprod()
            navb = (1 + bench).cumprod()
            return dict(bands=bands, ic=ic, stats=dict(strategy=perf(rule), benchmark=perf(bench)),
                        dates=[d.strftime("%Y-%m-%d") for d in tail],
                        strategy=[round(float(x), 3) for x in (navr.reindex(tail) / navr.reindex(tail).iloc[0] - 1)],
                        benchmark=[round(float(x), 3) for x in (navb.reindex(tail) / navb.reindex(tail).iloc[0] - 1)])

        bt_fast = backtest(F, f4, 4)
        bt_slow = backtest(S, f13, 13)
        if name == "沪深300":
            F.to_frame("fast").to_parquet(os.path.join(CACHE_DIR, "fast_hs300.parquet"))

        def quick(score):
            df = pd.concat([score, f13], axis=1).dropna()
            df.columns = ["s", "f"]
            if len(df) < 104:
                return None
            ic = round(float(df["s"].corr(df["f"], method="spearman")), 3)
            pos = (score >= 0).shift(1)
            rr = (ret * pos).dropna()
            nav = (1 + rr).cumprod()
            yrs = len(rr) / 52.0
            cagr = nav.iloc[-1] ** (1 / yrs) - 1 if yrs > 0 else np.nan
            vola = rr.std() * np.sqrt(52)
            return dict(ic=ic,
                        cagr=None if np.isnan(cagr) else round(float(cagr) * 100, 1),
                        sharpe=None if vola == 0 else round(float(rr.mean() * 52 / vola), 2))
        corr_fs = None if F.notna().sum() < 104 or S.notna().sum() < 104 else round(float(F.corr(S)), 2)
        diag = dict(corr=corr_fs, fast=quick(F), slow=quick(S), combo=quick(C))

        # 状态内分布
        idx_dates = states[states == cur_state].index
        dist, fan = {}, {q: [] for q in ("10", "25", "50", "75", "90")}
        for hk, hw in HZ.items():
            vals = []
            for d in idx_dates:
                i = s.index.get_loc(d)
                if i + hw < len(s) and s.iloc[i] > 0:
                    vals.append(float(s.iloc[i + hw] / s.iloc[i] - 1))
            vals = [x for x in vals if not np.isnan(x)]
            if vals:
                v = np.array(vals)
                qq = lambda p: round(float(np.quantile(v, p)) * 100, 1)
                dist[hk] = dict(n=len(v), med=qq(.5), mean=round(float(v.mean()) * 100, 1),
                                p10=qq(.1), p25=qq(.25), p75=qq(.75), p90=qq(.9),
                                win=round(float((v > 0).mean()) * 100, 1))
            else:
                dist[hk] = None
        daily = px[name].astype(float)
        didx = daily.index
        for j in range(1, 121):
            vals = []
            for d in idx_dates:
                pos = didx.searchsorted(d)
                if pos + j < len(didx) and daily.iloc[pos] > 0:
                    vals.append(float(daily.iloc[pos + j] / daily.iloc[pos] - 1))
            for q in fan:
                fan[q].append(round(float(np.quantile(vals, int(q) / 100)) * 100, 2) if vals else None)

        # 「这个分数之后怎么走」：快频分当前所处五档（近 10 年，与回测同窗口）内的历史周
        dist_score, fan_score, score_band = {}, {q: [] for q in ("10", "25", "50", "75", "90")}, None
        fsc = F.dropna()
        fsc = fsc[fsc.index >= fsc.index[-1] - pd.Timedelta(days=365 * 10)]
        if len(fsc) >= 104 and not pd.isna(F.iloc[-1]):
            qb = pd.qcut(fsc, 5, labels=False, duplicates="drop")
            b = int(qb.iloc[-1])
            labs = ["极弱", "偏弱", "中性", "偏强", "极强"]
            inb = fsc[qb == b]
            score_band = dict(label=labs[b] if b < len(labs) else str(b), n=int(len(inb)),
                              lo=round(float(inb.min()), 2), hi=round(float(inb.max()), 2))
            for hk, hw in HZ.items():
                vals = []
                for d in inb.index:
                    i = s.index.get_loc(d)
                    if i + hw < len(s) and s.iloc[i] > 0:
                        vals.append(float(s.iloc[i + hw] / s.iloc[i] - 1))
                vals = [x for x in vals if not np.isnan(x)]
                if vals:
                    v = np.array(vals)
                    qq = lambda p: round(float(np.quantile(v, p)) * 100, 1)
                    dist_score[hk] = dict(n=len(v), med=qq(.5), mean=round(float(v.mean()) * 100, 1),
                                          p10=qq(.1), p25=qq(.25), p75=qq(.75), p90=qq(.9),
                                          win=round(float((v > 0).mean()) * 100, 1))
                else:
                    dist_score[hk] = None
            for j in range(1, 121):
                vals = []
                for d in inb.index:
                    pos = didx.searchsorted(d)
                    if pos + j < len(didx) and daily.iloc[pos] > 0:
                        vals.append(float(daily.iloc[pos + j] / daily.iloc[pos] - 1))
                for q in fan_score:
                    fan_score[q].append(round(float(np.quantile(vals, int(q) / 100)) * 100, 2) if vals else None)

        results.append(dict(
            key=name, name=name, state=dict(
                key=cur_state,
                val_pct=None if pd.isna(val_pct.iloc[-1]) else round(float(val_pct.iloc[-1]) * 100),
                mom13=None if pd.isna(mom.iloc[-1]) else round(float(mom.iloc[-1]) * 100, 1),
                vol_pct=None if pd.isna(vpct.iloc[-1]) else round(float(vpct.iloc[-1]) * 100)),
            scores=dict(fast=None if pd.isna(F.iloc[-1]) else round(float(F.iloc[-1]), 2),
                        slow=None if pd.isna(S.iloc[-1]) else round(float(S.iloc[-1]), 2),
                        combined=None if pd.isna(C.iloc[-1]) else round(float(C.iloc[-1]), 2),
                        conflict=None if pd.isna((F - S).iloc[-1]) else round(float((F - S).abs().iloc[-1]), 2),
                        coverage=round(float(cov.iloc[-1]), 2)),
            dims=dict(fast=snap(fdim), slow=snap(sdim)),
            radar=radar, dist=dist, fan=fan, n_state=int(len(idx_dates)),
            dist_score=dist_score, fan_score=fan_score, score_band=score_band,
            detail=dict(fast=det_fast, slow=det_slow),
            backtest=dict(fast=bt_fast, slow=bt_slow),
            equity_pct=None if pd.isna(S.iloc[-1]) else round(float(np.clip(50 + 50 * S.iloc[-1], 0, 100))),
            regime=None if pd.isna(regime.iloc[-1]) else str(regime.iloc[-1]),
            confidence=("低" if (diag.get("combo") or {}).get("ic") is None or ((diag.get("combo") or {}).get("ic") or -9) < 0.05
                        else ("高" if ((diag.get("combo") or {}).get("ic") or 0) >= 0.1 else "中")),
            diag=diag,
        ))

    # 战术权重：快频 > 0.10 才入选，权重 ∝ (快频 − 0.10)；都不达标则 100% 现金
    TH = 0.10
    fs = [(r["key"], r["scores"]["fast"]) for r in results]
    conf = {r["key"]: r.get("confidence") for r in results}
    tw = {k: (round(min(40.0, max(0.0, ((v if v is not None else -9) - TH) * 100)), 1)
              if conf.get(k) != "低" else 0.0) for k, v in fs}
    cash = round(100 - sum(tw.values()), 1)

    payload = dict(
        asof=m["date"].max().strftime("%Y-%m-%d"),
        indices=[dict(r, tactic_weight=tw.get(r["key"])) for r in results],
        market_env=env, tactic_cash=cash, tactic_threshold=TH,
        method=dict(horizons=list(HZ.keys()), dims=DIM_CN,
                    position="战略权益仓位 = 50% + 50% × 慢频分（限制 0–100%）",
                    tactic="战术权重 = max(0, 快频分 − 0.10) × 100，单个指数上限 40%；置信度为低的指数不参与；其余为现金"),
    )

    def clean(o):
        if isinstance(o, dict):
            return {k: clean(v) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return [clean(v) for v in o]
        if isinstance(o, pd.Series):
            return [clean(v) for v in o.tolist()]
        if isinstance(o, (np.floating,)):
            return float(o)
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.bool_,)):
            return bool(o)
        return o

    with open(OUT, "w", encoding="utf-8") as f:
        f.write("/* generated by src/build_indexsix.py */\n")
        f.write("window.WAW.sixdim=")
        json.dump(clean(payload), f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")
    print("V2 %s：%d 个指数" % (payload["asof"], len(results)))
    for r in results:
        print("  %-6s 快 %+.2f 慢 %+.2f 综合 %+.2f 权益仓位 %s%% 状态 %s 覆盖 %.0f%%" % (
            r["name"], r["scores"]["fast"] or 0, r["scores"]["slow"] or 0, r["scores"]["combined"] or 0,
            r["equity_pct"], r["state"]["key"], r["scores"]["coverage"] * 100))
    print("→ %s（%.0f KB）" % (OUT, os.path.getsize(OUT) / 1024))


if __name__ == "__main__":
    main()
