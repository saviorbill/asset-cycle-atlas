# -*- coding: utf-8 -*-
"""华创趋势加速度升波模型离线复现与稳健性检验"""
import os
import numpy as np, pandas as pd

CACHE = "/Users/kunrongcai/Desktop/资产数据/A股数据/应用数据/cache"

def model_signal(df, short_len=12, long_len=26, cmp_len=9, atr_span=14, p_list=(5, 10, 20)):
    close = df["close"].astype(float)
    ema_s = close.ewm(span=short_len, adjust=False).mean()
    ema_l = close.ewm(span=long_len, adjust=False).mean()
    trend = ema_s / ema_l
    accel = trend / trend.ewm(span=cmp_len, adjust=False).mean()
    h, l, pc = df["high"].astype(float), df["low"].astype(float), close.shift(1)
    tr = pd.concat([h - l, (h - pc).abs(), (l - pc).abs()], axis=1).max(axis=1)
    atr = tr.ewm(span=atr_span, adjust=False).mean()
    wave_or = pd.Series(False, index=df.index)
    for p in p_list:
        wave_or = wave_or | ((atr - atr.shift(p)) > 0)
    sig = (trend > 1.0) & (accel > 1.0) & wave_or
    return sig.astype(float)

def perf_daily(r, pos, px_close):
    r = r.dropna()
    nav = (1 + r).cumprod()
    yrs = len(r) / 244.0
    cagr = (nav.iloc[-1] ** (1/yrs) - 1) * 100
    vol = r.std() * np.sqrt(244)
    sh = (r.mean() * 244 / vol) if vol > 0 else 0
    mdd = (nav / nav.cummax() - 1).min() * 100
    # 交易次数与胜率（每次持仓段收益）
    pos_v = pos.reindex(r.index).fillna(0).values
    switches = int(np.sum(np.abs(np.diff(np.concatenate([[0], pos_v])))))
    # 每笔持仓盈亏
    trades = []
    in_p = False
    for i in range(len(r)):
        if pos_v[i] > 0 and not in_p:
            start_nav = nav.iloc[i]; in_p = True
        elif pos_v[i] == 0 and in_p:
            trades.append(nav.iloc[i-1] / start_nav - 1); in_p = False
    if in_p: trades.append(nav.iloc[-1] / start_nav - 1)
    win_rate = sum(1 for t in trades if t > 0) / max(1, len(trades)) * 100
    return dict(cagr=round(cagr, 2), mdd=round(mdd, 2), sharpe=round(sh, 2), win=round(win_rate, 1), n_trades=len(trades))

def backtest_close_exec(df, sig, cost=0.0003, start="2005-01-04", end="2026-11-20"):
    # T 收盘信号 → T 收盘成交 → T+1 吃 close-to-close 收益（sig.shift(1) * ret）
    r = df["close"].astype(float).pct_change().fillna(0)
    pos = sig.shift(1).fillna(0.0)
    to = (pos - pos.shift(1)).abs().fillna(0)
    net = (pos * r - to * cost).loc[start:end]
    return net, pos.loc[start:end]

def backtest_open_exec(df, sig, cost=0.0005, start="2005-01-04", end="2026-11-20"):
    # T 收盘信号 → T+1 开盘成交（T+1 日旧仓吃隔夜 open/prev_close，新仓吃日内 close/open）
    close = df["close"].astype(float)
    op = df["open"].astype(float)
    r_on = (op / close.shift(1) - 1.0).fillna(0.0)
    r_in = (close / op - 1.0).fillna(0.0)
    # sig[t-1] 在 t 日开盘生效
    new_pos = sig.shift(1).fillna(0.0)
    old_pos = sig.shift(2).fillna(0.0)
    to = (new_pos - old_pos).abs()
    net = old_pos * r_on + new_pos * r_in - to * cost * 2 * 0.5   # 单边万五 → 换手 to 时买卖成本合计 to*cost*2? 单边万5：卖+买双边成本 = turn*cost*2? turn=仓位变化绝对值，卖出成本+买入成本已含在 turn 中，按 turn*cost 计单边合计更清晰
    net = old_pos * r_on + new_pos * r_in - to * cost
    return net.loc[start:end], new_pos.loc[start:end]

for code in ["000300", "000905"]:
    df = pd.read_parquet(f"{CACHE}/index_ohlc_{code}.parquet")
    print(f"\n================ 指数 {code} ================")
    # 趋势加速度基础模型（无升波）
    close = df["close"].astype(float)
    trend = close.ewm(span=12, adjust=False).mean() / close.ewm(span=26, adjust=False).mean()
    accel = trend / trend.ewm(span=9, adjust=False).mean()
    base_sig = ((trend > 1) & (accel > 1)).astype(float)
    r_b, p_b = backtest_close_exec(df, base_sig, cost=0.0003)
    print(f"基础趋势加速度（收盘成交万三）全周期: {perf_daily(r_b, p_b, close)}")

    print("--- 升波模型：不同合理参数组合（收盘成交，单边万三，对齐研报区间 2005~2026.11）---")
    combos = [
        (14, (5, 10, 20)), (14, (3, 5, 10)), (20, (5, 10, 20)), (20, (10, 20, 40)),
        (14, (5, 15, 30)), (26, (5, 10, 20)), (14, (3, 10, 20)), (20, (5, 15, 30)), (14, (10, 20, 30))
    ]
    for span, pl in combos:
        sig = model_signal(df, atr_span=span, p_list=pl)
        r_c, p_c = backtest_close_exec(df, sig, cost=0.0003)
        r_o, p_o = backtest_open_exec(df, sig, cost=0.0005)
        # 近10年（2017-01-01 起）
        rc10, pc10 = r_c.loc["2017-01-01":], p_c.loc["2017-01-01":]
        ro10, po10 = r_o.loc["2017-01-01":], p_o.loc["2017-01-01":]
        s_all = perf_daily(r_c, p_c, close)
        s_c10 = perf_daily(rc10, pc10, close)
        s_o10 = perf_daily(ro10, po10, close)
        print(f"ATR={span}, p={str(pl):14s} → 收盘全周期 {s_all['cagr']}%/回撤{s_all['mdd']}%/夏普{s_all['sharpe']}/胜率{s_all['win']}%/年均交易{s_all['n_trades']/21.9:.1f}次 ｜ 近10年收盘 {s_c10['cagr']}%/夏普{s_c10['sharpe']} ｜ 近10年次日开盘(万五) {s_o10['cagr']}%/回撤{s_o10['mdd']}%/夏普{s_o10['sharpe']}")

    # 近5年（2021起）代表组合表现
    sig = model_signal(df, atr_span=14, p_list=(5, 10, 20))
    r_c, p_c = backtest_close_exec(df, sig, cost=0.0003)
    print("代表参数近5年(2021~2026.11)收盘口径:", perf_daily(r_c.loc["2021-01-01":"2026-11-20"], p_c.loc["2021-01-01":"2026-11-20"], close))
