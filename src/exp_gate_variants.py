# -*- coding: utf-8 -*-
"""风格指数入池后「闸门口径」对照实验（离线，只读 web/ 数据，不写网站文件）。

变体：
  V0  现状：沪深300 周度快频分 ≥0 满仓权益 / <0 清零（所有 A 股腿统一）
  V1  无闸门
  V2  红利低波豁免闸门（只对 创成长/创业板指/中证1000 上闸门）
  V3a 合成闸门（6 个六维指数快频分等权）
  V3b 合成闸门（沪深300/中证500/中证1000/创业板指 等权）
  V4  各自六维分映射：红利低波←沪深300、创成长←创业板指、创业板指←创业板指、中证1000←中证1000
  V5  三级闸门（沪深300：≥0 满仓 / −0.5~0 半仓 / <−0.5 清零）
  V5b 三级 + 红利低波豁免
"""
import os
import sys
import json
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, CACHE_DIR, DATA_DIR, APP_DATA  # noqa: E402
import build_alloc as BA  # noqa: E402

EQ = BA.EQ
ALT = list(BA.ALT) + ["白银"]


def build_universe():
    panel = pd.read_parquet(BA.PANEL)
    wd = panel.index
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    px = px[px > 0]
    cols = {c: px[c].resample("W-FRI").last().reindex(wd).ffill() for c in BA.LOCAL_IDX + ["沪深300"]}
    etf = pd.read_csv(os.path.join(DATA_DIR, "alt_etf_daily.csv"),
                      usecols=["ts_code", "trade_date", "close", "pct_chg"])
    etf["trade_date"] = pd.to_datetime(etf["trade_date"].astype(str))
    extra_pq = os.path.join(CACHE_DIR, "selected_etf_daily.parquet")
    extra_etf = None
    if os.path.exists(extra_pq):
        extra_etf = pd.read_parquet(extra_pq, columns=["ts_code", "trade_date", "close", "pct_chg"])
        extra_etf["trade_date"] = pd.to_datetime(extra_etf["trade_date"].astype(str))
    for n, code in BA.ALT.items():
        r = BA.load_etf_ret(etf, extra_etf, code, BA.FALLBACK_ALT[n])
        nav = (1 + r.fillna(0)).cumprod()
        cols[n] = nav.resample("W-FRI").last().reindex(wd).ffill()
    sv = pd.read_csv(os.path.join(APP_DATA, "silver_daily.csv"),
                     parse_dates=["date"]).set_index("date")["close"]
    cols["白银"] = pd.to_numeric(sv, errors="coerce").resample("W-FRI").last().reindex(wd).ffill()
    for n, s in BA.load_style_weekly(wd, etf, extra_etf).items():
        cols[n] = s
    prem_last, prem20 = BA.load_nasdaq_prem(wd)
    cash_r = (1 + BA.load_etf_ret(etf, extra_etf, BA.CASH_CODE, "511360.SH").fillna(0)).cumprod()
    cash_r = cash_r.resample("W-FRI").last().reindex(wd).ffill().pct_change().fillna(0)
    return wd, pd.DataFrame(cols), prem20, cash_r


def build_picks(pw, prem20, wd):
    """复刻线上 L2 打分与 Top2/缓冲/纳指溢价过滤（与 build_alloc 一致，3 因子）"""
    universe = EQ + ALT
    rps = pw[universe].pct_change(BA.RPS_N).rank(axis=1, pct=True) - 0.5
    dd156 = pw[universe] / pw[universe].rolling(156, min_periods=52).max() - 1
    vol13 = pw[universe].pct_change().rolling(13).std() * np.sqrt(52)
    parts = [BA.cs_z(rps), BA.cs_z(vol13) * -1, BA.cs_z(dd156)]
    tot = cnt = None
    for p in parts:
        tot = p.fillna(0) if tot is None else tot + p.fillna(0)
        cnt = p.notna().astype(int) if cnt is None else cnt + p.notna().astype(int)
    score = tot / cnt.replace(0, np.nan)
    score[cnt < 3] = np.nan
    score = score.where(score.notna().sum(axis=1) >= 5)
    blocked = (prem20.shift(1) > BA.QDII_PREM_TH).reindex(wd).fillna(False)
    score.loc[blocked, "纳指ETF"] = np.nan

    top_n, buf = 2, 2 + 2
    rank = score.rank(axis=1, ascending=False)
    cur, holds = [], []
    for d in score.index:
        avail = rank.loc[d].dropna()
        if len(avail) >= 1:
            cur = [c for c in cur if c in avail.index and avail[c] <= buf]
            for c in avail.sort_values().index:
                if len(cur) >= top_n:
                    break
                if c not in cur:
                    cur.append(c)
        holds.append(list(cur))
    hold = pd.DataFrame(0.0, index=score.index, columns=universe)
    for d, hs in zip(score.index, holds):
        for c in hs:
            hold.loc[d, c] = 1.0
    w_l = hold.div(hold.sum(axis=1).replace(0, np.nan), axis=0).shift(1)
    return w_l, universe


def _level(s, three=False):
    s = s.astype(float)
    if three:
        return pd.Series(np.where(s >= 0, 1.0, np.where(s >= -0.5, 0.5, 0.0)), index=s.index)
    return (s >= 0).astype(float)


def gate_frames(wd, three=False):
    f300 = pd.read_parquet(os.path.join(CACHE_DIR, "fast_hs300.parquet"))["fast"].reindex(wd)
    fall = pd.read_parquet(os.path.join(CACHE_DIR, "fast_all_indices.parquet")).reindex(wd)
    comp6 = fall.mean(axis=1)
    comp4 = fall[["沪深300", "中证500", "中证1000", "创业板指"]].mean(axis=1)
    g = {}
    g["V0"] = _level(f300, three).shift(1)
    g["V1"] = pd.Series(1.0, index=wd, name="g")
    g["V2"] = _level(f300, three).shift(1)
    g["V3a"] = _level(comp6, three).shift(1)
    g["V3b"] = _level(comp4, three).shift(1)
    # V4: 每个 A 股腿用自己的（或映射的）六维分
    mp = {"红利低波": "沪深300", "创成长": "创业板指", "创业板指": "创业板指", "中证1000": "中证1000"}
    v4 = pd.DataFrame({leg: _level(fall[src], three).shift(1) for leg, src in mp.items()})
    g["V4"] = v4
    return g, f300, fall


def run_variant(pw, w_l, gates, eq_cols, exempt=(), start=None):
    """gates: Series（对全部 eq_cols 生效）或 DataFrame（逐腿）。返回净值序列与统计。"""
    universe = list(w_l.columns)
    g = gates.reindex(w_l.index)
    if isinstance(g, pd.DataFrame):
        gdf = g.reindex(columns=eq_cols).fillna(1.0)
    else:
        gdf = pd.DataFrame({c: g for c in eq_cols})
    for c in exempt:
        if c in gdf.columns:
            gdf[c] = 1.0
    ret = pw.pct_change()
    wa = w_l.copy()
    for c in eq_cols:
        wa[c] = w_l[c] * gdf[c].reindex(w_l.index).fillna(1.0)
    blocked = (w_l[eq_cols].fillna(0) * (1 - gdf.reindex(w_l.index).reindex(columns=eq_cols).fillna(1.0))).sum(axis=1)
    turn = (wa.fillna(0).sub(wa.fillna(0).shift(1)).abs().sum(axis=1) + blocked.diff().abs().fillna(0)) / 2
    cash_r_loc = CASH_R.reindex(w_l.index).fillna(0)
    port = (wa[universe].fillna(0) * ret[universe].reindex(w_l.index)).sum(axis=1) + blocked * cash_r_loc - turn * BA.COST * 2
    port = port.dropna()
    if start is not None:
        port = port[port.index >= start]
    return port, gdf, turn, blocked


def wa_last(w_l, gdf, blocked):
    """最新一期的实际持仓（含闸门切到短融的部分）"""
    d = w_l.index[-1]
    row = w_l.loc[d]
    lst = []
    for c in w_l.columns:
        w = float(row[c]) if pd.notna(row[c]) else 0.0
        if w <= 1e-9:
            continue
        if c in gdf.columns:
            w = w * float(gdf.loc[d, c])
        if w > 1e-9:
            lst.append("%s %.0f%%" % (c, w * 100))
    b = float(blocked.loc[d]) if d in blocked.index else 0.0
    if b > 1e-9:
        lst.append("短融 %.0f%%" % (b * 100))
    return " + ".join(lst)


def stat(port):
    p = BA.perf(port)
    calmar = (p["cagr"] / abs(p["mdd"])) if p["mdd"] else 0
    return p["cagr"], p["sharpe"], p["mdd"], calmar


def main():
    global CASH_R
    wd, pw, prem20, cash_r = build_universe()
    CASH_R = cash_r
    w_l, universe = build_picks(pw, prem20, wd)
    gb, f300, fall = gate_frames(wd)
    g3, _, _ = gate_frames(wd, three=True)
    variants = [
        ("V0 现状：沪深300 二值", gb["V0"], (), None),
        ("V1 无闸门", None, (), None),
        ("V2 红利低波豁免（沪深300 二值）", gb["V2"], ("红利低波",), None),
        ("V3a 合成闸门 6 指数等权", gb["V3a"], (), None),
        ("V3b 合成闸门 4 指数等权", gb["V3b"], (), None),
        ("V4 各自六维分映射", gb["V4"], (), None),
        ("V5 三级闸门（沪深300）", g3["V0"], (), None),
        ("V5b 三级 + 红利低波豁免", g3["V0"], ("红利低波",), None),
    ]
    ends = wd[-1]
    windows = [("10 年", ends - pd.Timedelta(days=365 * 10)),
               ("5 年", ends - pd.Timedelta(days=365 * 5)),
               ("3 年（近端 OOS）", ends - pd.Timedelta(days=365 * 3))]
    # 基准
    r300 = pw["沪深300"].pct_change()
    out = {}
    for wname, start in windows:
        print("\n=== %s（%s ~ %s）===" % (wname, str(start.date()), str(ends.date())))
        print("%-34s | %8s %8s %7s %7s | %8s %8s | %s" %
              ("口径", "年化", "夏普", "回撤", "卡玛", "换手/年", "闸门关%", "最新持仓"))
        rows = []
        for label, gates, exempt, _ in variants:
            if gates is None:
                # 无闸门：g=1 全体
                g_all = pd.Series(1.0, index=wd)
                port, gdf, turn, blocked = run_variant(pw, w_l, g_all, EQ, (), start)
            else:
                port, gdf, turn, blocked = run_variant(pw, w_l, gates, EQ, exempt, start)
            cagr, sharpe, mdd, calmar = stat(port)
            off = float((gdf.min(axis=1) < 1).mean()) * 100 if isinstance(gdf, pd.DataFrame) else 0
            last = wa_last(w_l, gdf, blocked)
            rows.append(dict(label=label, cagr=cagr, sharpe=sharpe, mdd=mdd, calmar=calmar,
                             turn=float(turn.reindex(port.index).mean() * 52), off=off, last=last))
            print("%-34s | %+7.1f%% %7.2f %6.1f%% %7.2f | %7.1f %7.1f%% | %s" %
                  (label, cagr, sharpe or 0, mdd, calmar, turn.reindex(port.index).mean() * 52, off, last))
        out[wname] = rows
    # 基准对照
    for wname, start in windows:
        r = r300[r300.index >= start].dropna()
        p = BA.perf(r)
        print("  沪深300 基准 %s: 年化 %+.1f%% 回撤 %.1f%% 夏普 %.2f" % (wname, p["cagr"], p["mdd"], p["sharpe"] or 0))
    json.dump(out, open(os.path.join(ROOT, "src", "_exp_gate_variants.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("\n结果已写入 src/_exp_gate_variants.json（未动 web/）")


if __name__ == "__main__":
    main()
