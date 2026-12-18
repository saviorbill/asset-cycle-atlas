# -*- coding: utf-8 -*-
"""长历史风格指数（2005–2026）替代宽基指数的回测评估（离线，不改线上网站与策略）。

风格指数（Tushare index_daily，价格指数，未含股息再投资，对红利类偏保守）：
  中证红利 000922.CSI / 红利低波 H30269.CSI / 国证成长 399372.SZ / 国证价值 399371.SZ /
  创成长 399296.SZ / 巨潮小盘 399316.SZ / 国证自由现金流 980081.CNI / 质量成长 931052.CSI
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, CACHE_DIR, DATA_DIR, APP_DATA  # noqa: E402
import build_alloc as BA  # noqa: E402
import update_tushare as ut  # noqa: E402
import exp_alloc_style_pool as X  # noqa: E402

STYLE_IDX = {
    "中证红利": "000922.CSI",
    "红利低波": "H30269.CSI",
    "国证成长": "399372.SZ",
    "国证价值": "399371.SZ",
    "创成长": "399296.SZ",
    "巨潮小盘": "399316.SZ",
    "自由现金流": "980081.CNI",
    "质量成长": "931052.CSI",
}
CACHE_FP = os.path.join(CACHE_DIR, "style_indices_daily.parquet")
BASIC_FP = os.path.join(CACHE_DIR, "style_indices_dailybasic.parquet")


def load_style_data():
    pro = ut.get_pro()
    if os.path.exists(CACHE_FP):
        px = pd.read_parquet(CACHE_FP)
    else:
        px = pd.DataFrame()
    frames = [px] if len(px) else []
    for nm, code in STYLE_IDX.items():
        sub = px[px["ts_code"] == code] if len(px) else pd.DataFrame()
        start = "20050101" if sub.empty else (pd.Timestamp(str(sub["trade_date"].max())) + pd.Timedelta(days=1)).strftime("%Y%m%d")
        df = ut.call(pro, "index_daily", ts_code=code, start_date=start, end_date="20261218")
        if df is not None and len(df):
            df["name"] = nm
            frames.append(df[["ts_code", "name", "trade_date", "close", "pct_chg"]])
    if frames:
        px = pd.concat(frames, ignore_index=True).drop_duplicates(["ts_code", "trade_date"], keep="last")
        px.to_parquet(CACHE_FP, index=False)

    if os.path.exists(BASIC_FP):
        bs = pd.read_parquet(BASIC_FP)
    else:
        bs = pd.DataFrame()
    bframes = [bs] if len(bs) else []
    for nm in ["中证红利", "国证价值", "国证成长"]:
        code = STYLE_IDX[nm]
        sub = bs[bs["ts_code"] == code] if len(bs) else pd.DataFrame()
        start = "20050101" if sub.empty else (pd.Timestamp(str(sub["trade_date"].max())) + pd.Timedelta(days=1)).strftime("%Y%m%d")
        df = ut.call(pro, "index_dailybasic", ts_code=code, start_date=start, end_date="20261218")
        if df is not None and len(df):
            df["name"] = nm
            bframes.append(df)
    if bframes:
        bs = pd.concat(bframes, ignore_index=True).drop_duplicates(["ts_code", "trade_date"], keep="last")
        bs.to_parquet(BASIC_FP, index=False)
    return px, bs


def run_variant(pw, panel, eq_cols, gate_fast, start, exempt_cols=()):
    """复用线上打分；exempt_cols 中的防御风格不受沪深300闸门清零。"""
    cols = list(pw.columns)
    gated_eqs = [c for c in eq_cols if c not in exempt_cols]
    ret = pw.pct_change()
    rps = pw.pct_change(BA.RPS_N).rank(axis=1, pct=True) - 0.5
    dd156 = pw / pw.rolling(156, min_periods=52).max() - 1
    vol13 = ret.rolling(13).std() * np.sqrt(52)
    parts = [BA.cs_z(rps).reindex(columns=cols), BA.cs_z(vol13).reindex(columns=cols) * -1,
             BA.cs_z(dd156).reindex(columns=cols)]
    pe_cols = [c for c in panel.columns if c.startswith("pe_pct_") and c[7:] in cols]
    if pe_cols:
        pe = panel[pe_cols].copy()
        pe.columns = [c[7:] for c in pe_cols]
        parts.append((BA.cs_z(pe) * -1).reindex(columns=cols))
    tot = cnt = None
    for p in parts:
        tot = p.fillna(0) if tot is None else tot + p.fillna(0)
        cnt = p.notna().astype(int) if cnt is None else cnt + p.notna().astype(int)
    score = tot / cnt.replace(0, np.nan)
    score[cnt < 3] = np.nan
    score = score.where(score.notna().sum(axis=1) >= 5)

    rank = score.rank(axis=1, ascending=False)
    cur_holds, holds_list = [], []
    for d in score.index:
        avail = rank.loc[d].dropna()
        if len(avail) >= 1:
            cur_holds = [c for c in cur_holds if c in avail.index and avail[c] <= BA.TOP_N + 2]
            for c in avail.sort_values().index:
                if len(cur_holds) >= BA.TOP_N:
                    break
                if c not in cur_holds:
                    cur_holds.append(c)
        holds_list.append(list(cur_holds))
    hold = pd.DataFrame(0.0, index=score.index, columns=cols)
    for d, hs in zip(score.index, holds_list):
        for c in hs:
            hold.loc[d, c] = 1.0
    w_l = hold.div(hold.sum(axis=1).replace(0, np.nan), axis=0).shift(1)
    turnover = (w_l - w_l.shift(1)).abs().sum(axis=1) / 2

    cg = pd.read_csv(os.path.join(DATA_DIR, "alt_etf_daily.csv"), usecols=["ts_code", "trade_date", "pct_chg"])
    cg = cg[cg.ts_code == BA.CASH_CODE].drop_duplicates("trade_date")
    cash_r = (1 + cg.set_index("trade_date")["pct_chg"].astype(float).fillna(0) / 100).cumprod() \
        .reindex(pd.to_datetime(cg["trade_date"])).resample("W-FRI").last().reindex(w_l.index).ffill().pct_change().fillna(0)
    gpos = pd.Series(np.where(gate_fast >= 0, 1.0, np.where(gate_fast >= -0.5, 0.5, 0.0)),
                     index=gate_fast.index).shift(1).reindex(w_l.index).fillna(1.0)
    weq = w_l[gated_eqs].mul(gpos, axis=0)
    blocked = w_l[gated_eqs].mul(1 - gpos, axis=0).sum(axis=1)
    other = [c for c in cols if c not in gated_eqs]
    gated = ((weq * ret[gated_eqs]).sum(axis=1) + (w_l[other] * ret[other]).sum(axis=1)
             + blocked * cash_r - turnover * BA.COST * 2).dropna()
    return gated[gated.index >= start], holds_list


def main():
    wd = pd.read_parquet(BA.PANEL).index
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    px = px[px > 0]
    etf = pd.read_csv(os.path.join(DATA_DIR, "alt_etf_daily.csv"), usecols=["ts_code", "trade_date", "pct_chg"])
    etf["trade_date"] = pd.to_datetime(etf["trade_date"].astype(str))
    panel = pd.read_parquet(BA.PANEL)
    gate = pd.read_parquet(os.path.join(CACHE_DIR, "fast_hs300.parquet"))["fast"].reindex(wd)

    sidx, sbasic = load_style_data()
    sidx["dt"] = pd.to_datetime(sidx["trade_date"].astype(str))
    spx = sidx.pivot(index="dt", columns="name", values="close").reindex(wd).ffill()

    cols = {c: px[c].resample("W-FRI").last().reindex(wd).ffill() for c in BA.EQ}
    for n, code in BA.FALLBACK_ALT.items():
        g = etf[etf.ts_code == code].drop_duplicates("trade_date").sort_values("trade_date")
        nav = (1 + g.set_index("trade_date")["pct_chg"].astype(float).fillna(0) / 100).cumprod()
        cols[n] = nav.resample("W-FRI").last().reindex(wd)
    sv = pd.read_csv(os.path.join(APP_DATA, "silver_daily.csv"), parse_dates=["date"]).set_index("date")["close"]
    cols["白银"] = pd.to_numeric(sv, errors="coerce").resample("W-FRI").last().reindex(wd).ffill()
    for n in STYLE_IDX:
        cols[n] = spx[n]
    pw_all = pd.DataFrame(cols)

    print("=== 风格指数长历史单资产表现（2008–2026，价格指数不含股息）===")
    ret_all = pw_all.pct_change()
    for n in ["沪深300", "中证500", "纳指ETF", "黄金ETF"] + list(STYLE_IDX.keys()):
        r = ret_all[n].loc["2008-01-01":].dropna()
        p = BA.perf(r)
        first = pw_all[n].loc["2008-01-01":].first_valid_index()
        print("  %-8s 起始 %s ｜ 年化 %+6.1f%% ｜ 夏普 %5.2f ｜ 回撤 %6.1f%%" % (
            n, str(first.date())[:7], p["cagr"], p["sharpe"] or 0, p["mdd"]))

    base = BA.EQ + list(BA.FALLBACK_ALT) + ["白银"]
    s5 = ["中证红利", "红利低波", "国证价值", "国证成长", "巨潮小盘"]
    pools = [
        ("0. 当前线上池（7宽基+金债纳银）", base, BA.EQ, ()),
        ("1. 纯风格替代宽基（5风格+金债纳银）", s5 + list(BA.FALLBACK_ALT) + ["白银"], s5, ()),
        ("2. 精简4风格（红利低波+国证成长+创成长+巨潮小盘+金债纳银）",
         ["红利低波", "国证成长", "创成长", "巨潮小盘"] + list(BA.FALLBACK_ALT) + ["白银"],
         ["红利低波", "国证成长", "创成长", "巨潮小盘"], ()),
        ("3. 5风格替代 + 红利低波豁免A股闸门", s5 + list(BA.FALLBACK_ALT) + ["白银"], s5, ("红利低波", "中证红利")),
        ("4. 4风格替代 + 红利低波豁免A股闸门",
         ["红利低波", "国证成长", "创成长", "巨潮小盘"] + list(BA.FALLBACK_ALT) + ["白银"],
         ["红利低波", "国证成长", "创成长", "巨潮小盘"], ("红利低波",)),
    ]
    for yrs in [20, 10]:
        start = wd[-1] - pd.Timedelta(days=365 * yrs)
        print("\n=== 近 %d 年组合回测（价格指数未计股息，红利类实际全收益约再 +3~4pp/年）===" % yrs)
        print("%-44s | %8s %8s %7s %8s | 当前持仓" % ("资产池", "年化", "回撤", "夏普", "卡玛"))
        for label, pool, eqs, ex in pools:
            g, hl = run_variant(pw_all[pool], panel, eqs, gate, start, ex)
            p = BA.perf(g)
            calmar = (p["cagr"] / abs(p["mdd"])) if p["mdd"] else 0
            print("%-44s | %+6.2f%% %6.1f%% %7.2f %8.2f | %s" % (
                label, p["cagr"], p["mdd"], p["sharpe"] or 0, calmar, "+".join(hl[-1])))

    print("\n=== 风格指数估值覆盖（index_dailybasic）===")
    if len(sbasic):
        sbasic["dt"] = pd.to_datetime(sbasic["trade_date"].astype(str))
        for nm, g in sbasic.groupby("name"):
            g = g.sort_values("dt")
            print("  %-8s %s ~ %s ｜ 最新 PE %.1f ｜ 股息率 %.2f%%" % (
                nm, str(g["dt"].min().date())[:7], str(g["dt"].max().date())[:7],
                float(g["pe_ttm"].iloc[-1]), float(g["dv_ttm"].iloc[-1])))


if __name__ == "__main__":
    main()
