# -*- coding: utf-8 -*-
"""大类资产策略引入「风格指数/风格ETF」可行性离线评估（不修改线上脚本与网站数据）。

评估内容：
  1. 主要风格 ETF 近 10 年风险收益与相关性（红利、红利低波、价值、成长、质量、自由现金流、央企）；
  2. 复用 build_alloc.py 完全相同的截面打分（52周RPS + 低波 + 距高点 + PE分位）+ Top2 缓冲 + 沪深300闸门，
     对比不同资产池组合的表现；
  3. 纳指 QDII 高溢价的实盘影响测算。
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, CACHE_DIR, DATA_DIR, APP_DATA  # noqa: E402
import build_alloc as BA  # noqa: E402

STYLE_ETFS = {
    "上证红利": "510880.SH",
    "红利低波": "512890.SH",
    "红利低波100": "515100.SH",
    "180价值": "510030.SH",
    "深证成长": "159906.SZ",
    "创业板成长": "159967.SZ",
    "央企50": "510060.SH",
    "500质量成长": "159606.SZ",
    "中证质量": "159758.SZ",
    "自由现金流": "159201.SZ",
}


def backtest_pool(pw, panel, eq_cols, gate_fast, start):
    ret = pw.pct_change()
    rps = pw.pct_change(BA.RPS_N).rank(axis=1, pct=True) - 0.5
    dd156 = pw / pw.rolling(156, min_periods=52).max() - 1
    vol13 = ret.rolling(13).std() * np.sqrt(52)
    cols = list(pw.columns)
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
    buffer = BA.TOP_N + 2
    cur_holds, holds_list = [], []
    for d in score.index:
        avail = rank.loc[d].dropna()
        if len(avail) >= 1:
            cur_holds = [c for c in cur_holds if c in avail.index and avail[c] <= buffer]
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
    w = hold.div(hold.sum(axis=1).replace(0, np.nan), axis=0)
    w_l = w.shift(1)
    turnover = (w_l - w_l.shift(1)).abs().sum(axis=1) / 2
    port = (w_l * ret).sum(axis=1) - turnover * BA.COST * 2

    gpos = pd.Series(np.where(gate_fast >= 0, 1.0, np.where(gate_fast >= -0.5, 0.5, 0.0)),
                     index=gate_fast.index).shift(1).reindex(w_l.index).fillna(1.0)
    weq = w_l[eq_cols].mul(gpos, axis=0)
    blocked = w_l[eq_cols].mul(1 - gpos, axis=0).sum(axis=1)
    alt_cols = [c for c in cols if c not in eq_cols]
    cg = pd.read_csv(os.path.join(DATA_DIR, "alt_etf_daily.csv"), usecols=["ts_code", "trade_date", "pct_chg"])
    cg = cg[cg.ts_code == BA.CASH_CODE].drop_duplicates("trade_date")
    cash_r = (1 + cg.set_index("trade_date")["pct_chg"].astype(float).fillna(0) / 100).cumprod() \
        .reindex(pd.to_datetime(cg["trade_date"])).resample("W-FRI").last().reindex(w_l.index).ffill().pct_change().fillna(0)
    gated = ((weq * ret[eq_cols]).sum(axis=1) + (w_l[alt_cols] * ret[alt_cols]).sum(axis=1)
             + blocked * cash_r - turnover * BA.COST * 2).dropna()
    gated = gated[gated.index >= start]
    port = port[port.index >= start]
    return port, gated, holds_list[-1]


def main():
    wd = pd.read_parquet(BA.PANEL).index
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    px = px[px > 0]
    etf = pd.read_csv(os.path.join(DATA_DIR, "alt_etf_daily.csv"), usecols=["ts_code", "trade_date", "pct_chg"])
    etf["trade_date"] = pd.to_datetime(etf["trade_date"].astype(str))
    panel = pd.read_parquet(BA.PANEL)
    gate = pd.read_parquet(os.path.join(CACHE_DIR, "fast_hs300.parquet"))["fast"].reindex(wd)

    cols = {c: px[c].resample("W-FRI").last().reindex(wd).ffill() for c in BA.EQ}
    for n, code in {**BA.FALLBACK_ALT, **STYLE_ETFS}.items():
        g = etf[etf.ts_code == code].drop_duplicates("trade_date").sort_values("trade_date")
        nav = (1 + g.set_index("trade_date")["pct_chg"].astype(float).fillna(0) / 100).cumprod()
        cols[n] = nav.resample("W-FRI").last().reindex(wd)
    sv = pd.read_csv(os.path.join(APP_DATA, "silver_daily.csv"), parse_dates=["date"]).set_index("date")["close"]
    cols["白银"] = pd.to_numeric(sv, errors="coerce").resample("W-FRI").last().reindex(wd).ffill()
    pw_all = pd.DataFrame(cols)
    start = wd[-1] - pd.Timedelta(days=365 * 10)

    print("=== 1. 风格 ETF 近 10 年（或上市以来）风险收益 ===")
    ret_all = pw_all.pct_change()
    for n in ["沪深300", "创业板指", "纳指ETF", "黄金ETF"] + list(STYLE_ETFS.keys()):
        r = ret_all[n].loc[start:].dropna()
        if len(r) < 60:
            continue
        p = BA.perf(r)
        first = pw_all[n].loc[start:].first_valid_index()
        print("  %-8s 起始 %s ｜ 年化 %+6.1f%% ｜ 夏普 %5.2f ｜ 回撤 %6.1f%%" % (
            n, str(first.date())[:7], p["cagr"], p["sharpe"] or 0, p["mdd"]))

    base_pool = BA.EQ + list(BA.FALLBACK_ALT) + ["白银"]
    configs = [
        ("0. 当前线上池（11资产）", base_pool, BA.EQ),
        ("1. +红利/价值/成长/现金流（15资产）", base_pool + ["上证红利", "180价值", "创业板成长", "自由现金流"], BA.EQ),
        ("2. 风格替换宽基（去掉中证2000/1000，加红利低波/180价值/创业板成长）",
         ["沪深300", "上证50", "创业板指", "科创50", "中证500", "上证红利", "红利低波", "180价值", "创业板成长"]
         + list(BA.FALLBACK_ALT) + ["白银"], ["沪深300", "上证50", "创业板指", "科创50", "中证500"]),
        ("3. 无纳指·纯境内风格池（红利低波+创业板成长+科创50 替代纳指）",
         [c for c in base_pool if c != "纳指ETF"] + ["红利低波", "创业板成长"], BA.EQ + ["红利低波", "创业板成长"]),
        ("4. 无纳指·风格作防御资产（红利低波/180价值不受A股闸门清零）",
         [c for c in base_pool if c != "纳指ETF"] + ["红利低波", "180价值"], BA.EQ),
        ("5. 双风格池（红利低波+自由现金流作防御，成长+创业板成长进攻）",
         ["沪深300", "上证50", "创业板指", "科创50", "中证500", "上证红利", "180价值", "创业板成长"]
         + ["黄金ETF", "国债ETF", "红利低波", "自由现金流", "白银"], ["沪深300", "上证50", "创业板指", "科创50", "中证500", "创业板成长"]),
    ]
    print("\n=== 2. 同一套 Top2 + 闸门规则下的资产池对比（近 10 年）===")
    print("%-48s | %9s %9s %7s %7s" % ("资产池方案", "满仓年化/回撤", "闸门年化", "夏普", "闸门回撤"))
    for label, pool, eqs in configs:
        pw = pw_all[pool].copy()
        # 上市不足 3 年的风格 ETF 在上市前保持 NaN（自动不参与排名）
        port, gated, last_h = backtest_pool(pw, panel, eqs, gate, start)
        p1, p2 = BA.perf(port), BA.perf(gated)
        print("%-48s | %+5.1f%% / %5.1f%% | %+7.2f%% | %5.2f | %6.1f%%  当前:%s" % (
            label, p1["cagr"], p1["mdd"], p2["cagr"], p2["sharpe"] or 0, p2["mdd"], "+".join(last_h)))

    print("\n=== 3. 纳指 QDII 高溢价对实盘的潜在拖累 ===")
    prem = 16.5
    print("当前纳指ETF(513390.SH) 20日平均溢价 +%.1f%%：若以 50%% 仓位在 +%.1f%% 溢价买入，未来溢价回归 0 时，组合净值将额外损失约 %.1f 个百分点（未体现在历史回测中）。" % (prem, prem, prem * 0.5))


if __name__ == "__main__":
    main()
