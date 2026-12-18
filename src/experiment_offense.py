# -*- coding: utf-8 -*-
"""进攻型板块轮动实验：集中持仓 + 相对强度 + 新高突破 + 放量 + 资金流"""
import os
import sys
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import CACHE_DIR, INDEX_CSV  # noqa: E402

COST = 0.0005


def stats(nav, rets, dates):
    yrs = (dates[-1] - dates[0]).days / 365.25
    cagr = (nav.iloc[-1] ** (1 / yrs) - 1) * 100
    mdd = (nav / nav.cummax() - 1).min() * 100
    sh = rets.mean() / rets.std() * np.sqrt(252) if rets.std() > 0 else 0
    return cagr, mdd, sh, cagr / abs(mdd) if mdd < 0 else 0


def run():
    th = pd.read_parquet(os.path.join(CACHE_DIR, "theme_daily.parquet"))
    th["date"] = pd.to_datetime(th["date"])
    cal = pd.DatetimeIndex(sorted(th["date"].unique()))
    ret = th.pivot(index="date", columns="theme", values="ret_mv").reindex(cal).fillna(0)
    amt = th.pivot(index="date", columns="theme", values="amount").reindex(cal).fillna(0)
    fl = pd.read_parquet(os.path.join(CACHE_DIR, "sector_flow_daily.parquet"))
    fl = fl[fl["kind"] == "theme"].pivot(index="date", columns="sector", values="net_mf").reindex(cal).fillna(0).reindex(columns=ret.columns, fill_value=0)
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")["沪深300"].dropna().reindex(cal).ffill()
    b_ret = px.pct_change(fill_method=None).fillna(0)
    b_nav = px / px.iloc[0]

    nav = (1 + ret).cumprod()
    rel = nav.div(b_nav, axis=0)

    # 信号库（全部只使用当日及以前数据）
    sigs = {}
    for w in [20, 60, 120]:
        sigs["rs%d" % w] = rel / rel.shift(w) - 1
    # 新高接近度：相对强弱 / 过去120日最高相对强弱
    sigs["brk120"] = rel / rel.rolling(120).max()
    sigs["brk250"] = rel / rel.rolling(250).max()
    # 量能放大：5日均额 / 60日均额
    vol_surge = amt.rolling(5).mean() / amt.rolling(60).mean().replace(0, np.nan)
    sigs["vol_surge"] = vol_surge
    # 放量动量：60日超额收益 × 量能放大分位
    sigs["mom_vol"] = sigs["rs60"].rank(axis=1, pct=True) * 0.7 + vol_surge.rank(axis=1, pct=True) * 0.3
    # 突破+放量：相对120日新高程度 + 量能
    sigs["brk_vol"] = sigs["brk120"].rank(axis=1, pct=True) * 0.6 + vol_surge.rank(axis=1, pct=True) * 0.4
    # 资金流加速度：5日净流入占比 - 20日净流入占比
    r5_mf = fl.rolling(5).sum() / amt.rolling(5).sum().replace(0, np.nan)
    r20_mf = fl.rolling(20).sum() / amt.rolling(20).sum().replace(0, np.nan)
    sigs["mf_acc"] = (r5_mf - r20_mf).rank(axis=1, pct=True)
    # 复合进攻：60日动量 + 120日突破 + 资金流加速度
    sigs["off_combo"] = (0.4 * sigs["rs60"].rank(axis=1, pct=True)
                         + 0.35 * sigs["brk120"].rank(axis=1, pct=True)
                         + 0.25 * sigs["mf_acc"])

    # 调仓日
    fri = [d for d in pd.Series(cal, index=cal).resample("W-FRI").last().dropna() if d >= pd.Timestamp("2017-01-01")]
    start_i = cal.get_loc(fri[0])
    daily_dates = cal[start_i:]
    day_pos = {d: k for k, d in enumerate(daily_dates)}
    ret_v = ret.loc[daily_dates]
    fri_set = set(fri)

    results = []
    for sname, sig in sigs.items():
        for topn in [1, 2, 3, 5]:
            for step in [1, 2, 4]:
                w_cur = np.zeros(ret.shape[1])
                r_list, turn_sum = [], 0.0
                cols = list(ret.columns)
                for k, dt in enumerate(daily_dates):
                    r_p = float((w_cur * ret_v.iloc[k].values).sum()) if k > 0 else 0.0
                    if dt in fri_set:
                        fi = fri.index(dt)
                        if fi % step == 0:
                            s = sig.loc[dt].dropna()
                            top = s.nlargest(topn).index
                            w_new = np.zeros(ret.shape[1])
                            for t in top:
                                w_new[cols.index(t)] = 1.0 / topn
                            turn = float(np.abs(w_new - w_cur).sum() / 2.0)
                            r_p -= turn * COST * 2
                            turn_sum += turn
                            w_cur = w_new
                    r_list.append(r_p)
                r_s = pd.Series(r_list, index=daily_dates)
                nav_s = (1 + r_s).cumprod()
                cagr, mdd, sh, calmar = stats(nav_s, r_s, daily_dates)
                oos_s = r_s.loc["2022-01-01":]
                oos_cagr, _, _, _ = stats((1 + oos_s).cumprod(), oos_s, oos_s.index)
                yrs = (daily_dates[-1] - daily_dates[0]).days / 365.25
                results.append(dict(sig=sname, topn=topn, freq="周频" if step == 1 else ("%d周" % step),
                                    cagr=cagr, mdd=mdd, sharpe=sh, calmar=calmar, oos_cagr=oos_cagr, turn=turn_sum / yrs))

    df = pd.DataFrame(results)
    # 打印周频下各信号 Top1/2/3/5 表现
    print("=== 周频调仓 · 不剔拥挤 · 满仓集中 ===")
    sub = df[df["freq"] == "周频"].sort_values("cagr", ascending=False)
    print(sub.to_string(index=False, formatters={c: "{:+.2f}%".format for c in ["cagr", "mdd", "oos_cagr"]} | {"sharpe": "{:.2f}".format, "calmar": "{:.2f}".format, "turn": "{:.1f}x".format}))
    print("\n=== 全部频率中 卡玛/夏普 前 12 ===")
    print(df.sort_values("sharpe", ascending=False).head(12).to_string(index=False, formatters={c: "{:+.2f}%".format for c in ["cagr", "mdd", "oos_cagr"]} | {"sharpe": "{:.2f}".format, "calmar": "{:.2f}".format, "turn": "{:.1f}x".format}))
    print("\n=== 2022年后年化 前 10 ===")
    print(df.sort_values("oos_cagr", ascending=False).head(10).to_string(index=False, formatters={c: "{:+.2f}%".format for c in ["cagr", "mdd", "oos_cagr"]} | {"sharpe": "{:.2f}".format, "calmar": "{:.2f}".format, "turn": "{:.1f}x".format}))


if __name__ == "__main__":
    run()
