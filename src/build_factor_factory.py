# -*- coding: utf-8 -*-
"""因子工厂：自动筛选候选指数因子 → web/factorlab.js

流程：
1. 用指数价格、ETF 份额/成交、指数估值（若有）构造约 28 个候选因子
2. 每个因子做 3 年滚动分位标准化，计算对 4 周 / 13 周前向收益的滚动 IC
3. 筛选：IC 均值、ICIR、近 2 年样本外 IC、与动量基线的增量 IC
4. 输出候选表与"挑战者"名单（不直接改六维分数，先观察）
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

OUT = os.path.join(ROOT, "web", "factorlab.js")
INDICES = ["沪深300", "中证500", "中证1000", "中证2000", "创业板指", "科创50"]
ETF_PAT = {
    "沪深300": "^沪深300指数", "中证500": "^中证500指数", "中证1000": "^中证1000指数",
    "中证2000": "^中证2000指数", "创业板指": "^创业板指数", "科创50": "^上证科创板50成份指数",
}
VAL_CODE = {"沪深300": "000300.SH", "中证500": "000905.SH", "中证1000": "000852.SH",
            "中证2000": "932000.CSI", "创业板指": "399006.SZ", "科创50": "000688.SH"}
MIN_IC = 0.03
MIN_ICIR = 0.15
MIN_INC = 0.01


def to_weekly(x, wd):
    s = x[~x.index.duplicated()].sort_index()
    return s.reindex(s.index.union(wd)).ffill().reindex(wd)


def zp(s, win=156):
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
    etf = pd.read_csv(os.path.join(DATA_DIR, "alt_etf_daily.csv"), usecols=["ts_code", "trade_date", "amount"])
    etf["trade_date"] = pd.to_datetime(etf["trade_date"].astype(str))
    shares, amount = {}, {}
    for k, cs in codes.items():
        sub = fs[fs.ts_code.isin(cs)]
        if len(sub):
            shares[k] = sub.groupby("trade_date")["fd_share"].sum()
        sub = etf[etf.ts_code.isin(cs)]
        if len(sub):
            amount[k] = sub.groupby("trade_date")["amount"].sum()
    return shares, amount


def load_pcr(wd):
    """金融期权 PCR 系列（周频）。数据 ml_data/opt_daily（update_tushare.py opt 增量维护）。
    返回 dict：
      pcr_vol / pcr_oi    全市场合计（SSE/SZSE/CFFEX）成交量、持仓量 PCR（认沽/认购）
      pcr_amt50           50ETF 期权成交额 PCR（天风口径：认购/认沽成交额的倒数）
      pcr_oi50            50ETF 期权持仓量 PCR 5 日均（华泰口径）
    """
    try:
        b = pd.read_parquet(os.path.join(DATA_DIR, "ml_data", "opt_basic", "opt_basic_all.parquet"),
                            columns=["ts_code", "call_put", "opt_code"])
        frames = []
        for f in sorted(glob.glob(os.path.join(DATA_DIR, "ml_data", "opt_daily", "*.parquet"))):
            frames.append(pd.read_parquet(f, columns=["ts_code", "trade_date", "vol", "amount", "oi"]))
        d = pd.concat(frames, ignore_index=True).merge(b, on="ts_code", how="inner")
        d["trade_date"] = pd.to_datetime(d["trade_date"].astype(str))
        g = d.groupby(["trade_date", "call_put"])[["vol", "oi"]].sum().unstack("call_put")
        pv = (g[("vol", "P")] / g[("vol", "C")]).replace([np.inf, -np.inf], np.nan)
        po = (g[("oi", "P")] / g[("oi", "C")]).replace([np.inf, -np.inf], np.nan)
        d50 = d[d.opt_code == "OP510050.SH"]
        g5 = d50.groupby(["trade_date", "call_put"])[["amount", "oi"]].sum().unstack("call_put")
        amt50 = (g5[("amount", "P")] / g5[("amount", "C")]).replace([np.inf, -np.inf], np.nan)
        oi50 = (g5[("oi", "P")] / g5[("oi", "C")]).replace([np.inf, -np.inf], np.nan).rolling(5).mean()
        return {"pcr_vol": to_weekly(pv, wd), "pcr_oi": to_weekly(po, wd),
                "pcr_amt50": to_weekly(amt50, wd), "pcr_oi50": to_weekly(oi50, wd)}
    except Exception as e:  # noqa: BLE001
        print("[warn] 期权 PCR 构建失败：", e)
        return None


def load_gp_candidates(wd, s300):
    """GP 候选（src/gp_factors.json，exp_gp_factors.py 产出）：
    表达式树求值后加入候选池，每周随工厂做完整三重检验（与人工因子同标准）。"""
    spec_path = os.path.join(ROOT, "src", "gp_factors.json")
    panel_path = os.path.join(APP_DATA, "cache", "factor_panel.parquet")
    if not (os.path.exists(spec_path) and os.path.exists(panel_path)):
        return []
    try:
        spec = json.load(open(spec_path, encoding="utf-8"))
        fpdf = pd.read_parquet(panel_path)
        ret = s300.pct_change()
        L = {}
        for c in fpdf.columns:
            v = pd.to_numeric(fpdf[c], errors="coerce")
            if v.notna().sum() > 300:
                L["fp_" + c] = v
        L.update({
            "mom4": s300 / s300.shift(4) - 1, "mom13": s300 / s300.shift(13) - 1,
            "mom26": s300 / s300.shift(26) - 1, "mom52": s300 / s300.shift(52) - 1,
            "dd52": s300 / s300.rolling(52).max() - 1,
            "dd156": s300 / s300.rolling(156, min_periods=52).max() - 1,
            "vol13": ret.rolling(13).std(), "ma52dev": s300 / s300.rolling(52).mean() - 1,
            "up20": (ret > 0).rolling(20).mean() - 0.5, "rev5": -(s300 / s300.shift(5) - 1),
            "range_pos13": (s300 - s300.rolling(13).min())
                           / (s300.rolling(13).max() - s300.rolling(13).min()).replace(0, np.nan) - 0.5,
        })

        def ev(n):
            if n[0] == "leaf":
                return L[n[1]]
            if n[0] == "bin":
                a, b = ev(n[2]), ev(n[3])
                return {"add": a + b, "sub": a - b, "mul": a * b,
                        "div": a / b.where(b.abs() > 1e-12)}[n[1]]
            c, w = ev(n[2]), n[3]
            if n[1] == "ts_mean":
                return c.rolling(w, min_periods=max(2, w // 2)).mean()
            if n[1] == "ts_std":
                return c.rolling(w, min_periods=max(2, w // 2)).std()
            if n[1] == "ts_delta":
                return c - c.shift(w)
            return c.rolling(w, min_periods=max(2, w // 2)).rank(pct=True)

        out = []
        for f in spec.get("factors", []):
            try:
                x = ev(f["tree"]) * f.get("sign", 1)
                out.append((f["id"], "GP", x))
            except Exception as e:  # noqa: BLE001
                print("[warn] GP 候选 %s 求值失败：%s" % (f.get("id"), e))
        return out
    except Exception as e:  # noqa: BLE001
        print("[warn] GP 候选加载失败：", e)
        return []


def _price_risk(name, wd):
    """广发价格风险：ROC5 与 BIAS20 各自 63 日历史位次，反向等权合成（风险高=弱）。日频构建转周频。"""
    try:
        px_d = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")[name].replace(0, np.nan)
        roc5 = px_d.pct_change(5)
        bias20 = px_d / px_d.rolling(20).mean() - 1
        risk = 0.5 * ((1 - roc5.rolling(63, min_periods=40).rank(pct=True))
                      + (1 - bias20.rolling(63, min_periods=40).rank(pct=True)))
        return to_weekly(risk, wd)
    except Exception:  # noqa: BLE001
        return None


def main():
    m = pd.read_parquet(os.path.join(APP_DATA, "cache", "market_daily.parquet"),
                        columns=["date", "total_mv", "amount", "concentration_top5"])
    m["date"] = pd.to_datetime(m["date"])
    wd = pd.Series(1, index=m["date"]).resample("W-FRI").last().index
    wd = wd[wd >= "2005-01-01"]
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    px = px[px > 0]
    shares, amount = load_etf()
    val = None
    vp = os.path.join(APP_DATA, "index_val.csv")
    if os.path.exists(vp):
        try:
            val = pd.read_csv(vp, parse_dates=["trade_date"])
        except Exception:
            val = None

    # 全 A 市场环境因子（对所有指数相同）
    mw = m.set_index("date").resample("W-FRI").last().reindex(wd)
    mkt = []
    _mp = os.path.join(APP_DATA, "cache", "margin_full.csv")
    if os.path.exists(_mp):
        mg = pd.read_csv(_mp, parse_dates=["trade_date"])
        margin_mv = to_weekly(mg.groupby("trade_date")["rzye"].sum(), wd) / (mw["total_mv"] * 1e4)
        mkt += [("mkt_margin", "CAP", margin_mv),
                ("mkt_margin_chg", "CAP", margin_mv / margin_mv.shift(4) - 1)]
    amount_mv = mw["amount"] / (mw["total_mv"] * 1e4)
    # 拼接 pre2016 面板：换手类因子历史拉长到 2005（与 build_indexsix 口径一致）
    _mp16 = os.path.join(APP_DATA, "cache", "market_daily_pre2016.parquet")
    if os.path.exists(_mp16):
        try:
            m05 = pd.read_parquet(_mp16, columns=["date", "total_mv", "amount"])
            m05["date"] = pd.to_datetime(m05["date"])
            mall = pd.concat([m05, m]).drop_duplicates("date").sort_values("date")
            amount_mv = to_weekly(mall.set_index("date")["amount"]
                                  / (mall.set_index("date")["total_mv"] * 1e4), wd)
        except Exception as e:  # noqa: BLE001
            print("[warn] pre2016 换手拼接失败：", e)
    conc = mw["concentration_top5"]
    mkt += [("mkt_amount", "SEN", -amount_mv),
            ("mkt_amount_chg", "SEN", amount_mv / amount_mv.shift(4) - 1),
            ("mkt_conc", "SEN", -conc),
            ("mkt_conc_chg", "SEN", conc - conc.shift(4))]
    # 期权 PCR（2026-12-06 接入）：方向不预设，由检验定
    pcr = load_pcr(wd)
    if pcr:
        mkt += [("pcr_vol", "SEN", pcr["pcr_vol"]),
                ("pcr_oi", "SEN", pcr["pcr_oi"]),
                ("pcr_vol_chg", "SEN", pcr["pcr_vol"] - pcr["pcr_vol"].shift(4)),
                ("pcr_amt50", "SEN", pcr["pcr_amt50"]),
                ("pcr_oi50", "SEN", pcr["pcr_oi50"])]
    # 主力资金净流入（天风口径：20 日日均 − 120 日日均，市值标准化）+ 两融短长增量差
    try:
        mf = pd.read_csv(os.path.join(DATA_DIR, "alt_moneyflow_tushare.csv"),
                         usecols=["trade_date", "buy_lg_amount", "sell_lg_amount",
                                  "buy_elg_amount", "sell_elg_amount"])
        mf["trade_date"] = pd.to_datetime(mf["trade_date"].astype(str))
        mf["main"] = (mf["buy_lg_amount"] + mf["buy_elg_amount"]
                      - mf["sell_lg_amount"] - mf["sell_elg_amount"])
        main_d = mf.groupby("trade_date")["main"].sum() * 1e4   # 万元 → 元
        mv_d = m.set_index("date")["total_mv"] * 1e4            # 万元 → 元
        main_d = (main_d / mv_d.reindex(main_d.index).ffill()).dropna()
        mkt += [("mf_main", "CAP", to_weekly(main_d.rolling(20).mean() - main_d.rolling(120).mean(), wd)),
                ("mf_main4", "CAP", to_weekly(main_d.rolling(20).mean(), wd))]
    except Exception as e:  # noqa: BLE001
        print("[warn] 主力资金因子构建失败：", e)
    if os.path.exists(_mp):
        rzye = mg.groupby("trade_date")["rzye"].sum().sort_index()
        drz = rzye.diff()
        mv_d2 = m.set_index("date")["total_mv"] * 1e4
        drz = (drz / mv_d2.reindex(drz.index).ffill()).dropna()
        mkt += [("margin_mom", "CAP", to_weekly(drz.rolling(20).mean() - drz.rolling(120).mean(), wd)),
                ("margin_mom_r", "CAP", to_weekly(-(drz.rolling(20).mean() - drz.rolling(120).mean()), wd))]
    # GP 挖掘候选（exp_gp_factors.py 产出；与人工因子同标准三重检验，dim=GP）
    if "沪深300" in px.columns:
        s300 = px["沪深300"].astype(float).resample("W-FRI").last().reindex(wd).ffill()
        mkt += load_gp_candidates(wd, s300)
    # AFG 中国宏观候选（2026-12-07 接入，桌面 xls 手动月更；月频数据披露滞后按 3 周保守 shift）
    _af = os.path.join(APP_DATA, "afg_macro_monthly.csv")
    if os.path.exists(_af):
        try:
            af = pd.read_csv(_af, parse_dates=["date"]).set_index("date")

            def afraw(col):
                return to_weekly(pd.to_numeric(af[col], errors="coerce").dropna(), wd).shift(3)

            if {"m1_yoy", "m2_yoy"} <= set(af.columns):
                m1, m2 = afraw("m1_yoy"), afraw("m2_yoy")
                mkt += [("m1m2_gap", "CAP", m1 - m2),
                        ("m1m2_gap_chg", "CAP", (m1 - m2).diff(52)),
                        ("m1_yoy_chg", "CAP", m1.diff(52))]
            if "sf_gov" in af.columns:
                gov12 = afraw("sf_gov").rolling(52, min_periods=26).sum()
                mkt += [("sf_gov12_chg", "POL", gov12.diff(52))]   # 财政发力强度（政府债融资 12 月滚动和变化）
            if {"ppi_yoy", "ppirm_yoy"} <= set(af.columns):
                mkt += [("ppi_margin", "BAS", afraw("ppi_yoy") - afraw("ppirm_yoy"))]  # 企业盈利前瞻剪刀差
        except Exception as e:  # noqa: BLE001
            print("[warn] AFG 宏观因子构建失败：", e)
    # 牛熊复盘常用指标：破净率、股息率、低价股占比、股债性价比（LPR 代理）
    try:
        pnl = pd.read_parquet(os.path.join(DATA_DIR, "panel_csi_all_full.parquet"),
                              columns=["date", "pb", "dv_ttm", "close"])
        pnl["date"] = pd.to_datetime(pnl["date"])
        g = pnl.assign(below=(pnl["pb"] < 1), lowp=(pnl["close"] < 5)).groupby("date").agg(
            below=("below", "mean"), dv=("dv_ttm", "median"), lowp=("lowp", "mean"))
        below_w = to_weekly(g["below"], wd)
        dv_w = to_weekly(g["dv"], wd)
        lowp_w = to_weekly(g["lowp"], wd)
        mkt += [("mkt_below1", "BAS", -below_w), ("mkt_dividend", "BAS", dv_w),
                ("mkt_lowprice", "SEN", lowp_w)]
        lp = pd.read_csv(os.path.join(DATA_DIR, "alt_lpr.csv"), parse_dates=["date"]).set_index("date")["1y"]
        lpr = to_weekly(pd.to_numeric(lp, errors="coerce"), wd)
        pe_med = mw["total_mv"] * 0 + pd.read_parquet(
            os.path.join(APP_DATA, "cache", "market_daily.parquet"), columns=["date", "pe_median"]
        ).set_index("date")["pe_median"].resample("W-FRI").last().reindex(wd).ffill()
        erp = (100.0 / pe_med) - lpr
        mkt += [("mkt_erp", "BAS", erp)]
    except Exception as e:
        print("[warn] 面板指标聚合失败：", e)

    rows = []
    for name in INDICES:
        if name not in px.columns:
            continue
        s = px[name].astype(float).resample("W-FRI").last().reindex(wd).ffill()
        ret = s.pct_change()
        vol13 = ret.rolling(13).std() * np.sqrt(52)
        vol52 = ret.rolling(52).std() * np.sqrt(52)
        am = to_weekly(amount[name], wd) if name in amount else None
        sh = to_weekly(shares[name], wd) if name in shares else None
        pe = pb = None
        if val is not None:
            sub = val[val.ts_code == VAL_CODE.get(name)]
            if len(sub) > 250:
                sub = sub.sort_values("trade_date").set_index("trade_date")
                pe = to_weekly(pd.to_numeric(sub["pe"], errors="coerce"), wd)
                pb = to_weekly(pd.to_numeric(sub["pb"], errors="coerce"), wd)

        feats = [
            ("mom4", "TEC", s / s.shift(4) - 1),
            ("mom13", "TEC", s / s.shift(13) - 1),
            ("mom26", "TEC", s / s.shift(26) - 1),
            ("mom52", "TEC", s / s.shift(52) - 1),
            ("rev1", "SEN", -(s / s.shift(1) - 1)),
            ("rev5", "SEN", -(s / s.shift(5) - 1)),
            ("vol13", "TEC", -vol13),
            ("vol_exp", "TEC", -(vol13 / vol52)),
            ("ma20d", "TEC", -(s / s.rolling(20).mean() - 1)),
            ("ma52d", "TEC", -(s / s.rolling(52).mean() - 1)),
            ("dd52", "TEC", s / s.rolling(52).max() - 1),
            ("dd156", "TEC", s / s.rolling(156).max() - 1),
            ("recovery", "TEC", s / s.rolling(52).min() - 1),
            ("up20", "SEN", (ret > 0).rolling(20).mean() - 0.5),
            ("skew26", "SEN", ret.rolling(26).skew()),
            ("maxret20", "SEN", -ret.rolling(20).max()),
            ("pvol26", "SEN", -(ret.rolling(26).corr(am.pct_change())) if am is not None else None),
            ("amount4", "SEN", -(am.rolling(4).sum() / am.rolling(52).sum()) if am is not None else None),
            ("amount13", "SEN", -(am.rolling(13).sum() / am.rolling(52).sum()) if am is not None else None),
            ("share4", "CAP", sh / sh.shift(4) - 1 if sh is not None else None),
            ("share13", "CAP", sh / sh.shift(13) - 1 if sh is not None else None),
            ("share26", "CAP", sh / sh.shift(26) - 1 if sh is not None else None),
            ("pe", "BAS", -pe if pe is not None else None),
            ("pe_chg", "BAS", -(pe / pe.shift(26) - 1) if pe is not None else None),
            ("pb", "BAS", -pb if pb is not None else None),
            ("mom_vol", "TEC", (s / s.shift(13) - 1) / vol13),
            ("mom_up", "TEC", (s / s.shift(13) - 1) + (ret > 0).rolling(13).mean()),
            # —— 结构类量价候选（2026-12-03）：与水平类因子相关性低，方向由检验定 ——
            ("vol_vol", "TEC", -vol13.rolling(13).std()),                       # 波动率的波动（稳态加分）
            ("downvol13", "SEN", -((ret.where(ret < 0, 0) ** 2).rolling(13).sum()
                                   / (ret ** 2).rolling(13).sum())),            # 下行波动占比（恐慌反向）
            ("range_pos13", "TEC", (s - s.rolling(13).min())
                                   / (s.rolling(13).max() - s.rolling(13).min()).replace(0, np.nan) - 0.5),  # 区间位置
            ("mom_accel", "TEC", (s / s.shift(4) - 1) - (s / s.shift(13) - 1)),  # 动量加速度
            ("amt_vol13", "SEN", -(am.pct_change().rolling(13).std()) if am is not None else None),  # 成交额波动
            # 广发"价格风险"指标（2026-12-09 评估后落地）：ROC5+BIAS20 的 63 日历史位次反向合成，
            # 方向取负（风险高=价格弱=因子低，正 IC 表示低价格风险看多）
            ("roc5_bias", "SEN", _price_risk(name, wd) * -1),
        ]
        feats = feats + mkt
        if am is not None:
            amr4 = am.rolling(4).sum() / am.rolling(52).sum()
            dip = (s / s.rolling(20).mean() - 1) < -0.08
            feats.append(("dip_etf", "TEC", dip.astype(float) * amr4))
        f4 = s.shift(-4) / s - 1
        f13 = s.shift(-13) / s - 1
        base = zp(s / s.shift(13) - 1)      # 增量检验的基线：13 周动量
        for fid, dim, ser in feats:
            if ser is None:
                continue
            z = zp(ser)
            if z.notna().sum() < 260:
                continue

            def screen(fwd, h):
                df = pd.concat([z, fwd], axis=1).dropna()
                df.columns = ["z", "f"]
                if len(df) < 260:
                    return None
                ic_all = df["z"].corr(df["f"], method="spearman")
                ic_roll = z.rolling(104, min_periods=52).corr(fwd).shift(h)
                icir = ic_roll.mean() / ic_roll.std() if ic_roll.std() > 0 else np.nan
                oos = ic_roll.iloc[-104:].mean()
                # 增量：对基线动量正交化后的 IC
                bdf = pd.concat([z, base], axis=1).dropna()
                bdf.columns = ["z", "b"]
                if len(bdf) > 104:
                    beta = bdf["z"].cov(bdf["b"]) / bdf["b"].var()
                    resid = bdf["z"] - beta * bdf["b"]
                    df2 = pd.concat([resid, fwd], axis=1).dropna()
                    df2.columns = ["r", "f"]
                    inc = df2["r"].corr(df2["f"], method="spearman") if len(df2) > 104 else np.nan
                else:
                    inc = np.nan
                return dict(ic=round(float(ic_all), 3),
                            icir=None if np.isnan(icir) else round(float(icir), 2),
                            oos=None if np.isnan(oos) else round(float(oos), 3),
                            inc=None if np.isnan(inc) else round(float(inc), 3))

            r4, r13 = screen(f4, 4), screen(f13, 13)
            if not r4 or not r13:
                continue
            ok = (abs(r4["ic"]) >= MIN_IC and (r4["icir"] or 0) >= MIN_ICIR and
                  (r4["oos"] or 0) * r4["ic"] > 0 and (r4["inc"] or 0) * r4["ic"] >= MIN_INC)
            rows.append(dict(index=name, id=fid, name=fid, dim=dim,
                             fast=r4, slow=r13, ok=bool(ok)))

    if not rows:
        print("没有可用因子")
        return
    df = pd.DataFrame(rows)
    agg = df.groupby(["id", "dim"]).agg(
        ic4=("fast", lambda x: round(float(np.mean([v["ic"] for v in x])), 3)),
        ic13=("slow", lambda x: round(float(np.mean([v["ic"] for v in x])), 3)),
        icir4=("fast", lambda x: round(float(np.mean([v["icir"] or 0 for v in x])), 2)),
        oos4=("fast", lambda x: round(float(np.mean([v["oos"] or 0 for v in x])), 3)),
        inc4=("fast", lambda x: round(float(np.mean([v["inc"] or 0 for v in x])), 3)),
        ok=("ok", lambda x: int(sum(bool(v) for v in x))),
        n=("index", "count"),
    ).reset_index()
    agg["verdict"] = np.where((agg["ic4"] >= MIN_IC) & (agg["oos4"] > 0) &
                              (agg["inc4"] >= 0.03) & (agg["ok"] >= 2),
                              "挑战者", np.where(agg["ic4"].abs() >= 0.02, "观察", "淘汰"))
    agg["vrank"] = agg["verdict"].map({"挑战者": 0, "观察": 1, "淘汰": 2})
    agg = agg.sort_values(["vrank", "ic4"], ascending=[True, False]).drop(columns=["vrank"])

    payload = dict(asof=m["date"].max().strftime("%Y-%m-%d"),
                   candidates=agg.to_dict(orient="records"),
                   thresholds=dict(min_ic=MIN_IC, min_icir=MIN_ICIR, min_inc=MIN_INC),
                   method="候选因子按 3 年滚动分位标准化；IC 为与未来 4/13 周收益的秩相关；增量 IC 为对 13 周动量正交化后的 IC；跨 6 个指数统计。")
    clean = json.loads(json.dumps(payload, ensure_ascii=False, default=lambda o: None))
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("/* generated by src/build_factor_factory.py */\n")
        f.write("window.WAW.factorlab=")
        json.dump(clean, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")
    print("因子 %d 个，挑战者 %d 个 → %s" % (
        len(agg), int((agg.verdict == "挑战者").sum()), OUT))
    for _, r in agg.head(12).iterrows():
        print("  %-10s %-6s IC4 %+.3f IC13 %+.3f ICIR %.2f OOS %+.3f 增量 %+.3f  %s" % (
            r["id"], r["dim"], r["ic4"], r["ic13"], r["icir4"], r["oos4"], r["inc4"], r["verdict"]))


if __name__ == "__main__":
    main()
