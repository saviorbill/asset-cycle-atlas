# -*- coding: utf-8 -*-
"""P1 · 市场闸门（L1）：预期类指标重构沪深300 持有/空仓信号 → web/gate.js

与旧六维快频分的区别：
- 预测项只用「预期类/资金类」指标（华泰 2021 结论：量价类与市场同步，只做状态温度计）；
- 方向不靠先验写死：每个因子用 expanding window IC 定方向（IC ≤ 0.02 停用），
  每 4 周重估一次，全程只用当时可见数据；
- 合成 = 活跃因子 z 分等权平均；规则 = 闸门分 ≥ 0 持有、< 0 空仓，信号滞后 1 周。

输出 web/gate.js：
  asof, score, hold, regime, detail[]（因子检验表）, backtest（分档+规则净值）,
  dist_score, fan_score, score_band（当前分档位的历史分布）
"""
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, CACHE_DIR  # noqa: E402

PANEL = os.path.join(CACHE_DIR, "factor_panel.parquet")
OUT = os.path.join(ROOT, "web", "gate.js")

# 预测因子。两组：
# - 预期/资金类（盘后数据）：政策、基差、两融、PCR、涨跌停、ETF 份额、估值、海外
# - 趋势/波动类：13 周动量、距 3 年高点、13 周波动（FINSABER：趋势识别是择时的主要来源；
#   华泰否定的只是换手/涨跌家数这类同步情绪，趋势不在其列）
PRED = ["marg_bal_chg4", "marg_buy_ratio4", "pcr_vol4", "pcr_oi", "if_basis4",
        "limit_ratio4", "limit_net4", "share4_300", "pol_f", "pe300_pct", "glb_f",
        "mom13_300", "dd156_沪深300", "vol13_300"]
CN = {
    "marg_bal_chg4": "融资余额 4 周变化", "marg_buy_ratio4": "融资买入占比（4 周均）",
    "pcr_vol4": "期权成交量 PCR（4 周均）", "pcr_oi": "期权持仓量 PCR",
    "if_basis4": "IF 主力基差率（4 周均）", "limit_ratio4": "涨停家数占比（4 周均）",
    "limit_net4": "净涨停家数（4 周均）", "share4_300": "ETF 份额 4 周变化",
    "pol_f": "政策事件脉冲", "pe300_pct": "沪深300 PE 分位", "glb_f": "全球风险因子",
    "mom13_300": "13 周动量", "dd156_沪深300": "距 3 年高点", "vol13_300": "13 周波动",
}
MIN_TRAIN = 156
STEP = 4
IC_FLOOR = 0.02


def zrank(s, win=156):
    return (s.rolling(win, min_periods=max(26, win // 4)).rank(pct=True) - 0.5) * 2


def expanding_weight(z, fwd):
    """expanding IC 定方向与权重：w = (|IC| − 0.02) × sign(IC)，每 4 周重估。
    反向因子（贴水、情绪过热）自动以负权重使用，不做先验写死。"""
    w = pd.Series(np.nan, index=z.index)
    for k in range(MIN_TRAIN, len(z), STEP):
        df = pd.concat([z.iloc[:k], fwd.iloc[:k]], axis=1).dropna()
        if len(df) < MIN_TRAIN:
            continue
        ic = df.iloc[:, 0].corr(df.iloc[:, 1], method="spearman")
        w.iloc[k:k + STEP] = 0.0 if np.isnan(ic) else np.sign(ic) * max(0.0, abs(ic) - IC_FLOOR)
    return w


def perf(x):
    nav = (1 + x).cumprod()
    yrs = len(x) / 52.0
    cagr = nav.iloc[-1] ** (1 / yrs) - 1 if yrs > 0 else np.nan
    vola = x.std() * np.sqrt(52)
    return dict(cagr=round(float(cagr) * 100, 1),
                sharpe=None if vola == 0 else round(float(x.mean() * 52 / vola), 2),
                mdd=round(float((nav / nav.cummax() - 1).min()) * 100, 1))


def main():
    panel = pd.read_parquet(PANEL)
    wd = panel.index
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    s = px["沪深300"].resample("W-FRI").last().reindex(wd).ffill()
    ret = s.pct_change()
    f4 = s.shift(-4) / s - 1
    f13 = s.shift(-13) / s - 1

    # 单因子：z 分 + expanding 权重（4 周与 13 周期限分别评估，决策用 4 周）
    Z = {c: zrank(panel[c]) for c in PRED if c in panel.columns}
    W4 = {c: expanding_weight(Z[c], f4) for c in Z}
    detail = []
    comp_parts = []
    for c in Z:
        z, w = Z[c], W4[c]
        df = pd.concat([z, f4, f13], axis=1).dropna()
        ic4 = round(float(df.iloc[:, 0].corr(df.iloc[:, 1], method="spearman")), 3) if len(df) > 60 else None
        ic13 = round(float(df.iloc[:, 0].corr(df.iloc[:, 2], method="spearman")), 3) if len(df) > 60 else None
        active = float((w != 0).sum() / max(1, w.notna().sum()))
        last_w = w.iloc[-1]
        detail.append(dict(id=c, name=CN.get(c, c), ic4=ic4, ic13=ic13,
                           active=round(active, 2),
                           w=None if pd.isna(last_w) else round(float(last_w), 3),
                           z=None if pd.isna(z.iloc[-1]) else round(float(z.iloc[-1]), 2),
                           status="停用" if (pd.isna(last_w) or last_w == 0) else ("正向" if last_w > 0 else "反向")))
        comp_parts.append(z * w)

    Wdf = pd.DataFrame({c: W4[c] for c in Z})
    Zdf = pd.DataFrame(Z)
    n_act = (Wdf != 0).sum(axis=1)
    G = (Zdf * Wdf).sum(axis=1) / Wdf.abs().sum(axis=1).replace(0, np.nan)
    G[n_act < 3] = np.nan

    # 回测：≥0 持有，信号滞后 1 周，近 10 年
    pos = (G >= 0).astype(float).shift(1)
    rule = (ret * pos).dropna()
    rule = rule[rule.index >= rule.index[-1] - pd.Timedelta(days=365 * 10)]
    bench = ret.reindex(rule.index).dropna()
    df = pd.concat([G, f4], axis=1).dropna()
    df10 = df[df.index >= df.index[-1] - pd.Timedelta(days=365 * 10)]
    ic4 = round(float(df10.iloc[:, 0].corr(df10.iloc[:, 1], method="spearman")), 3)
    df13 = pd.concat([G, f13], axis=1).dropna()
    df13 = df13[df13.index >= df13.index[-1] - pd.Timedelta(days=365 * 10)]
    ic13 = round(float(df13.iloc[:, 0].corr(df13.iloc[:, 1], method="spearman")), 3)
    q = pd.qcut(df10.iloc[:, 0], 5, labels=False, duplicates="drop")
    bands = []
    for b in range(5):
        sel = df10[q == b].iloc[:, 1]
        if len(sel) < 10:
            continue
        bands.append(dict(label=["极弱", "偏弱", "中性", "偏强", "极强"][b],
                          n=int(len(sel)), mean=round(float(sel.mean()) * 100, 1),
                          win=round(float((sel > 0).mean()) * 100, 1)))
    tail = rule.index[-260:]

    # 当前分档位历史分布（与 sixdim 同口径）
    gsc = G.dropna()
    gsc = gsc[gsc.index >= gsc.index[-1] - pd.Timedelta(days=365 * 10)]
    dist_score, fan_score, score_band = {}, {k: [] for k in ("10", "25", "50", "75", "90")}, None
    daily = px["沪深300"].astype(float)
    didx = daily.index
    if len(gsc) >= 104 and not pd.isna(G.iloc[-1]):
        qb = pd.qcut(gsc, 5, labels=False, duplicates="drop")
        b = int(qb.iloc[-1])
        inb = gsc[qb == b]
        score_band = dict(label=["极弱", "偏弱", "中性", "偏强", "极强"][b], n=int(len(inb)),
                          lo=round(float(inb.min()), 2), hi=round(float(inb.max()), 2))
        HZ = {"20": 4, "60": 12, "120": 24}
        for hk, hw in HZ.items():
            vals = []
            for d in inb.index:
                i = s.index.get_loc(d)
                if i + hw < len(s) and s.iloc[i] > 0:
                    vals.append(float(s.iloc[i + hw] / s.iloc[i] - 1))
            if vals:
                v = np.array(vals)
                qq = lambda p: round(float(np.quantile(v, p)) * 100, 1)
                dist_score[hk] = dict(n=len(v), med=qq(.5), p10=qq(.1), p90=qq(.9),
                                      win=round(float((v > 0).mean()) * 100, 1))
        for j in range(1, 121):
            vals = []
            for d in inb.index:
                p0 = didx.searchsorted(d)
                if p0 + j < len(didx) and daily.iloc[p0] > 0:
                    vals.append(float(daily.iloc[p0 + j] / daily.iloc[p0] - 1))
            for k in fan_score:
                fan_score[k].append(round(float(np.quantile(vals, int(k) / 100)) * 100, 2) if vals else None)

    # 状态（温度计，不参与打分）
    r13 = s / s.shift(13) - 1
    vp = (ret.rolling(13).std() * np.sqrt(52)).rolling(156, min_periods=52).rank(pct=True)
    if vp.iloc[-1] > 0.8:
        regime = "高波动"
    elif r13.iloc[-1] > 0.03:
        regime = "上涨"
    elif r13.iloc[-1] < -0.03:
        regime = "下跌"
    else:
        regime = "震荡"

    cur = float(G.iloc[-1])
    payload = dict(
        asof=wd[-1].strftime("%Y-%m-%d"),
        score=round(cur, 2), hold=bool(cur >= 0), regime=regime,
        ic4=ic4, ic13=ic13,
        detail=detail,
        backtest=dict(bands=bands, stats=dict(strategy=perf(rule), benchmark=perf(bench)),
                      dates=[d.strftime("%Y-%m-%d") for d in tail],
                      strategy=[round(float(x), 3) for x in ((1 + rule).cumprod().reindex(tail) / (1 + rule).cumprod().reindex(tail).iloc[0] - 1)],
                      benchmark=[round(float(x), 3) for x in ((1 + bench).cumprod().reindex(tail) / (1 + bench).cumprod().reindex(tail).iloc[0] - 1)]),
        dist_score=dist_score, fan_score=fan_score, score_band=score_band,
        n_active=int(n_act.iloc[-1]),
    )

    def clean(o):
        if isinstance(o, dict):
            return {k: clean(v) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return [clean(v) for v in o]
        if isinstance(o, (np.floating,)):
            return float(o)
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.bool_,)):
            return bool(o)
        return o

    with open(OUT, "w", encoding="utf-8") as f:
        f.write("/* generated by src/build_gate.py */\n")
        f.write("window.WAW = window.WAW || {};\nwindow.WAW.gate=")
        json.dump(clean(payload), f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")

    print("闸门分 %+.2f → %s ｜ 状态 %s ｜ 活跃因子 %d/%d ｜ 10 年 IC4 %.3f IC13 %.3f" % (
        cur, "持有" if cur >= 0 else "空仓", regime, n_act.iloc[-1], len(Z), ic4, ic13))
    st, be = perf(rule), perf(bench)
    print("规则：年化 %+.1f%% 夏普 %.2f 回撤 %.1f%% ｜ 持有：年化 %+.1f%% 夏普 %.2f 回撤 %.1f%%" % (
        st["cagr"], st["sharpe"], st["mdd"], be["cagr"], be["sharpe"], be["mdd"]))
    print("%-20s %7s %7s %7s %6s  %s" % ("因子", "IC4", "IC13", "活跃占比", "当前w", "状态"))
    for d in detail:
        print("%-20s %7s %7s %7s %6s  %s" % (d["id"], d["ic4"], d["ic13"], d["active"], d["w"], d["status"]))
    print("→ %s（%.0f KB）" % (OUT, os.path.getsize(OUT) / 1024))


if __name__ == "__main__":
    main()
