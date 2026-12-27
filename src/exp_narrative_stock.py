# -*- coding: utf-8 -*-
"""叙事经济学可编程规则离线回测（≤10只、周频/双周频、次日开盘成交、单边千一成本，矩阵向量化）"""
import os, sys, time
import numpy as np, pandas as pd
import pyarrow.parquet as pq
sys.path.insert(0, '.')
from config import DATA_DIR, CACHE_DIR, INDEX_CSV

T0 = time.time()
COST = 0.001
TOP_N = 10

# 1. 矩阵加载（先透视再算滚动指标，避免慢速 groupby）
p_path = os.path.join(DATA_DIR, "panel_csi_all_full.parquet")
raw = pq.read_table(p_path, columns=["date", "ticker", "open", "close", "close_raw", "amount", "pe"],
                    filters=[("date", ">=", pd.Timestamp("2018-01-01").to_pydatetime())]).to_pandas()
raw["date"] = pd.to_datetime(raw["date"])
sb = pd.read_csv(os.path.join(DATA_DIR, "stock_basic_all.csv"), usecols=["ts_code", "name", "list_date"])
raw = raw.merge(sb, left_on="ticker", right_on="ts_code", how="inner")
# 剔除北交所
raw = raw[~raw["ticker"].str.startswith(("8", "4", "92"), na=False)]
raw = raw.sort_values(["date", "ticker"], ignore_index=True)
print("原始读取:", len(raw), f"{time.time()-T0:.1f}s")

# 基础池过滤向量（对齐到矩阵）
dates = pd.DatetimeIndex(sorted(raw["date"].unique()))
tics = sorted(raw["ticker"].unique())

def mat(col):
    return raw.pivot(index="date", columns="ticker", values=col).reindex(index=dates, columns=tics)

close_df = mat("close")
close_raw_df = mat("close_raw")
open_df = mat("open")
amount_df = mat("amount")
pe_df = mat("pe")

# 用 pct 复权链重算干净 close 净值，再乘当日 open/close 还原复权开盘价（防任何复权跳变）
ret_cc = close_df.pct_change(fill_method=None).fillna(0.0)
# 非北交所除权连续已验证，直接用复权 close 计算指标；open 还原用于成交价
open_adj_df = close_df * (open_df / close_df).where(open_df > 0, 1.0)
open_adj_df = open_adj_df.ffill()

close_df_s = close_df.ffill()
mom20 = close_df_s / close_df_s.shift(20) - 1.0
mom5 = close_df_s / close_df_s.shift(5) - 1.0
mom60 = close_df_s / close_df_s.shift(60) - 1.0

# 股票池过滤
list_dt = pd.to_datetime(sb.drop_duplicates("ts_code").set_index("ts_code")["list_date"].apply(lambda x: str(int(float(x))) if pd.notna(x) and str(x)!="nan" else ""), format="%Y%m%d", errors="coerce")
name_s = sb.drop_duplicates("ts_code").set_index("ts_code")["name"].astype(str)
st_s = name_s.str.contains("ST|退", regex=True)
ok_mat = pd.DataFrame(False, index=dates, columns=tics)
for t in tics:
    ldt = list_dt.get(t)
    if pd.isna(ldt) or st_s.get(t, True): continue
    ok_mat[t] = (dates >= ldt + pd.Timedelta(days=120))
ok_mat = ok_mat & (close_raw_df >= 2.0) & (amount_df.rolling(20, min_periods=15).mean() >= 5e7)

# 基准沪深300 日线对齐
bench = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")["沪深300"].dropna().reindex(dates).ffill()
ex_close = (close_df_s / bench.values[:, None])
# 超额日收益
ex_ret_d = (1 + ret_cc) / (1 + bench.pct_change(fill_method=None).fillna(0).values[:, None]) - 1.0
ex20 = ex_close / ex_close.shift(20) - 1.0
ex60 = ex_close / ex_close.shift(60) - 1.0
ex120 = ex_close / ex_close.shift(120) - 1.0
up_days20 = (ex_ret_d > 0).astype(float).rolling(20, min_periods=15).mean()   # 近20日跑赢大盘的天数占比
ex60_rank250 = ex60.rolling(250, min_periods=120).rank(pct=True)             # 当前60日超额在250日中的分位（起点高低）

# PE 历史分位（反折现率泡沫代理）：个股 PE 在过去 250 日的分位
pe_pos = pe_df.where(pe_df > 0).rolling(250, min_periods=60).rank(pct=True)

# 低协方差/低 Beta（60日滚动相关系数，用于红利防御叙事组）
b_ser = pd.Series(bench.values, index=dates)
low_beta = pd.DataFrame(index=dates, columns=tics, dtype=float)
# 用矩阵协方差滚动公式向量化：corr = cov(r_i, r_b)/(std_i*std_b)
r_b = b_ser.pct_change(fill_method=None).fillna(0.0)
win = 60
mean_i = ret_cc.rolling(win, min_periods=30).mean()
mean_b = r_b.rolling(win, min_periods=30).mean()
cov_ib = (ret_cc.mul(r_b.values[:, None], axis=0)).rolling(win, min_periods=30).mean() - mean_i.mul(mean_b.values, axis=0)
std_i = ret_cc.rolling(win, min_periods=30).std()
std_b = r_b.rolling(win, min_periods=30).std()
corr_b = cov_ib.div((std_i * std_b.values[:, None]).replace(0, np.nan), axis=0)
low_vol = ret_cc.rolling(win, min_periods=30).std()

# 日度开盘到开盘收益矩阵 r_oo[i] = open_adj[i]/open_adj[i-1] - 1（调仓在下周一开盘价成交）
open_ff = open_adj_df.ffill().values
r_oo = np.zeros_like(open_ff)
r_oo[1:] = open_ff[1:] / open_ff[:-1] - 1.0
r_oo = np.nan_to_num(r_oo, nan=0.0)

open_np = open_adj_df.values
mom20_np, mom5_np, ex20_np, ex60_np, ex120_np = mom20.values, mom5.values, ex20.values, ex60.values, ex120.values
up20_np, exr_np, pe_pos_np = up_days20.values, ex60_rank250.values, pe_pos.values
corr_np, lvol_np, ok_np = corr_b.values, low_vol.values, ok_mat.values

# 大盘非暴跌闸门（可选）：沪深300 在20日线上方才开仓（避免系统性熊市满仓个股）
b_ma20 = b_ser.rolling(20).mean().values
b_above_ma20 = (b_ser.values >= b_ma20)

def pick_indices(si, rule):
    cand = ok_np[si] & np.isfinite(open_np[si])
    if rule == "R1_动量追高对照":
        score = np.where(cand, mom20_np[si], -np.inf)
        order = np.argsort(-score)
        return [c for c in order[:TOP_N] if cand[c]]
    if rule == "N1_叙事偏离稳定性（持续跑赢非妖股）":
        # 近20日超额>3% 且跑赢天数占比高(>55%)，且5日未暴涨（<15%防连板妖股）、60日未透支（<60%）
        sc = up20_np[si] + 0.5 * np.clip(ex20_np[si] * 10, 0, 1)
        valid = cand & (ex20_np[si] > 0.03) & (up20_np[si] >= 0.55) & (mom5_np[si] < 0.15) & (mom20_np[si] < 0.40)
        score = np.where(valid, sc, -np.inf)
        order = np.argsort(-score)
        return [c for c in order[:TOP_N] if valid[c]]
    if rule == "N2_低起点新叙事启动（原文起点低原则）":
        # 120日超额处于历史低位(<40%分位=原有叙事低)，但近20日超额明显走强转正（新叙事开始偏离）
        sc = ex20_np[si] - 0.5 * ex120_np[si]
        valid = cand & (ex20_np[si] > 0.04) & (exr_np[si] < 0.45) & (mom5_np[si] < 0.18)
        score = np.where(valid, sc, -np.inf)
        order = np.argsort(-score)
        return [c for c in order[:TOP_N] if valid[c]]
    if rule == "N3_反泡沫过滤的相对强度（PE分位<80%安全区）":
        # 相对强度前10，但剔除PE历史分位>80%（折现率过低泡沫区）与5日涨幅>15%的票
        sc = 0.5 * ex20_np[si] + 0.5 * ex60_np[si]
        valid = cand & (ex60_np[si] > 0) & (pe_pos_np[si] < 0.80) & (mom5_np[si] < 0.15) & (np.nan_to_num(pe_df.values[si], nan=20.0) > 0)
        score = np.where(valid, sc, -np.inf)
        order = np.argsort(-score)
        return [c for c in order[:TOP_N] if valid[c]]
    if rule == "N4_低协方差低波叙事（杠铃低风险端）":
        # 与市场相关性低 + 低波动 + 20日超额为正
        valid = cand & (ex20_np[si] > 0) & np.isfinite(corr_np[si])
        sc = np.where(valid, -corr_np[si] - lvol_np[si] * 5.0, -np.inf)
        order = np.argsort(-sc)
        return [c for c in order[:TOP_N] if valid[c]]

def run_bt(rule, freq="wk", gate=False):
    all_d = list(dates)
    if freq == "wk":
        exec_idx = [i for i in range(260, len(all_d)-2) if all_d[i-1].dayofweek == 4]
    else:  # 双周
        fris = [i for i in range(260, len(all_d)-2) if all_d[i-1].dayofweek == 4]
        exec_idx = fris[::2]
    rets_all, dts_all, turns = [], [], []
    prev_set = set()
    hold_len = []
    for k, ei in enumerate(exec_idx):
        si = ei - 1
        chosen = pick_indices(si, rule)
        if gate and not b_above_ma20[si]:
            chosen = []   # 大盘跌破20周线（20日线）则空仓避险
        ei_next = exec_idx[k+1] if k+1 < len(exec_idx) else len(all_d)-1
        n_hold = max(1, len(chosen))
        day_returns = np.zeros(ei_next - ei)
        if chosen:
            day_returns = np.mean(r_oo[ei+1:ei_next+1][:, chosen], axis=1)
        turn = 1.0 - (len(set(chosen) & prev_set) / max(1, len(chosen))) if prev_set else (1.0 if chosen else 0.0)
        if chosen:
            day_returns[0] -= turn * 2 * COST
        rets_all.extend(day_returns.tolist())
        dts_all.extend(all_d[ei+1:ei_next+1])
        turns.append(turn)
        prev_set = set(chosen)
    s = pd.Series(rets_all, index=dts_all)
    s = s[~s.index.duplicated()].sort_index().loc["2019-01-01":]
    nav = (1+s).cumprod(); yrs = len(s)/244.0
    cagr = (nav.iloc[-1]**(1/yrs)-1)*100
    sh = s.mean()*244/(s.std()*np.sqrt(244)) if s.std()>0 else 0
    mdd = (nav/nav.cummax()-1).min()*100
    n_yrs = (s.index[-1]-s.index[0]).days/365.25
    tr_yr = sum(turns)*TOP_N / n_yrs
    yr_ret = {int(y): round(float(((1+g).prod()-1)*100),1) for y, g in s.groupby(s.index.year)}
    return dict(cagr=round(cagr,1), sharpe=round(sh,2), mdd=round(mdd,1), calmar=round(cagr/max(1e-6,abs(mdd)),2), tr_yr=int(round(tr_yr)), yr=yr_ret)

print(f"矩阵与指标就绪（耗时 {time.time()-T0:.1f}s），回测区间 2019-01 ~ 2026-12")
br = bench.pct_change(fill_method=None).fillna(0).loc["2019-01-01":]
b_nav = (1+br).cumprod()
print(f"基准沪深300（2019~2026）：年化 {((b_nav.iloc[-1])**(1/(len(br)/244))-1)*100:.1f}%，最大回撤 {((b_nav/b_nav.cummax()-1).min()*100):.1f}%")

for rule, desc in [
    ("R1_动量追高对照", "纯20日动量追高（对照）"),
    ("N1_叙事偏离稳定性（持续跑赢非妖股）", "叙事偏离稳定性（持续跑赢+非妖股过滤）"),
    ("N2_低起点新叙事启动（原文起点低原则）", "低起点新叙事启动（原文起点低原则）"),
    ("N3_反泡沫过滤的相对强度（PE分位<80%安全区）", "反泡沫相对强度（剔除PE高分位泡沫）"),
    ("N4_低协方差低波叙事（杠铃低风险端）", "低协方差低波叙事（杠铃低风险端）"),
]:
    for gate in [False, True]:
        r = run_bt(rule, "wk", gate=gate)
        print(f"  {desc:26s} {'+大盘20线闸门' if gate else '无大盘闸门    '} → 年化 {r['cagr']}% 夏普 {r['sharpe']} 回撤 {r['mdd']}% 卡玛 {r['calmar']} 年买卖{r['tr_yr']}笔")
        print(f"      分年度: {r['yr']}")
print(f"总耗时 {time.time()-T0:.1f}s")
