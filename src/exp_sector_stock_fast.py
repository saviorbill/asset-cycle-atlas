import os, sys
import numpy as np, pandas as pd
sys.path.insert(0, '.')
from config import CACHE_DIR, DATA_DIR, INDEX_CSV
from theme_map import THEME_MAP

COST = 0.001; TOP_N = 10
df = pd.read_parquet(os.path.join(CACHE_DIR, "audit_stock_sector_df.parquet"))
dates = pd.DatetimeIndex(sorted(df["date"].unique()))
tics = sorted(df["ticker"].unique())

def to_mat(col):
    return df.pivot(index="date", columns="ticker", values=col).reindex(index=dates, columns=tics).values.astype(np.float64)

open_raw = to_mat("open")
open_m = pd.DataFrame(open_raw, index=dates).ffill().values   # 停牌日用前一交易日价格
mom_m = to_mat("mom20"); ret3_m = to_mat("ret3"); ma20_m = to_mat("ma20"); close_m = to_mat("close")
ok_m = df.pivot(index="date", columns="ticker", values="base_ok").reindex(index=dates, columns=tics).fillna(False).values.astype(bool)
theme_list = list(THEME_MAP.keys())
tname2id = {t: i for i, t in enumerate(theme_list)}
theme_arr = np.full(len(tics), -1, dtype=int)
tmap_df = df.drop_duplicates("ticker").set_index("ticker")["theme"]
for t, i in {t: j for j, t in enumerate(tics)}.items():
    if tmap_df.get(t) in tname2id: theme_arr[i] = tname2id[tmap_df.get(t)]

# 日度 open-to-open 收益矩阵：r_oo[i] = open[i]/open[i-1] - 1（归属第 i 天，代表 i-1 开盘买入持有到 i 开盘）
r_oo = np.zeros_like(open_m)
r_oo[1:] = open_m[1:] / open_m[:-1] - 1.0
r_oo = np.nan_to_num(r_oo, nan=0.0)

# 板块得分
th_daily = pd.read_parquet(os.path.join(CACHE_DIR, "theme_daily.parquet"))
th_daily["date"] = pd.to_datetime(th_daily["date"])
px_t = th_daily.pivot(index="date", columns="theme", values="ret_mv").reindex(columns=theme_list).fillna(0)
amt_t = th_daily.pivot(index="date", columns="theme", values="amount").reindex(columns=theme_list).fillna(0)
flow = pd.read_parquet(os.path.join(CACHE_DIR, "sector_flow_daily.parquet"))
f_piv = flow[flow["kind"] == "theme"].pivot(index="date", columns="sector", values="net_mf").reindex(columns=theme_list)
bench = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")["沪深300"].dropna()
px_nav = (1 + px_t).cumprod()
b_nav = (1 + bench.reindex(px_nav.index).ffill().pct_change(fill_method=None).fillna(0)).cumprod()
share = (amt_t.div(amt_t.sum(axis=1).replace(0, np.nan), axis=0)).fillna(0)
sh20 = share.rolling(20, min_periods=10).mean()
flow_ratio = (f_piv.reindex(px_nav.index) / (amt_t.rolling(20, min_periods=10).sum() / 1e8)).fillna(0)

wk_s = pd.Series(px_nav.index, index=px_nav.index).resample("W-FRI").last().dropna().values
sec_score_arr = np.full((len(px_nav), len(theme_list)), np.nan)
for d in wk_s:
    i = px_nav.index.get_loc(d)
    if i < 60 or d < pd.Timestamp("2018-01-01"): continue
    j0 = max(0, i-20)
    rs_sc = ((px_nav.iloc[i]/px_nav.iloc[j0]-1) - (b_nav.iloc[i]/b_nav.iloc[j0]-1)).rank(pct=True).values * 100
    cap_sc = flow_ratio.iloc[i].rank(pct=True).values * 100
    pos_sc = 100 - (sh20.iloc[max(0,i-500):i+1] <= sh20.iloc[i]).mean().values * 100
    val_pos = 1 - (px_nav.values[max(0,i-250):i+1] <= px_nav.values[i]).mean(axis=0)
    sec_score_arr[i] = (0.25*rs_sc + 0.25*cap_sc + 0.15*val_pos*100 + 0.20*pos_sc) / 0.85
sec_daily = pd.DataFrame(sec_score_arr, index=px_nav.index).reindex(dates).ffill().fillna(50.0).values
rel_t = px_nav.div(b_nav.values, axis=0)
atk_score = (0.8*(rel_t/rel_t.shift(120)-1).rank(axis=1,pct=True) + 0.2*(rel_t/rel_t.shift(20)-1).rank(axis=1,pct=True))*100
atk_daily = pd.DataFrame(atk_score.values, index=px_nav.index).reindex(dates).ffill().fillna(50.0).values

def run_bt(hold_days, pick_mode, score_mat, cost=COST):
    all_d = list(dates)
    if hold_days == "wk":
        exec_idx = [i for i in range(260, len(all_d)-2) if all_d[i-1].dayofweek == 4]
    else:
        exec_idx = list(range(260, len(all_d)-2, int(hold_days)))
    rets_all, dts_all, turns = [], [], []
    prev_set = set()
    for k, ei in enumerate(exec_idx):
        si = ei - 1   # 信号日收盘
        top_secs = np.argsort(-score_mat[si])[:3]
        # 用信号日收盘时已知的 open 数据可用性判断，不用未来数据：cand 只看 ok_m[si]
        cand = ok_m[si] & np.isin(theme_arr, top_secs) & np.isfinite(open_raw[si])
        vals = (mom_m[si] if pick_mode == "mom" else ret3_m[si]).copy()
        if pick_mode == "dip":
            up = close_m[si] > ma20_m[si]
            cand_up = cand & up & np.isfinite(vals)
            if cand_up.sum() >= TOP_N: cand = cand_up
            vals[~cand] = np.inf
            order = np.argsort(vals)
        else:
            vals[~cand] = -np.inf
            order = np.argsort(-vals)
        chosen = [c for c in order[:TOP_N] if cand[c]]
        if len(chosen) < 5: continue
        ei_next = exec_idx[k+1] if k+1 < len(exec_idx) else len(all_d)-1
        # 开盘 ei 买入，持有到 ei_next 开盘卖出：收益归属日 t ∈ [ei+1, ei_next]（r_oo[t] = open[t]/open[t-1]-1）
        day_returns = np.mean(r_oo[ei+1:ei_next+1][:, chosen], axis=1)
        keep = len(set(chosen) & prev_set)
        turn = 1.0 - keep / len(chosen)
        # 首日收益 = (1 + 首日日内持有至次日开盘收益)*(1 - 成本) - 1 近似直接减成本
        day_returns[0] -= turn * 2 * cost
        rets_all.extend(day_returns.tolist())
        dts_all.extend(all_d[ei+1:ei_next+1])
        turns.append(turn)
        prev_set = set(chosen)
    s = pd.Series(rets_all, index=dts_all)
    s = s[~s.index.duplicated()].sort_index().loc["2019-01-01":]
    nav = (1+s).cumprod(); yrs = len(s)/244.0
    cagr = (nav.iloc[-1]**(1/yrs)-1)*100
    sh = s.mean()*244/(s.std()*np.sqrt(244))
    mdd = (nav/nav.cummax()-1).min()*100
    n_yrs = (s.index[-1]-s.index[0]).days/365.25
    tr_yr = sum(turns)*TOP_N / n_yrs
    per_chg = np.mean(turns)*TOP_N
    return f"年化 {cagr:.1f}% 夏普 {sh:.2f} 回撤 {mdd:.1f}% ｜ 每次平均换 {per_chg:.1f} 只，年均买卖 {tr_yr:.0f} 笔"

print("=== 修正后回测（2019~2026，10只，次日开盘成交）===")
for label, sm in [("板块五维得分 Top3 内", sec_daily), ("板块进攻动量 Top3 内（对照）", atk_daily)]:
    print(f"\n【{label}】")
    for pm, pl in [("mom", "强板块内追20日动量个股"), ("dip", "强板块内买3日回调个股")]:
        print(f"  ◆ {pl}")
        for hd in [2, 3, 5, "wk"]:
            hds = f"{hd}天调仓" if hd != "wk" else "周频（周五信号周一开盘）"
            print(f"     {hds:22s} → {run_bt(hd, pm, sm)}")

print("\n=== 成本敏感性（板块进攻动量口径）===")
for c, cl in [(0.0, "零成本"), (0.0005, "单边万五"), (0.001, "单边千一"), (0.002, "单边千二")]:
    print(f"  成本 {cl} ｜ 5天动量: {run_bt(5, 'mom', atk_daily, c)} ｜ 2天低吸: {run_bt(2, 'dip', atk_daily, c)}")
