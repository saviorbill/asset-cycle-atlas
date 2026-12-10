# -*- coding: utf-8 -*-
"""板块策略 v1：银河"变盘指数"复刻 + 行业动量/反转切换回测（实验脚本）

流程（对应银河 2026-07 报告的构建口径）：
1. 每日计算各行业"当月收益"（21 日滚动）排名，与 220 个交易日前排名求差 → 行业排名变化
2. 横截面平均 = 行业排序迁移强度 rank_change_t
3. rank_change_t 的 220 日滚动波动率 → 20 日均线 = 变盘指数
4. 信号：变盘指数一阶变化 < 0（下行通道，结构稳定）→ 做多动量 TopN 行业；
   > 0（上行通道，结构扰动）→ 切换为反转 TopN 行业
5. 周频调仓，Top5 等权，单边千一成本；基准 = 行业等权
对照组：纯动量 / 纯反转 / 切换策略 / 切换+沪深300 闸门
输出：统计对比 + 变盘指数序列存 应用数据/cache/turn_index_weekly.csv（供后续因子化）
手动运行，不进 run.py。
"""
import glob
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR, APP_DATA, CACHE_DIR  # noqa: E402

N_HOLD = 5
COST = 0.001          # 单边千一
LOOKBACK_MOM = 252    # 12-1 动量
SKIP = 21             # 跳过最近 1 个月


def load_industries():
    fs = sorted(glob.glob(os.path.join(DATA_DIR, "ml_data", "sw_daily", "*.parquet")))
    frames = []
    names = {}
    for f in fs:
        d = pd.read_parquet(f)
        if "name" in d.columns:
            names.update(d.drop_duplicates("ts_code").set_index("ts_code")["name"].to_dict())
        frames.append(d[["ts_code", "trade_date", "close"]])
    d = pd.concat(frames, ignore_index=True)
    d["trade_date"] = pd.to_datetime(d["trade_date"].astype(str))
    d = d.drop_duplicates(["ts_code", "trade_date"])
    px = d.pivot(index="trade_date", columns="ts_code", values="close").sort_index()
    px = px.rename(columns={c: str(names.get(c, c))[:6] for c in px.columns})
    return px


def turn_index(px):
    """银河变盘指数：排名迁移强度的 220 日波动率，20 日均线。"""
    mret = px.pct_change(SKIP)                        # 当月（21 日）收益
    rank = mret.rank(axis=1)                          # 横截面排名
    rc = rank - rank.shift(220)                       # 与 220 日前排名差
    rc_t = rc.mean(axis=1)                            # 横截面平均迁移强度
    vol = rc_t.rolling(220, min_periods=120).std()
    idx = vol.rolling(20, min_periods=10).mean()
    return idx


def backtest(px, sig_mom, label, cost=True):
    """sig_mom: 每周 True=动量组, False=反转组；Top5 等权持有一周。"""
    ret_w = px.resample("W-FRI").last().pct_change()
    wk = ret_w.index
    mom = px / px.shift(LOOKBACK_MOM - SKIP) - 1      # 12-1 动量（近似）
    rev = px / px.shift(SKIP) - 1                     # 1 月反转
    mom_w = mom.resample("W-FRI").last().reindex(wk)
    rev_w = rev.resample("W-FRI").last().reindex(wk)
    pxw = px.resample("W-FRI").last().reindex(wk)
    cur, port, prev_set = None, [], set()
    for i in range(1, len(wk)):
        d = wk[i]
        score = (mom_w.loc[d] if sig_mom.loc[d] else rev_w.loc[d])
        if score.notna().sum() < 10:
            port.append(np.nan)
            continue
        picks = score.dropna().nlargest(N_HOLD).index.tolist()
        nxt = ret_w.loc[d, picks] if d in ret_w.index else None
        # 用下周实际收益：ret_w.loc[wk[i]] 是 wk[i-1]→wk[i] 的收益，应持有 wk[i]→wk[i+1]
        r = ret_w.loc[wk[i + 1], picks] if i + 1 < len(wk) else None
        rr = float(r.mean()) if r is not None and r.notna().any() else np.nan
        if cost and prev_set is not None:
            swap = len(set(picks) - prev_set) / N_HOLD
            rr -= swap * 2 * COST
        prev_set = set(picks)
        port.append(rr)
    s = pd.Series(port, index=wk[1:]).dropna()
    bench = ret_w.mean(axis=1).reindex(s.index)
    def perf(x):
        nav = (1 + x).cumprod()
        yrs = len(x) / 52.0
        return dict(ann=round((nav.iloc[-1] ** (1 / yrs) - 1) * 100, 1),
                    sharpe=round(float(x.mean() * 52 / (x.std() * np.sqrt(52))), 2),
                    mdd=round(float((nav / nav.cummax() - 1).min()) * 100, 1))
    return dict(label=label, strat=perf(s), bench=perf(bench.dropna()),
                excess_ann=round((perf(s)["ann"] - perf(bench.dropna())["ann"]), 1),
                nav=((1 + s).cumprod()), idx=s.index)


def main():
    px = load_industries()
    print("行业面板：%d 行业，%s → %s" % (px.shape[1], px.index.min().date(), px.index.max().date()))
    ti = turn_index(px)
    ti_w = ti.resample("W-FRI").last()
    ti_w.to_csv(os.path.join(CACHE_DIR, "turn_index_weekly.csv"))
    # 原文口径：不依赖单一阈值，看"所处通道"——指数取自身 3 年（156 周）历史分位：
    # 低分位（下行通道，结构稳定）→ 动量期；高分位（上行通道，扰动）→ 反转期；中间维持原状态
    pct = ti_w.rolling(156, min_periods=78).rank(pct=True)
    sig = pd.Series(np.nan, index=ti_w.index)
    sig[pct < 0.3] = True
    sig[pct > 0.7] = False
    sig = sig.ffill().fillna(True)

    r_mom = backtest(px, pd.Series(True, index=ti_w.index), "纯动量 Top5")
    r_rev = backtest(px, pd.Series(False, index=ti_w.index), "纯反转 Top5")
    r_sw = backtest(px, sig, "变盘切换（动量/反转）")

    # 切换 + 沪深300 闸门（评分 <0 时空仓换短融，现金 0 收益）
    fast = pd.read_parquet(os.path.join(CACHE_DIR, "fast_hs300.parquet"))["fast"]
    gate = (fast.reindex(ti_w.index).ffill() >= 0).astype(float)
    r_g = backtest(px, sig, "切换+沪深300闸门")
    s_g = r_g["nav"].pct_change().fillna(0) * gate.reindex(r_g["nav"].index).fillna(1)
    nav_g = (1 + s_g).cumprod()
    yrs = len(s_g) / 52.0
    pg = dict(ann=round((nav_g.iloc[-1] ** (1 / yrs) - 1) * 100, 1),
              sharpe=round(float(s_g.mean() * 52 / (s_g.std() * np.sqrt(52))), 2),
              mdd=round(float((nav_g / nav_g.cummax() - 1).min()) * 100, 1))

    print("\n=== 行业轮动回测（周频，Top5 等权，单边千一，2016 起）===")
    print("%-22s %8s %8s %8s %10s" % ("策略", "年化%", "夏普", "回撤%", "超额年化"))
    for r in (r_mom, r_rev, r_sw):
        st = r["strat"]
        print("%-22s %8s %8s %8s %10s" % (r["label"], st["ann"], st["sharpe"], st["mdd"], r["excess_ann"]))
    print("%-22s %8s %8s %8s %10s" % ("切换+沪深300闸门", pg["ann"], pg["sharpe"], pg["mdd"], round(pg["ann"] - r_sw["bench"]["ann"], 1)))
    print("基准（行业等权）：年化 %s%% 夏普 %s 回撤 %s%%" % (r_sw["bench"]["ann"], r_sw["bench"]["sharpe"], r_sw["bench"]["mdd"]))
    # 信号统计
    print("\n变盘指数信号：动量期 %.0f%% 周 / 反转期 %.0f%% 周" % (sig.mean() * 100, (1 - sig.mean()) * 100))
    cur_state = "动量（结构稳定）" if bool(sig.iloc[-1]) else "反转（结构扰动）"
    print("当前信号：%s" % cur_state)


if __name__ == "__main__":
    main()
