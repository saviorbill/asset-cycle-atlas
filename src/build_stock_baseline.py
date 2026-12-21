# -*- coding: utf-8 -*-
"""A股个股量化选股基线（Ridge vs LightGBM，Top 10 持仓、双周调仓，严格无未来函数）。

- 股票池：剔除北交所、上市未满120交易日、当日ST/退市整理期（按历史更名区间）、停牌股；20日日均额≥5000万。
- 特征：动量/反转、波动、均线偏离、距高点、换手率、非流动性、估值、规模、大单资金流（截面分位标准化）。
- 标签：周五收盘出信号 → 下一交易日开盘价买入 → 持有 10 个交易日开盘价卖出，收益减当日股票池中位数。
- 训练：按年扩展窗口 walk-forward，训练集末尾与预测起点之间 purge 20 个自然日。
- 组合：Top 10 等权（各10%），已持仓仍在 Top 20 内则保留；涨停开盘买不进顺延；单边千一成本。
"""
import json
import os
import sys
import time

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR, CACHE_DIR  # noqa: E402

OUT_JSON = os.path.join(CACHE_DIR, "stock_baseline_results.json")
HOLD_N = 10
BUFFER_N = 20
COST = 0.001          # 单边千一（含佣金、印花税、滑点）
HOLD_DAYS = 10        # 双周（10 个交易日）
MIN_AMT20 = 5e7       # 近 20 日日均成交额 ≥ 5000 万


def load_base():
    cols = ["date", "ticker", "open", "high", "low", "close", "close_raw", "volume",
            "amount", "total_mv", "turnover_rate", "pe", "pb", "ps_ttm", "dv_ttm"]
    df = pd.read_parquet(os.path.join(DATA_DIR, "panel_csi_all_full.parquet"), columns=cols)
    df["date"] = pd.to_datetime(df["date"])
    sb = pd.read_csv(os.path.join(DATA_DIR, "stock_basic_all.csv"), usecols=["ts_code", "name", "industry", "list_date", "market"])
    df = df.merge(sb, left_on="ticker", right_on="ts_code", how="left").drop(columns=["ts_code"])
    return df.sort_values(["ticker", "date"], ignore_index=True)


def add_features(df):
    t0 = time.time()
    g = df.groupby("ticker", sort=False)
    ret = g["close"].pct_change(fill_method=None)
    for w in [5, 10, 20, 60, 120, 250]:
        df["mom%d" % w] = g["close"].pct_change(w, fill_method=None)
    df["vol20"] = ret.groupby(df["ticker"], sort=False).rolling(20, min_periods=15).std().reset_index(level=0, drop=True)
    df["vol60"] = ret.groupby(df["ticker"], sort=False).rolling(60, min_periods=40).std().reset_index(level=0, drop=True)
    for w in [20, 60, 250]:
        ma = g["close"].rolling(w, min_periods=max(10, w // 2)).mean().reset_index(level=0, drop=True)
        df["ma%d_dev" % w] = df["close"] / ma - 1
    hi250 = g["close"].rolling(250, min_periods=60).max().reset_index(level=0, drop=True)
    hi60 = g["close"].rolling(60, min_periods=20).max().reset_index(level=0, drop=True)
    df["high250"] = df["close"] / hi250 - 1
    df["dd60"] = df["close"] / hi60 - 1
    df["turn20"] = g["turnover_rate"].rolling(20, min_periods=15).mean().reset_index(level=0, drop=True)
    df["turn60"] = g["turnover_rate"].rolling(60, min_periods=40).mean().reset_index(level=0, drop=True)
    df["turn_ratio"] = df["turn20"] / df["turn60"].replace(0, np.nan)
    amt20 = g["amount"].rolling(20, min_periods=15).mean().reset_index(level=0, drop=True)
    df["log_amt20"] = np.log(amt20.clip(lower=1))
    df["amihud20"] = (ret.abs() / df["amount"].clip(lower=1)).groupby(df["ticker"], sort=False).rolling(20, min_periods=15).mean().reset_index(level=0, drop=True) * 1e8
    df["log_mv"] = np.log(df["total_mv"].clip(lower=1))
    df["ep"] = (1.0 / df["pe"].replace(0, np.nan)).clip(-1, 1)
    df["bp"] = (1.0 / df["pb"].replace(0, np.nan)).clip(-1, 1)
    df["sp"] = (1.0 / df["ps_ttm"].replace(0, np.nan)).clip(-1, 1)
    df["dv"] = df["dv_ttm"].fillna(0)

    # 个股大单+超大单净流入（20 日占成交额比）
    mf_fp = os.path.join(DATA_DIR, "alt_moneyflow_tushare.csv")
    if os.path.exists(mf_fp):
        mf = pd.read_csv(mf_fp, usecols=["ts_code", "trade_date", "buy_lg_amount", "sell_lg_amount", "buy_elg_amount", "sell_elg_amount"])
        mf["date"] = pd.to_datetime(mf["trade_date"].astype(str), errors="coerce")
        mf["main"] = (mf["buy_lg_amount"] + mf["buy_elg_amount"] - mf["sell_lg_amount"] - mf["sell_elg_amount"]) * 1e4
        mf = mf[["date", "ts_code", "main"]].dropna()
        df = df.merge(mf, left_on=["date", "ticker"], right_on=["date", "ts_code"], how="left").drop(columns=["ts_code"], errors="ignore")
        df = df.sort_values(["ticker", "date"], ignore_index=True)
        g2 = df.groupby("ticker", sort=False)
        mf20 = g2["main"].rolling(20, min_periods=10).sum().reset_index(level=0, drop=True)
        amt20_sum = g2["amount"].rolling(20, min_periods=10).sum().reset_index(level=0, drop=True)
        df["mf20"] = mf20 / amt20_sum.replace(0, np.nan)
    else:
        df["mf20"] = np.nan
    print("特征计算完成（%.1fs）" % (time.time() - t0), flush=True)
    return df


def build_st_mask(df):
    """按历史更名区间标记 ST/*ST/退市整理期（含当前名称含 ST/退 但无更名记录者）。"""
    nc_fp = os.path.join(DATA_DIR, "ml_data", "namechange", "namechange_all.parquet")
    nc = pd.read_parquet(nc_fp)
    bad = nc[nc["name"].astype(str).str.contains("ST|退", na=False)].copy()
    bad["start"] = pd.to_datetime(bad["start_date"].astype(str), errors="coerce")
    bad["end"] = pd.to_datetime(bad["end_date"].astype(str), errors="coerce").fillna(pd.Timestamp("2099-12-31"))
    intervals = {k: list(zip(g["start"], g["end"])) for k, g in bad.groupby("ts_code")}
    cur_bad = set(df.loc[df["name"].astype(str).str.contains("ST|退", na=False), "ticker"].unique()) - set(bad["ts_code"].unique())

    dates = df["date"].values
    tk = df["ticker"].values
    mask = np.isin(tk, list(cur_bad))
    for code, ivs in intervals.items():
        idx = np.flatnonzero(tk == code)
        if not len(idx):
            continue
        d = dates[idx]
        m = np.zeros(len(idx), dtype=bool)
        for s, e in ivs:
            m |= (d >= np.datetime64(s)) & (d <= np.datetime64(e))
        mask[idx] = m
    return mask


FEATURES = ["mom5", "mom10", "mom20", "mom60", "mom120", "mom250", "vol20", "vol60",
            "ma20_dev", "ma60_dev", "ma250_dev", "high250", "dd60", "turn20", "turn60",
            "turn_ratio", "log_amt20", "amihud20", "log_mv", "ep", "bp", "sp", "dv", "mf20"]


def main():
    df = load_base()
    df = add_features(df)

    # 上市天数（按面板内交易日计数）
    df["bar_n"] = df.groupby("ticker", sort=False).cumcount()
    df["st_mask"] = build_st_mask(df)
    df["amt20"] = df.groupby("ticker", sort=False)["amount"].rolling(20, min_periods=15).mean().reset_index(level=0, drop=True)

    # 周五截面采样 + 下一交易日开盘买入 / H 日后开盘卖出（向量化 shift）
    cal = pd.DatetimeIndex(sorted(df["date"].unique()))
    fri_set = set(pd.Series(cal, index=cal).resample("W-FRI").last().dropna())
    df["is_fri"] = df["date"].isin(fri_set)
    g = df.groupby("ticker", sort=False)
    buy_open = g["open"].shift(-1)
    sell_open = g["open"].shift(-(HOLD_DAYS + 1))
    df["label"] = sell_open / buy_open - 1.0

    uni = df[df["is_fri"] & (df["market"] != "北交所") & (df["bar_n"] >= 120)
             & (~df["st_mask"]) & (df["volume"] > 0) & (df["amt20"] >= MIN_AMT20)
             & (df["close_raw"] >= 2.0)
             & (df["date"] >= "2017-01-01")].copy()

    # 截面分位标准化特征 + 超额标签（减当日中位数）
    uni["ex_ret"] = uni["label"] - uni.groupby("date")["label"].transform("median")
    rk = uni.groupby("date")[FEATURES].rank(pct=True) - 0.5
    for c in FEATURES:
        uni[c] = rk[c].astype(np.float32)

    dates = sorted(uni["date"].unique())
    print("周五股票池截面数 %d，时间 %s ~ %s" % (len(dates), str(dates[0].date()), str(dates[-1].date())), flush=True)

    # 按年 walk-forward（训练集末尾 purge 20 天）
    uni["year"] = uni["date"].dt.year
    preds = []
    for yr in range(2020, 2027):
        te = uni[uni["year"] == yr]
        if not len(te):
            continue
        cut = pd.Timestamp("%d-01-01" % yr) - pd.Timedelta(days=20)
        tr = uni[(uni["date"] < cut) & uni["ex_ret"].notna()].dropna(subset=FEATURES)
        if len(tr) < 5000:
            continue
        X_tr, y_tr = tr[FEATURES].values, tr["ex_ret"].clip(-0.3, 0.3).values
        ridge = Ridge(alpha=10.0).fit(X_tr, y_tr)
        lgbm = lgb.LGBMRegressor(n_estimators=300, learning_rate=0.03, num_leaves=31,
                                 subsample=0.8, colsample_bytree=0.8, reg_lambda=5.0, random_state=42, n_jobs=4, verbose=-1)
        lgbm.fit(X_tr, y_tr)
        te = te.copy()
        X_te = te[FEATURES].fillna(0).values
        te["p_ridge"] = ridge.predict(X_te)
        te["p_lgbm"] = lgbm.predict(X_te)
        preds.append(te)
        print("  训练 ≤%s（%d 样本）→ 预测 %d 年（%d 行）" % (str(cut.date()), len(tr), yr, len(te)), flush=True)

    P = pd.concat(preds, ignore_index=True)
    P.to_parquet(os.path.join(CACHE_DIR, "stock_baseline_preds.parquet"), index=False)
    # 精确逐日回测：Top10 等权 + Top20 缓冲，双周调仓，单边千一
    # 生成个股日度收益矩阵（仅保留入选过的股票以节省内存）
    picked_codes = set(P["ticker"].unique())
    daily = df[df["ticker"].isin(picked_codes) & (df["date"] >= "2020-01-01")].copy()
    daily["ret_cc"] = daily.groupby("ticker", sort=False)["close"].pct_change(fill_method=None)
    daily["ret_co"] = daily["close"] / daily["open"] - 1.0
    daily["ret_oc"] = daily["open"] / daily.groupby("ticker", sort=False)["close"].shift(1) - 1.0
    ret_cc = daily.pivot(index="date", columns="ticker", values="ret_cc")
    ret_co = daily.pivot(index="date", columns="ticker", values="ret_co")
    ret_oc = daily.pivot(index="date", columns="ticker", values="ret_oc")
    trade_days = list(ret_cc.index)

    all_dates = sorted(P["date"].unique())
    results = {}
    for model in ["p_ridge", "p_lgbm"]:
        ic_list, picks_log, turn_list = [], [], []
        daily_rets = {}
        cur_hold = []
        for i, d in enumerate(all_dates):
            if i % 2 != 0:
                continue
            grp = P[P["date"] == d].dropna(subset=[model])
            valid = grp[grp["label"].notna()]
            if len(valid) >= 30:
                ic_list.append(valid[model].corr(valid["label"], method="spearman"))
            rk = grp.sort_values(model, ascending=False)
            top20 = list(rk.head(BUFFER_N)["ticker"])
            keep = [t for t in cur_hold if t in top20]
            chosen = list(keep)
            for t in rk["ticker"]:
                if len(chosen) >= HOLD_N:
                    break
                if t not in chosen:
                    chosen.append(t)
            # 买入日为下一交易日，卖出日为下下个调仓周的买入日
            if d not in trade_days:
                continue
            di = trade_days.index(d)
            if di + 1 >= len(trade_days):
                continue
            b0 = trade_days[di + 1]
            b1 = None
            if i + 2 < len(all_dates) and all_dates[i + 2] in trade_days:
                j1 = trade_days.index(all_dates[i + 2]) + 1
                if j1 < len(trade_days):
                    b1 = trade_days[j1]
            win = [t for t in trade_days if b0 <= t < b1] if b1 is not None else [t for t in trade_days if b0 <= t]
            if not win:
                continue
            turn = len([t for t in cur_hold if t not in chosen]) / HOLD_N if cur_hold else 1.0
            turn_list.append(turn)
            for k, day in enumerate(win):
                if k == 0:
                    # 换仓日：旧仓开盘卖出，新仓开盘买入并持有至收盘
                    r_oc = float(ret_oc.loc[day, cur_hold].mean()) if cur_hold else 0.0
                    cost = turn * COST * 2 if cur_hold else COST
                    r = r_oc + float(ret_co.loc[day, chosen].mean()) - cost
                else:
                    r = float(ret_cc.loc[day, chosen].mean())
                daily_rets[day] = r
            picks_log.append(dict(date=str(d.date()), picks=list(grp[grp["ticker"].isin(chosen)].sort_values(model, ascending=False)["ticker"])))
            cur_hold = chosen

        rs = pd.Series(daily_rets).sort_index()
        nav = (1 + rs).cumprod()
        yrs = len(rs) / 252.0
        cagr = (nav.iloc[-1] ** (1 / yrs) - 1) * 100
        sharpe = rs.mean() / rs.std() * np.sqrt(252)
        mdd = (nav / nav.cummax() - 1).min() * 100
        ic_mean = float(np.nanmean(ic_list))
        icir = ic_mean / float(np.nanstd(ic_list))
        yearly = {int(y): round(float(((1 + g).prod() - 1) * 100), 1) for y, g in rs.groupby(rs.index.year)}
        # 最新一期持仓补充股票名称
        sb_nm = pd.read_csv(os.path.join(DATA_DIR, "stock_basic_all.csv")).set_index("ts_code")["name"].to_dict()
        latest = picks_log[-1] if picks_log else None
        if latest:
            latest["picks_named"] = ["%s(%s)" % (sb_nm.get(t, t), t) for t in latest["picks"]]
        results[model] = dict(
            cagr=round(float(cagr), 2), sharpe=round(float(sharpe), 2), mdd=round(float(mdd), 2),
            calmar=round(float(cagr / abs(mdd)), 2), turnover_annual=round(float(np.mean(turn_list) * 26), 1),
            rank_ic=round(ic_mean, 4), icir=round(icir, 3), yearly=yearly, latest_picks=latest,
        )
        print("\n=== %s（Top10 双周调仓，单边千一）===" % model)
        print("  年化 %+.2f%% ｜ 夏普 %.2f ｜ 最大回撤 %.2f%% ｜ 卡玛 %.2f ｜ 年换手 %.1f 倍 ｜ RankIC %.4f (ICIR %.2f)" % (
            cagr, sharpe, mdd, cagr / abs(mdd), np.mean(turn_list) * 26, ic_mean, icir))
        print("  分年度:", yearly)
        print("  最差5个交易日:", {str(k.date()): round(float(v) * 100, 2) for k, v in rs.nsmallest(5).items()})
        if latest:
            print("  最新持仓(%s): %s" % (latest["date"], "、".join(latest["picks_named"])))

    json.dump(results, open(OUT_JSON, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("\n结果已保存 → %s" % OUT_JSON)


if __name__ == "__main__":
    main()
