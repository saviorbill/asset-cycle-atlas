# -*- coding: utf-8 -*-
import os, sys
sys.path.insert(0, '.')
import numpy as np, pandas as pd
import build_alloc as A
from config import DATA_DIR, CACHE_DIR, APP_DATA
def model_signal(df, short_len=12, long_len=26, cmp_len=9, atr_span=14, p_list=(5, 10, 20)):
    close = df["close"].astype(float)
    trend = close.ewm(span=short_len, adjust=False).mean() / close.ewm(span=long_len, adjust=False).mean()
    accel = trend / trend.ewm(span=cmp_len, adjust=False).mean()
    h, l, pc = df["high"].astype(float), df["low"].astype(float), close.shift(1)
    tr = pd.concat([h - l, (h - pc).abs(), (l - pc).abs()], axis=1).max(axis=1)
    atr = tr.ewm(span=atr_span, adjust=False).mean()
    wave_or = pd.Series(False, index=df.index)
    for p in p_list: wave_or = wave_or | ((atr - atr.shift(p)) > 0)
    return ((trend > 1.0) & (accel > 1.0) & wave_or).astype(float)


# 1. 用本地缓存离线构建与线上完全一致的资产池（不联网）
panel = pd.read_parquet(A.PANEL); wd = panel.index
px = pd.read_csv(A.INDEX_CSV, parse_dates=["date"]).set_index("date")
etf = pd.read_csv(os.path.join(DATA_DIR, "alt_etf_daily.csv"), usecols=["ts_code", "trade_date", "open", "close", "pct_chg"])
etf["trade_date"] = pd.to_datetime(etf["trade_date"].astype(str))
extra_pq = os.path.join(CACHE_DIR, "selected_etf_daily.parquet")
ex = pd.read_parquet(extra_pq, columns=["ts_code", "trade_date", "open", "close", "pct_chg"]) if os.path.exists(extra_pq) else None
if ex is not None: ex["trade_date"] = pd.to_datetime(ex["trade_date"].astype(str))
etf_all = pd.concat([etf, ex] if ex is not None else [etf], ignore_index=True).drop_duplicates(["ts_code","trade_date"], keep="last")

def load_etf_series_local(code, fb):
    g_fb = etf_all[etf_all.ts_code==fb].sort_values("trade_date").drop_duplicates("trade_date").set_index("trade_date")
    r_fb = g_fb["pct_chg"].astype(float)/100
    if code == fb or len(etf_all[etf_all.ts_code==code])==0:
        nav = (1+r_fb.fillna(0)).cumprod()
        return nav, nav*(g_fb["open"]/g_fb["close"])
    gn = etf_all[etf_all.ts_code==code].sort_values("trade_date").drop_duplicates("trade_date").set_index("trade_date")
    r_all = pd.concat([r_fb[r_fb.index < gn.index[0]], gn["pct_chg"].astype(float)/100]).sort_index()
    nav = (1+r_all.fillna(0)).cumprod()
    # 复权 open 净值：nav * open/close（当日比值不受拆分影响）
    o_rat = (gn["open"]/gn["close"]).reindex(nav.index).fillna(1.0)
    return nav, nav*o_rat

# 构造日度复权净值（供次日开盘成交精确计算）
nav_d, opn_d = {}, {}
for n, code in A.LOCAL_IDX and {}.items(): pass
for n, c in {"创业板指":"159915.SZ","中证1000":"512100.SH","黄金ETF":A.ALT["黄金ETF"],"国债ETF":A.ALT["国债ETF"],"纳指ETF":A.ALT["纳指ETF"],"白银":"161226.SZ","短融ETF":"511360.SH"}.items():
    fb = A.FALLBACK_ALT.get(n, c)
    nv, ov = load_etf_series_local(c, fb)
    nav_d[n], opn_d[n] = nv, ov
# 风格指数：上市前用指数 close，ETF 上市后拼接（用周度 pw 序列对齐到日度）
sidx = pd.read_parquet(os.path.join(CACHE_DIR, "style_indices_daily.parquet"))
sidx["dt"] = pd.to_datetime(sidx["trade_date"].astype(str))
spx = sidx.pivot(index="dt", columns="name", values="close").sort_index()
for nm, code in A.STYLE_ETF.items():
    g = etf_all[etf_all.ts_code==code].drop_duplicates("trade_date").sort_values("trade_date").set_index("trade_date")
    r_idx = spx[nm].pct_change()
    r_etf = g["pct_chg"].astype(float)/100
    r_all = pd.concat([r_idx[r_idx.index < g.index[0]], r_etf[r_etf.index >= g.index[0]]]).sort_index()
    r_all = r_all[~r_all.index.duplicated()]
    nv = (1+r_all.fillna(0)).cumprod()
    o_rat = (g["open"].astype(float)/g["close"].astype(float)).reindex(nv.index).fillna(1.0)
    nav_d[nm], opn_d[nm] = nv, nv*o_rat

UNIVERSE = A.EQ + list(A.ALT) + ["白银"]
close_all = pd.DataFrame(nav_d)[UNIVERSE].sort_index().ffill()
open_all = pd.DataFrame(opn_d)[UNIVERSE].sort_index().reindex(close_all.index).ffill().ffill()
short_nav = pd.Series(nav_d["短融ETF"]).reindex(close_all.index).ffill()
short_ret = short_nav.pct_change(fill_method=None).fillna(0)

# 周度打分（用 wd 周索引）
pw = pd.DataFrame({c: close_all[c].resample("W-FRI").last().reindex(wd).ffill() for c in UNIVERSE})
pw["沪深300"] = px["沪深300"].resample("W-FRI").last().reindex(wd).ffill()
prem = pd.read_parquet(os.path.join(CACHE_DIR, "nasdaq_premium_daily.parquet"))
prem["dt"] = pd.to_datetime(prem["trade_date"].astype(str))
prem20 = prem.sort_values("dt").drop_duplicates("dt", keep="last").set_index("dt")["prem"].rolling(20, min_periods=10).mean().resample("W-FRI").last().reindex(wd).ffill()

rps = pw[UNIVERSE].pct_change(52).rank(axis=1, pct=True) - 0.5
dd156 = pw[UNIVERSE] / pw[UNIVERSE].rolling(156, min_periods=52).max() - 1
vol13 = pw[UNIVERSE].pct_change().rolling(13).std() * np.sqrt(52)
parts = [A.cs_z(rps), A.cs_z(vol13)*-1, A.cs_z(dd156)]
tot = sum(p.fillna(0) for p in parts); cnt = sum(p.notna().astype(int) for p in parts)
score = tot / cnt.replace(0, np.nan); score[cnt < 3] = np.nan
score = score.where(score.notna().sum(axis=1) >= 5)
score.loc[(prem20.shift(1) > 0.12).reindex(wd).fillna(False), "纳指ETF"] = np.nan
rank = score.rank(axis=1, ascending=False)
holds_list, cur = [], []
for d in score.index:
    avail = rank.loc[d].dropna()
    if len(avail) >= 1:
        cur = [c for c in cur if c in avail.index and avail[c] <= 4][:2]
        for c in avail.sort_values().index:
            if len(cur) >= 2: break
            if c not in cur: cur.append(c)
    holds_list.append(list(cur))
hold = pd.DataFrame(0.0, index=score.index, columns=UNIVERSE)
for d, hs in zip(score.index, holds_list):
    for c in hs: hold.loc[d, c] = 1.0
w_top2 = hold.div(hold.sum(axis=1).replace(0, np.nan), axis=0)   # 周五标签的目标 Top2 权重

gate6 = pd.read_parquet(os.path.join(CACHE_DIR, "fast_hs300.parquet"))["fast"]  # 修复后六维分

hs_df = pd.read_parquet(os.path.join(CACHE_DIR, "index_ohlc_000300.parquet"))

def run_combo_alloc(gate_series_daily, mode_name):
    """gate_series_daily: 日度 0~1 的 A 股权益开关（未 shift），在 T 收盘信号 → T+1 开盘成交"""
    # 生成每日目标组合权重：对任意交易日 d，使用最近一个周五的 Top2 权重 w_top2，乘以 gate[d] 到 A 股，剩余进短融
    # gate_series_daily 是信号序列（收盘后可得），T 收盘信号在 T+1 开盘生效
    days = close_all.loc["2015-12-01":].index
    w_target = pd.DataFrame(0.0, index=days, columns=UNIVERSE)
    for i, d in enumerate(days):
        av_w = w_top2.loc[:d]
        if av_w.empty: continue
        wt = av_w.iloc[-1].copy()
        g = gate_series_daily.loc[:d].iloc[-1] if len(gate_series_daily.loc[:d]) else 1.0
        if pd.isna(g): g = 0.0
        eq_part = wt[A.EQ] * g
        w_target.loc[d, A.EQ] = eq_part
        w_target.loc[d, [c for c in UNIVERSE if c not in A.EQ]] = wt[[c for c in UNIVERSE if c not in A.EQ]]
    # 现金权重 = 1 - 总权重
    # 在 T+1 开盘调仓到 w_target[T]（即 t 日开盘执行 w_target 在 t-1 日的值）
    new_w = w_target.shift(1).fillna(0.0)
    # 份额法精确净值
    shares = pd.Series(0.0, index=UNIVERSE)
    cash_val = 1.0
    navs = []
    for i, d in enumerate(days):
        op = open_all.loc[d]
        cl = close_all.loc[d]
        # 今日开盘目标（昨日收盘生成的 w_target.shift(1)）
        if i > 0:
            tgt = new_w.iloc[i]
            cash_t = max(0.0, 1.0 - float(tgt.sum()))
            tot_v = cash_val + float((shares * op).sum())
            # 旧现金无隔夜收益，新现金短融收益近似忽略每日利息或按短融收益
            new_shares = (tgt * tot_v) / op.where(op > 0, 1.0)
            turn_val = float(((new_shares - shares).abs() * op).sum())
            cost_v = turn_val * 0.0005   # 单边万五
            cash_val = tot_v - float((new_shares * op).sum()) - cost_v
            shares = new_shares
        # 现金部分吃短融日收益
        if i > 0:
            cash_val *= (1 + float(short_ret.loc[d]))
        navs.append((d, cash_val + float((shares * cl).sum())))
    s = pd.Series(dict(navs)).sort_index().loc["2017-01-01":]
    r = s.pct_change().dropna()
    nav = (1+r).cumprod(); yrs = len(r)/244.0
    cagr = (nav.iloc[-1]**(1/yrs)-1)*100; sh = r.mean()*244/(r.std()*np.sqrt(244))
    mdd = (nav/nav.cummax()-1).min()*100
    to_ann = 0
    return f"{mode_name:36s} → 年化 {cagr:.2f}% 夏普 {sh:.2f} 最大回撤 {mdd:.2f}%"

# 构建各闸门信号（注意周频六维信号在周五标签，实盘周五收盘已知 → 映射到周五当日，周一开盘生效）
gate6_daily = pd.Series(np.where(gate6 >= 0, 1.0, 0.0), index=gate6.index).reindex(close_all.index).ffill().fillna(0)
wave_sig = model_signal(hs_df, atr_span=14, p_list=(5, 10, 20)).reindex(close_all.index).fillna(0)
wave_sig20 = model_signal(hs_df, atr_span=20, p_list=(5, 10, 20)).reindex(close_all.index).fillna(0)

print("=== 近10年（2017~2026）指数策略 Top2 配不同 A 股闸门（次日开盘成交，单边万五）===")
print(run_combo_alloc(gate6_daily, "A 现状：沪深300六维周频硬闸门(≥0)"))
print(run_combo_alloc(wave_sig, "B 仅用趋势加速度升波日频信号"))
print(run_combo_alloc(wave_sig20, "B2 升波信号(ATR20,p5/10/20)"))
print(run_combo_alloc(((gate6_daily >= 1) & (wave_sig >= 1)).astype(float), "C 双重确认：六维≥0 且 升波信号开"))
print(run_combo_alloc(((gate6_daily >= 1) | (wave_sig >= 1)).astype(float), "D 宽松并联：六维≥0 或 升波信号开"))
