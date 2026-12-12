# -*- coding: utf-8 -*-
"""复现：广发金工《考虑预期改善及底部特征的行业轮动策略》（2022-02-25，史庆盛/罗军/安宁宁）

研报原规则（82 个申万二级行业，每月末调仓，取四条件交集等权；空集回退全行业等权）：
  1. 长期底部：MA180 / MA1100 最小前 40
  2. 短期动量：MA40 / MA180 最大前 35
  3. 预期改善：(当月一致预期ROE − 上月一致预期ROE)/|上月一致预期ROE| 最大前 40
  4. 资金流向：rank(月北上净流入/流通市值) + rank(月净主动买入额/流通市值) 最小前 35
基准：82 行业等权（研报为剔除其他休闲服务/其他轻工制造后的全行业等权）。

本地数据差异（如实标注）：
  - 行业行情：akshare index_hist_sw 拉取的 SW2014 二级指数收盘（申万官网），“券商”对应 SW2014“证券”；
  - 一致预期 ROE 为 Wind/朝阳永续付费数据，本地无，使用「已披露财报 ROE 同比改善率」代理
    （fina_indicator_tushare_full.csv，严格按 ann_date ≤ 调仓日可见，行业取中位数）；
  - 净主动买入额用大单+超大单净买入（alt_moneyflow_tushare.csv）代理；
  - 北向流入用北向持股月度股数变化 × 股价 / 流通市值（alt_hk_hold_tushare.csv，2016-06 起，
    此前月份仅用主动资金流排序）。
输出：原窗口（2016-04~2022-01）与发布后样本外（2022-02~2026-11）对比，月频 + 季频。
"""
import glob
import os
import sys

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import PANEL_PARQUET, DATA_DIR  # noqa: E402

L2_DIR = os.path.join(DATA_DIR, "ml_data", "sw_l2_daily")
REPORT82 = "化学制品 专用设备 电子制造 航空装备 金属制品 视听器材 塑料 专业零售 专业工程 石油化工 包装印刷 煤炭开采 农产品加工 汽车服务 银行 黄金 元件 保险 高低压设备 纺织制造 园区开发 化学纤维 造纸 种植业 地面兵装 酒店 计算机应用 房地产开发 旅游综合 电机 医疗服务 光学光电子 医药商业 其他交运设备 燃气 电力 服装家纺 饮料制造 生物制品 工业金属 橡胶 家用轻工 证券 通信设备 中药 物流 化学制药 电源设备 畜禽养殖 汽车零部件 一般零售 船舶制造 半导体 高速公路 景点 医疗器械 玻璃制造 金属非金属新材料 汽车整车 房屋建设 航天装备 电气自动化设备 互联网传媒 航运 水泥制造 营销传播 计算机设备 饲料 港口 综合 其他电子 钢铁 其他建材 通用机械 食品加工 稀有金属 公交 基础建设 贸易 化学原料 白色家电 园林工程".split()


def load_industry_close():
    cls = pd.read_parquet(glob.glob(os.path.join(DATA_DIR, "ml_data", "index_classify", "*"))[0])
    l2 = cls[cls.level == "L2"][["index_code", "industry_name"]]
    name_map = dict(zip(l2.index_code.str.split(".").str[0], l2.industry_name))
    series = {}
    for code, nm in name_map.items():
        fp = os.path.join(L2_DIR, code + ".parquet")
        if not os.path.exists(fp):
            continue
        d = pd.read_parquet(fp)
        s = pd.Series(pd.to_numeric(d["收盘"], errors="coerce").values,
                      index=pd.to_datetime(d["日期"]), name=nm)
        series[nm] = s[~s.index.duplicated(keep="last")].sort_index()
    return pd.DataFrame(series)


def load_membership():
    m = pd.read_parquet(glob.glob(os.path.join(DATA_DIR, "ml_data", "index_member", "*"))[0])
    l2 = pd.read_parquet(glob.glob(os.path.join(DATA_DIR, "ml_data", "index_classify", "*"))[0])
    l2 = l2[l2.level == "L2"].set_index("index_code")["industry_name"]
    m["l2_name"] = m.l2_code.map(l2)
    m["in_dt"] = pd.to_datetime(m.in_date, errors="coerce")
    m["out_dt"] = pd.to_datetime(m.out_date, errors="coerce").fillna(pd.Timestamp("2099-12-31"))
    return m[["ts_code", "l2_name", "in_dt", "out_dt"]].dropna(subset=["l2_name"])


def main():
    print("加载申万二级行情…", flush=True)
    ic = load_industry_close()
    universe = [c for c in REPORT82 if c in ic.columns]
    ic = ic[universe].sort_index()
    print("行业数：%d，行情 %s → %s" % (len(universe), ic.index.min().date(), ic.index.max().date()))

    ma180, ma1100 = ic.rolling(180).mean(), ic.rolling(1100, min_periods=500).mean()
    ma40 = ic.rolling(40).mean()
    f_long = ma180 / ma1100
    f_short = ma40 / ma180
    ret_m = ic.resample("ME").last().pct_change(fill_method=None)

    # 月末交易日（从 2016-03 起，需约 4.5 年均线历史）
    cal = ic.loc["2015-12-01":].index
    me_dates = pd.Series(cal, index=cal).groupby(cal.to_period("M")).max().values
    me_dates = pd.DatetimeIndex(me_dates)

    print("加载个股面板与成分归属…", flush=True)
    mem = load_membership()
    pnl = pq.read_table(PANEL_PARQUET, columns=["date", "ticker", "close", "close_raw", "float_share"]) \
        .to_pandas()
    pnl["date"] = pd.to_datetime(pnl["date"])
    pnl = pnl.sort_values(["date", "ticker"])
    pnl["float_mv"] = pnl.close_raw * pnl.float_share  # 万元
    ud = pnl.date.values
    pos = np.searchsorted(ud, me_dates.values, side="right") - 1
    exec_map = dict(zip(me_dates, ud[pos]))
    pnl_me = pnl[pnl.date.isin(set(exec_map.values()))]

    # 每月末成分快照 → 行业流通市值 + 成分列表
    ind_mv, ind_members = {}, {}
    for d in me_dates:
        if d < pd.Timestamp("2016-03-01"):
            continue
        snap = pnl_me[pnl_me.date == exec_map[d]]
        m = mem[(mem.in_dt <= d) & (mem.out_dt > d)]
        sub = snap.merge(m, left_on="ticker", right_on="ts_code")
        ind_mv[d] = sub.groupby("l2_name")["float_mv"].sum().reindex(universe)
        ind_members[d] = sub

    print("计算 ROE 改善代理（按披露日 point-in-time）…", flush=True)
    fi = pd.read_csv(os.path.join(DATA_DIR, "fina_indicator_tushare_full.csv"),
                     usecols=["ts_code", "ann_date", "end_date", "roe"])
    fi["ann_date"] = pd.to_datetime(fi.ann_date.astype(str), errors="coerce")
    fi["end_date"] = pd.to_datetime(fi.end_date.astype(str), errors="coerce")
    fi = fi.dropna(subset=["ann_date", "end_date"]).sort_values(["ts_code", "end_date"])
    # 每份报告携带上年同期 ROE（4 个季度前）
    fi["roe_prev_y"] = fi.groupby("ts_code")["roe"].shift(4)
    fi["roe_yoy_chg"] = (fi.roe - fi.roe_prev_y) / fi.roe_prev_y.abs()
    roe_fac = pd.Series(np.nan, index=me_dates)
    for d in me_dates:
        if d < pd.Timestamp("2016-03-01"):
            continue
        vis = fi[fi.ann_date <= d]
        vis = vis[vis.ann_date == vis.groupby("ts_code")["ann_date"].transform("max")]
        sub = vis.merge(mem[(mem.in_dt <= d) & (mem.out_dt > d)], left_on="ts_code", right_on="ts_code")
        ind_members[d] = ind_members[d].merge(
            sub[["ts_code", "roe_yoy_chg"]], left_on="ticker", right_on="ts_code", how="left")
    roe_ind = pd.DataFrame({d: ind_members[d].groupby("l2_name")["roe_yoy_chg"].median()
                            for d in ind_members}).reindex(universe).T
    # 代理因子：(本月 ROE 同比改善中位数 − 上月) / |上月|；披露淡季无新财报时沿用最新财报的同比改善
    f_roe = roe_ind.copy()
    f_roe_mom = (roe_ind - roe_ind.shift(1)) / roe_ind.shift(1).abs()

    print("聚合北向与主动资金流…", flush=True)
    mf = pd.read_csv(os.path.join(DATA_DIR, "alt_moneyflow_tushare.csv"),
                     usecols=["ts_code", "trade_date", "buy_lg_amount", "sell_lg_amount",
                              "buy_elg_amount", "sell_elg_amount"])
    mf["net_big"] = mf.buy_lg_amount + mf.buy_elg_amount - mf.sell_lg_amount - mf.sell_elg_amount
    mf["dt"] = pd.to_datetime(mf.trade_date.astype(str))
    mf["ym"] = mf.dt.dt.to_period("M")
    mf_m = mf.groupby(["ym", "ts_code"])["net_big"].sum().reset_index()
    mf_map = {(r.ym, r.ts_code): r.net_big for r in mf_m.itertuples()}

    hk = pd.read_csv(os.path.join(DATA_DIR, "alt_hk_hold_tushare.csv"),
                     usecols=["ts_code", "trade_date", "vol"])
    hk["dt"] = pd.to_datetime(pd.to_numeric(hk.trade_date, errors="coerce").astype("Int64").astype(str), format="%Y%m%d", errors="coerce")
    hk = hk.dropna(subset=["dt"])
    hk["ym"] = hk.dt.dt.to_period("M")
    hk_m = hk.groupby(["ym", "ts_code"])["vol"].last().reset_index()
    hk_map = {(r.ym, r.ts_code): r.vol for r in hk_m.itertuples()}

    f_flow = pd.DataFrame(np.nan, index=me_dates, columns=universe)
    for d in me_dates:
        if d < pd.Timestamp("2016-03-01"):
            continue
        ym = d.to_period("M")
        ym_prev = (d - pd.offsets.MonthEnd(1)).to_period("M")
        sub = ind_members[d]
        net_big = sub.ticker.map(lambda c: mf_map.get((ym, c), np.nan))
        main_ratio = net_big.groupby(sub.l2_name).sum() / ind_mv[d]
        north_ratio = pd.Series(0.0, index=universe)
        if ym >= pd.Period("2016-07"):
            d_hk = sub.ticker.map(lambda c: hk_map.get((ym, c), 0) - hk_map.get((ym_prev, c), 0))
            north_val = (d_hk * sub.close_raw / 1e4).groupby(sub.l2_name).sum()
            north_ratio = (north_val / ind_mv[d]).reindex(universe)
        s1 = main_ratio.rank(ascending=False)
        s2 = north_ratio.rank(ascending=False) if ym >= pd.Period("2016-07") else 0.0
        f_flow.loc[d] = (s1 + s2).reindex(universe).values

    print("开始回测…", flush=True)
    rows_px, rows_full = [], []
    for i in range(len(me_dates) - 1):
        d0, d1 = me_dates[i], me_dates[i + 1]
        if d0 < pd.Timestamp("2016-03-31") or d0 > pd.Timestamp("2026-10-31"):
            continue
        long_ok = f_long.loc[d0].dropna().nsmallest(40).index
        short_ok = f_short.loc[d0].dropna().nlargest(35).index
        roe_ok = f_roe_mom.loc[d0].dropna().nlargest(40).index
        if len(roe_ok) < 40:
            roe_ok = f_roe.loc[d0].dropna().nlargest(40).index
        flow_ok = f_flow.loc[d0].dropna().nsmallest(35).index
        picks_px = [c for c in universe if c in long_ok and c in short_ok]
        picks_full = [c for c in picks_px if c in roe_ok and c in flow_ok]
        bench = (ic.loc[d1, universe] / ic.loc[d0, universe] - 1).mean()
        if not picks_px:
            picks_px = universe
        if picks_full and len(roe_ok) >= 40:
            rows_full.append(dict(d0=d0, d1=d1, r=(ic.loc[d1, picks_full] / ic.loc[d0, picks_full] - 1).mean(),
                                  bench=bench, n_picks=len(picks_full), picks=picks_full))
        rows_px.append(dict(d0=d0, d1=d1, r=(ic.loc[d1, picks_px] / ic.loc[d0, picks_px] - 1).mean(),
                            bench=bench, n_picks=len(picks_px), picks=picks_px))
    bt = pd.DataFrame(rows_px)
    bt_full = pd.DataFrame(rows_full)

    def summarize(df):
        if df.empty:
            return None
        r = df.r.values
        b = df.bench.values
        nav, bnav = (1 + pd.Series(r)).cumprod(), (1 + pd.Series(b)).cumprod()
        yrs = len(df) / 12.0
        cagr = nav.iloc[-1] ** (1 / yrs) - 1
        bcagr = bnav.iloc[-1] ** (1 / yrs) - 1
        ex = r - b
        vol = pd.Series(ex).std() * np.sqrt(12)
        ir = (cagr - bcagr) / vol if vol > 0 else np.nan
        mdd = (nav / nav.cummax() - 1).min()
        return dict(months=len(df), cagr=round(cagr * 100, 2), bench_cagr=round(bcagr * 100, 2),
                    ex_cagr=round((cagr - bcagr) * 100, 2), ex_vol=round(vol * 100, 2),
                    ir=round(ir, 2), mdd=round(mdd * 100, 2),
                    win=round((pd.Series(ex) > 0).mean() * 100, 1))

    print("\n== A. 纯价格版：长期底部 + 短期动量（对照研报表 2：年化超额约 6.6%–8.3%）==")
    for label, sub in [("研报窗口 2016-04~2022-01", bt[(bt.d0 >= "2016-04-01") & (bt.d1 <= "2022-01-31")]),
                       ("发布后样本外 2022-02~2026-11", bt[bt.d0 >= "2022-01-31"]),
                       ("全样本 2016-04~2026-11", bt[bt.d0 >= "2016-04-01"])]:
        print("  %-28s %s" % (label, summarize(sub)))
    print("  月均持仓数 %.1f（中位 %.0f）" % (bt.n_picks.mean(), bt.n_picks.median()))
    print("\n== B. 四因子版：底部+动量+ROE改善代理+资金流（2019-04 起财务数据齐备）==")
    for label, sub in [("2019-04~2022-01", bt_full[bt_full.d1 <= "2022-01-31"]),
                       ("发布后样本外 2022-02~2026-11", bt_full[bt_full.d0 >= "2022-01-31"]),
                       ("全样本 2019-04~2026-11", bt_full)]:
        print("  %-28s %s" % (label, summarize(sub)))
    print("  月均持仓数 %.1f（中位 %.0f）" % (bt_full.n_picks.mean(), bt_full.n_picks.median()))
    bt["year"] = bt.d1.dt.year
    yr = bt.groupby("year").apply(lambda g: pd.Series({
        "策略%": ((1 + g.r).prod() - 1) * 100, "基准%": ((1 + g.bench).prod() - 1) * 100,
        "超额%": (((1 + g.r).prod() - 1) - ((1 + g.bench).prod() - 1)) * 100})).round(1)
    print("\n分年度收益:\n" + yr.to_string())
    last = bt.iloc[-1]
    print("\n最近一期（%s 调仓，持有至 %s）推荐 %d 个行业：%s"
          % (last.d0.date(), last.d1.date(), len(last.picks), "、".join(last.picks)))


if __name__ == "__main__":
    main()
