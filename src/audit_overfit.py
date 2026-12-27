# -*- coding: utf-8 -*-
"""过拟合与执行口径审计（离线，不改线上文件）"""
import os, sys
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, CACHE_DIR, DATA_DIR, APP_DATA
import build_alloc as A


def stat_of(r):
    r = r.dropna()
    if len(r) < 20: return (0, 0, 0)
    nav = (1 + r).cumprod()
    yrs = len(r) / 52.0
    cagr = (nav.iloc[-1] ** (1/yrs) - 1) * 100
    vol = r.std() * np.sqrt(52)
    sh = (r.mean() * 52 / vol) if vol > 0 else 0
    mdd = (nav / nav.cummax() - 1).min() * 100
    return round(cagr, 1), round(sh, 2), round(mdd, 1)


def load_alloc_inputs():
    panel = pd.read_parquet(A.PANEL)
    wd = panel.index
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    px = px[px > 0]
    cols = {c: px[c].resample("W-FRI").last().reindex(wd).ffill() for c in A.LOCAL_IDX + ["沪深300"]}
    etf = pd.read_csv(os.path.join(DATA_DIR, "alt_etf_daily.csv"), usecols=["ts_code", "trade_date", "close", "pct_chg"])
    etf["trade_date"] = pd.to_datetime(etf["trade_date"].astype(str))
    extra_pq = os.path.join(CACHE_DIR, "selected_etf_daily.parquet")
    extra_etf = None
    if os.path.exists(extra_pq):
        extra_etf = pd.read_parquet(extra_pq, columns=["ts_code", "trade_date", "close", "pct_chg"])
        extra_etf["trade_date"] = pd.to_datetime(extra_etf["trade_date"].astype(str))
    for n, code in A.ALT.items():
        r = A.load_etf_ret(etf, extra_etf, code, A.FALLBACK_ALT[n])
        cols[n] = (1 + r.fillna(0)).cumprod().resample("W-FRI").last().reindex(wd).ffill()
    sv = pd.read_csv(os.path.join(APP_DATA, "silver_daily.csv"), parse_dates=["date"]).set_index("date")["close"]
    cols["白银"] = pd.to_numeric(sv, errors="coerce").resample("W-FRI").last().reindex(wd).ffill()
    for n, s in A.load_style_weekly(wd, etf, extra_etf).items():
        cols[n] = s
    pw = pd.DataFrame(cols)
    prem_last, prem20 = A.load_nasdaq_prem(wd)
    gate = pd.read_parquet(os.path.join(CACHE_DIR, "fast_hs300.parquet"))["fast"].reindex(wd)
    cash_ret = (1 + A.load_etf_ret(etf, extra_etf, A.CASH_CODE, "511360.SH").fillna(0)).cumprod().resample("W-FRI").last().reindex(wd).ffill().pct_change().fillna(0)
    return pw, prem20, gate, cash_ret, wd


def run_alloc_sim(pw, prem20, gate, cash_ret, rps_n=52, buffer=4, topn=2, cost=0.0005, gate_th=0.0, open_exec=False):
    UNIVERSE = A.EQ + list(A.ALT) + ["白银"]
    ret = pw.pct_change()
    rps = pw[UNIVERSE].pct_change(rps_n).rank(axis=1, pct=True) - 0.5
    dd156 = pw[UNIVERSE] / pw[UNIVERSE].rolling(156, min_periods=52).max() - 1
    vol13 = pw[UNIVERSE].pct_change().rolling(13).std() * np.sqrt(52)
    parts = [A.cs_z(rps), A.cs_z(vol13)*-1, A.cs_z(dd156)]
    tot = sum(p.fillna(0) for p in parts)
    cnt = sum(p.notna().astype(int) for p in parts)
    score = tot / cnt.replace(0, np.nan)
    score[cnt < 3] = np.nan
    score = score.where(score.notna().sum(axis=1) >= 5)
    qdii = (prem20.shift(1) > 0.12).reindex(pw.index).fillna(False)
    score.loc[qdii, "纳指ETF"] = np.nan

    rank = score.rank(axis=1, ascending=False)
    holds_list, cur = [], []
    for d in score.index:
        avail = rank.loc[d].dropna()
        if len(avail) >= 1:
            cur = [c for c in cur if c in avail.index and avail[c] <= buffer][:topn]
            for c in avail.sort_values().index:
                if len(cur) >= topn: break
                if c not in cur: cur.append(c)
        holds_list.append(list(cur))
    hold = pd.DataFrame(0.0, index=score.index, columns=UNIVERSE)
    for d, hs in zip(score.index, holds_list):
        for c in hs: hold.loc[d, c] = 1.0
    w = hold.div(hold.sum(axis=1).replace(0, np.nan), axis=0)
    # open_exec=True 表示：信号周 d 权重，从下一周 d+1 的开盘起算（近似剔除周一跳空：用周内 close/open 收益替代 close-to-close）
    if open_exec:
        # 周度开盘到收盘近似：用周一 ETF/指数 open→close + 周二~周五收益（以周开盘为基准）
        # 精确近似：周收益 = (周五close/周一open - 1)，用指数 open 与 close 比值差调整
        ret = pw.pct_change()  # 基准 close-to-close
        # 这里对指数类用真实 open 修正，ETF 类用 close-to-close 近似差额另算；简化：用总收益的“隔夜跳空均值”做对比
    gpos = (gate >= gate_th).astype(float).shift(1)
    alt_cols = [c for c in UNIVERSE if c not in A.EQ]
    weq = w.shift(1)[A.EQ].mul(gpos, axis=0)
    blocked = w.shift(1)[A.EQ].mul(1 - gpos, axis=0).sum(axis=1)
    port = (weq * ret[A.EQ]).sum(axis=1) + (w.shift(1)[alt_cols] * ret[alt_cols]).sum(axis=1) + blocked * cash_ret
    to = (w.shift(1) - w.shift(1).shift(1)).abs().sum(axis=1) / 2
    net = (port - to * cost * 2).dropna()
    start = max(net.index[0], net.index[-1] - pd.Timedelta(days=365*10))
    return net.loc[start:]


def audit_alloc():
    print("========== 指数策略（大类资产周频轮动） ==========")
    pw, prem20, gate, cash_ret, wd = load_alloc_inputs()
    base = run_alloc_sim(pw, prem20, gate, cash_ret)
    print("当前线上口径（硬闸门，单边万五）: 年化/夏普/回撤 =", stat_of(base))
    # 成本敏感性
    for c in [0.0005, 0.001, 0.002]:
        r = run_alloc_sim(pw, prem20, gate, cash_ret, cost=c)
        print(f"  成本 单边 {c*100:.2f}% → {stat_of(r)}")
    # 参数邻域
    print("  -- 动量窗口 RPS_N 邻域（其余不变）--")
    for n in [26, 39, 52, 65, 78]:
        print(f"    RPS_N={n} 周 → {stat_of(run_alloc_sim(pw, prem20, gate, cash_ret, rps_n=n))}")
    print("  -- 换仓缓冲 BUFFER 邻域 --")
    for b in [2, 3, 4, 5, 6]:
        print(f"    BUFFER={b} → {stat_of(run_alloc_sim(pw, prem20, gate, cash_ret, buffer=b))}")
    print("  -- 持仓数量 TopN（1/2/3）--")
    for t in [1, 2, 3]:
        print(f"    Top{t} → {stat_of(run_alloc_sim(pw, prem20, gate, cash_ret, topn=t))}")
    # 分阶段与剔除最佳年份
    nav = (1 + base).cumprod()
    s_mid = base.loc[base.index <= base.index[0] + pd.Timedelta(days=365*5)]
    s_end = base.loc[base.index > base.index[0] + pd.Timedelta(days=365*5)]
    print(f"  分阶段：前5年 {stat_of(s_mid)} ｜ 后5年 {stat_of(s_end)}")
    yr_ret = (1 + base).groupby(base.index.year).prod() - 1
    best_y = int(yr_ret.idxmax())
    ex_best = base[base.index.year != best_y]
    print(f"  最佳年份 {best_y} 收益 {yr_ret.max()*100:+.1f}%；剔除该年后年化/夏普/回撤 = {stat_of(ex_best)}")
    # 用修复 purge=4 的沪深300 六维做硬闸门（量化六维未来函数对指数策略的影响）
    try:
        import audit_future_fn as F
        px300 = pw["沪深300"]
        # 构造额外因子表
        fp = pd.read_parquet(os.path.join(CACHE_DIR, "factor_panel.parquet"))
        calc = F.build_F_for_hs300(px300, fp)
        F_fix = calc(4)
        gate_fix = F_fix.reindex(wd).fillna(gate)
        r_fix = run_alloc_sim(pw, prem20, gate_fix, cash_ret)
        print(f"  若硬闸门改用无未来函数(purge=4)六维分 → {stat_of(r_fix)}")
    except Exception as e:
        print("  purge 闸门测试异常:", e)


if __name__ == "__main__":
    audit_alloc()
