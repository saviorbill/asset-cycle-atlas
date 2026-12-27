# -*- coding: utf-8 -*-
"""离线复现浙商融资反转因子：异常融资流入残差 → 对 20 大主题的 RankIC 与多头超额"""
import os, sys, glob, time
import numpy as np, pandas as pd
import pyarrow.parquet as pq
sys.path.insert(0, '.')
from theme_map import THEME_MAP
from config import DATA_DIR, CACHE_DIR

T0 = time.time()
themes = list(THEME_MAP.keys())
ind2theme = {i: t for t, il in THEME_MAP.items() for i in il}

# 1. 两融个股明细 2015-12 ~ 2026-12（rzye 融资余额）
mfs = sorted(glob.glob(os.path.join(DATA_DIR, "ml_data", "margin_detail", "margin_detail_*.parquet")))
mfs = [f for f in mfs if os.path.basename(f) >= "margin_detail_2015.parquet"]
parts = []
for f in mfs:
    df = pd.read_parquet(f, columns=["trade_date", "ts_code", "rzye"])
    parts.append(df)
mf = pd.concat(parts, ignore_index=True)
mf["date"] = pd.to_datetime(mf["trade_date"].astype(str))
mf["rzye"] = pd.to_numeric(mf["rzye"], errors="coerce")
mf = mf.drop_duplicates(["date", "ts_code"]).sort_values(["ts_code", "date"])
print("两融明细读取:", len(mf), "行", f"{time.time()-T0:.1f}s")

# 2. 个股行情（close, close_raw, float_share, amount）从主面板读取并计算20日涨幅与流通市值
p_path = os.path.join(DATA_DIR, "panel_csi_all_full.parquet")
px = pq.read_table(p_path, columns=["date", "ticker", "close", "close_raw", "float_share"],
                   filters=[("date", ">=", pd.Timestamp("2015-12-01").to_pydatetime())]).to_pandas()
px = px.rename(columns={"ticker": "ts_code"})
px = px.sort_values(["ts_code", "date"], ignore_index=True)
g = px.groupby("ts_code", sort=False)
px["mom20"] = g["close"].pct_change(20)
px["float_mv"] = pd.to_numeric(px["close_raw"], errors="coerce") * pd.to_numeric(px["float_share"], errors="coerce") * 1e4  # 流通市值（元，float_share 万股? 验证量级）

# 校验 float_mv 量级：Tushare daily_basic 的 float_share 单位是万股，close 元 → 市值元 = close * float_share * 1e4
sb = pd.read_csv(os.path.join(DATA_DIR, "stock_basic_all.csv"), usecols=["ts_code", "industry"]).dropna(subset=["industry"])
sb["theme"] = sb["industry"].map(ind2theme)
px = px.merge(sb[["ts_code", "theme"]], on="ts_code", how="inner")
px = px[px["theme"].notna()].dropna(subset=["rzye_merge"] if "rzye_merge" in px.columns else [])
# 合并两融
m = px.merge(mf[["date", "ts_code", "rzye"]], on=["date", "ts_code"], how="left").sort_values(["ts_code", "date"], ignore_index=True)
mg = m.groupby("ts_code", sort=False)
m["rzye_chg5"] = mg["rzye"].diff(5)
m["rzye_chg10"] = mg["rzye"].diff(10)
print("合并行情与两融完成:", len(m), "行", f"{time.time()-T0:.1f}s")

# 主题日度收益
th = pd.read_parquet(os.path.join(CACHE_DIR, "theme_daily.parquet"))
th["date"] = pd.to_datetime(th["date"])
px_t = th.pivot(index="date", columns="theme", values="ret_mv").reindex(columns=themes).fillna(0)
cal = px_t.index

def build_factor(chg_col, mom_window, top_pct, weight_mode, std_win=120):
    # 截面筛选：近期涨幅前 top_pct 的个股（每股票相对当日截面排名）
    df_s = m.copy()
    df_s["mom_rank"] = df_s.groupby("date")["mom20"].rank(pct=True)
    df_s = df_s[df_s["mom_rank"] >= (1 - top_pct)]
    # 聚合到主题：流通市值加权 = sum(变化额)/sum(流通市值)；等权 = mean(变化率)
    if weight_mode == "mv":
        df_s["w_rzye"] = df_s["rzye"] * 0 + df_s[chg_col].fillna(0)   # 变化额元
        num = df_s.groupby(["date", "theme"])["w_rzye"].sum().unstack()
        den = df_s.groupby(["date", "theme"])["float_mv"].sum().unstack()
        inten = (num / den.replace(0, np.nan)).reindex(cal).fillna(0.0)   # 融资流入/流通市值
    else:
        df_s["r_rate"] = df_s[chg_col] / df_s["rzye"].replace(0, np.nan)
        inten = df_s.groupby(["date", "theme"])["r_rate"].mean().unstack().reindex(cal).fillna(0.0)
    # 时序标准化：除以过去半年(120日)滚动标准差
    z_inten = inten / inten.rolling(std_win, min_periods=40).std().replace(0, np.nan)
    # 截面回归残差：y = z_inten 对 x = 主题近 mom_window 日涨跌幅
    nav_t = (1 + px_t).cumprod()
    mom_sec = nav_t / nav_t.shift(mom_window) - 1.0
    resid = pd.DataFrame(index=cal, columns=themes, dtype=float)
    for d in cal:
        x = mom_sec.loc[d].values; y = z_inten.loc[d].values
        mask = np.isfinite(x) & np.isfinite(y)
        if mask.sum() < 10: continue
        xv, yv = x[mask], y[mask]
        A = np.vstack([xv, np.ones(len(xv))]).T
        coef, *_ = np.linalg.lstsq(A, yv, rcond=None)
        pred = coef[0] * x + coef[1]
        r = np.full(len(x), np.nan); r[mask] = y[mask] - pred[mask]
        resid.loc[d] = r
    return resid

# 周频（周五信号 T+1 起）与月频（月末信号）RankIC 与未来 5/20 日收益
dates_wk = pd.Series(cal, index=cal).resample("W-FRI").last().dropna().values
dates_m = pd.Series(cal, index=cal).resample("ME").last().dropna().values

for label, params in [
    ("流通市值加权·10日变化·涨幅前30%·回归窗口20日", ("rzye_chg10", 20, 0.3, "mv")),
    ("流通市值加权·5日变化·涨幅前50%·回归窗口20日", ("rzye_chg5", 20, 0.5, "mv")),
    ("等权聚合·10日变化·涨幅前30%·回归窗口20日", ("rzye_chg10", 20, 0.3, "eq")),
    ("流通市值加权·10日变化·全部股票(不筛涨幅)·回归20日", ("rzye_chg10", 20, 1.0, "mv")),
]:
    res = build_factor(*params)
    # T+1 滞后（两融 T+1 日才公布完整，收盘后信号次日执行）
    res_l = res.shift(1)
    ics_w, ics_m = [], []
    ret_w, ret_m = [], []
    # 周频多头组合（选残差最低的5个主题等权）
    top_long_r = []
    for i, d in enumerate(dates_wk):
        if d < pd.Timestamp("2017-01-01") or d not in cal: continue
        i0 = cal.get_loc(d)
        if i0 + 6 >= len(cal): continue
        r_fac = res_l.loc[d]
        f5 = (1 + px_t.iloc[i0+1:i0+6]).prod(axis=0) - 1
        df_ic = pd.concat([r_fac, f5], axis=1).dropna()
        if len(df_ic) >= 12:
            ic_v = df_ic.iloc[:, 0].corr(df_ic.iloc[:, 1], method="spearman"); 
            if np.isfinite(ic_v): ics_w.append(ic_v)
        # 选残差最低的 5 个主题做多（异常融资流入最低→预期反转上涨），下周收益
        bot5 = list(df_ic.sort_values(df_ic.columns[0]).index[:5])
        if bot5:
            ret_w.append((d, float(px_t[bot5].iloc[i0+1:i0+6].mean(axis=1).mean() * 5)))  # 近似周收益
    # 精确算多头组合净值（周度调仓）
    wk_dates_valid = [d for d in dates_wk if d >= pd.Timestamp("2017-01-01") and d in cal and cal.get_loc(d) + 6 < len(cal)]
    navs, r_bench, prev_h = [1.0], [], []
    cur_w = pd.Series(0.0, index=themes)
    port_daily = []
    # 逐周循环精确算周度收益与换手
    wk_rets, wk_b_rets = [], []
    for i, d in enumerate(wk_dates_valid[:-1]):
        d_next = wk_dates_valid[i+1]
        i0, i1 = cal.get_loc(d), cal.get_loc(d_next)
        rf = res_l.loc[d].dropna()
        if len(rf) < 12: continue
        bot5 = list(rf.sort_values().index[:5])
        # 本周持有期 i0+1 ~ i1（信号日次日收盘至下周末收盘近似，扣双边万五换手）
        r_p = float(((1 + px_t[bot5].iloc[i0+1:i1+1]).prod() - 1).mean())
        r_b = float(((1 + px_t.iloc[i0+1:i1+1]).prod() - 1).mean())
        turn = 1 - len(set(bot5) & set(prev_h)) / 5.0
        wk_rets.append(r_p - turn * 0.001)
        wk_b_rets.append(r_b)
        prev_h = bot5
    sr, sb = pd.Series(wk_rets), pd.Series(wk_b_rets)
    nav, bn = (1+sr).cumprod(), (1+sb).cumprod()
    yrs = len(sr)/52.0
    ann_ex = (nav.iloc[-1]/bn.iloc[-1])**(1/yrs)-1
    m_ex = (1+sr.resample('ME').prod() if False else 0)
    # 月度超额胜率（近似用周度月频重采样）
    s_r_w = pd.Series(wk_rets); s_b_w = pd.Series(wk_b_rets)
    print(f"\n【{label}】")
    print(f"  周度 RankIC 均值 = {np.mean(ics_w):+.4f}（ICIR 年化 {np.mean(ics_w)/np.std(ics_w)*np.sqrt(52):+.2f}）｜ 因子方向{'负向反转(符合预期)' if np.mean(ics_w)<0 else '正向'}")
    print(f"  残差最低 Top5 多头组合：年化收益 {(nav.iloc[-1]**(1/yrs)-1)*100:.1f}%（基准等权 {(bn.iloc[-1]**(1/yrs)-1)*100:.1f}%），年化超额约 {ann_ex*100:+.1f}%")
print(f"\n总耗时 {time.time()-T0:.1f}s")
