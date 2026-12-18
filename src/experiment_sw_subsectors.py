# -*- coding: utf-8 -*-
"""基于申万 2021 L2/L3 行业构建 20 大主题内完全互斥的细分赛道，并回测两层轮动策略。"""
import os
import sys
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR, CACHE_DIR, INDEX_CSV, PANEL_PARQUET, ETF_DAILY_CSV, ETF_BASIC_CSV  # noqa: E402
import build_sector_strat as B  # noqa: E402

SW_CACHE = os.path.join(CACHE_DIR, "sw_subsector_mv_daily.parquet")

# 20 大主题 → 互斥细分赛道（每个细分由申万一级/二级/三级行业唯一确定，同主题内不重叠）
# 规则: (l1集合, l2集合, l3集合)，三者取并集
SW_SUB_SECTORS = {
    "半导体电子": [
        ("半导体设备材料", [], [], ["半导体设备", "半导体材料"], "159516.SZ"),
        ("芯片设计制造", [], [], ["数字芯片设计", "模拟芯片设计", "集成电路制造", "集成电路封测", "分立器件"], "159995.SZ"),
        ("消费电子与元件", [], ["消费电子", "元件", "光学光电子"], ["电子化学品Ⅲ", "其他电子Ⅲ"], "159732.SZ"),
    ],
    "计算机软件": [
        ("通信与光模块", [], ["通信设备"], [], "515880.SH"),
        ("软件与人工智能", [], ["软件开发", "IT服务Ⅱ"], [], "159852.SZ"),
        ("计算机设备", [], ["计算机设备"], [], "512720.SH"),
    ],
    "医药生物": [
        ("创新药", [], ["化学制药", "生物制品"], [], "159992.SZ"),
        ("医疗器械与服务", [], ["医疗器械", "医疗服务"], [], "512170.SH"),
        ("中药与医药商业", [], ["中药Ⅱ", "医药商业"], [], "560080.SH"),
    ],
    "食品饮料": [
        ("白酒与酒类", [], ["白酒Ⅱ", "非白酒"], [], "512690.SH"),
        ("大众食品", [], ["饮料乳品", "调味发酵品Ⅱ", "食品加工", "休闲食品"], [], "159151.SZ"),
    ],
    "家用电器": [
        ("家电", ["家用电器"], [], [], "159996.SZ"),
    ],
    "新能源设备": [
        ("光伏", [], ["光伏设备"], [], "515790.SH"),
        ("电池", [], ["电池"], [], "159755.SZ"),
        ("电网与风电设备", [], ["电网设备", "风电设备", "其他电源设备Ⅱ", "电机Ⅱ"], [], "159326.SZ"),
    ],
    "汽车": [
        ("汽车整车", [], ["乘用车", "商用车"], [], "516110.SH"),
        ("汽车零部件与服务", [], ["汽车零部件", "汽车服务", "摩托车及其他"], [], "159565.SZ"),
    ],
    "银行": [
        ("银行", ["银行"], [], [], "512800.SH"),
    ],
    "非银金融": [
        ("证券", [], ["证券Ⅱ"], [], "512880.SH"),
        ("保险与多元金融", [], ["保险Ⅱ", "多元金融"], [], "512070.SH"),
    ],
    "房地产": [
        ("房地产", ["房地产"], [], [], "512200.SH"),
    ],
    "建筑建材": [
        ("建材", ["建筑材料"], [], [], "159745.SZ"),
        ("基建", ["建筑装饰"], [], [], "516950.SH"),
    ],
    "有色金属": [
        ("工业金属与新材料", [], ["工业金属", "金属新材料"], [], "512400.SH"),
        ("贵金属", [], ["贵金属"], [], "517520.SH"),
        ("能源金属与稀土", [], ["能源金属", "小金属"], [], "516150.SH"),
    ],
    "煤炭": [
        ("煤炭", ["煤炭"], [], [], "515220.SH"),
    ],
    "钢铁": [
        ("钢铁", ["钢铁"], [], [], "515210.SH"),
    ],
    "石油石化": [
        ("油气开采与油服", [], ["油气开采Ⅱ", "油服工程"], [], "561360.SH"),
        ("炼化与贸易", [], ["炼化及贸易"], [], "516570.SH"),
    ],
    "基础化工": [
        ("基础化工", ["基础化工"], [], [], "159870.SZ"),
    ],
    "机械装备": [
        ("机器人与自动化", [], ["自动化设备"], [], "562500.SH"),
        ("工程机械", [], ["工程机械"], [], "560280.SH"),
        ("通用与专用设备", [], ["通用设备", "专用设备", "轨交设备Ⅱ"], [], "159886.SZ"),
    ],
    "公用环保": [
        ("电力与绿电", [], ["电力"], [], "159611.SZ"),
        ("环保与燃气", [], ["环境治理", "环保设备Ⅱ", "燃气Ⅱ"], [], "512580.SH"),
        ("航运港口与物流", [], ["航运港口", "物流"], [], "516910.SH"),
        ("铁路公路与航空机场", [], ["铁路公路", "航空机场"], [], None),
    ],
    "消费传媒": [
        ("游戏", [], ["游戏Ⅱ"], [], "159869.SZ"),
        ("影视出版传媒", [], ["影视院线", "出版", "广告营销", "数字媒体", "电视广播Ⅱ"], [], "512980.SH"),
        ("旅游与零售", ["商贸零售", "社会服务"], [], [], "159766.SZ"),
        ("纺服与轻工", ["纺织服饰", "轻工制造"], [], [], None),
    ],
    "军工农业其他": [
        ("国防军工", ["国防军工"], [], [], "512660.SH"),
        ("农业养殖", ["农林牧渔"], [], [], "159865.SZ"),
        ("综合与美容护理", ["综合", "美容护理"], [], [], None),
    ],
}


def build_sw_index():
    if os.path.exists(SW_CACHE):
        return pd.read_parquet(SW_CACHE)
    print("基于申万 2021 L2/L3 构建互斥细分赛道指数（2016–2026）...")
    im = pd.read_parquet(os.path.join(DATA_DIR, "ml_data/index_member/index_member_all.parquet"))
    im = im[im["is_new"] == "Y"][["ts_code", "l1_name", "l2_name", "l3_name"]]
    code2sub = {}
    for theme, subs in SW_SUB_SECTORS.items():
        for sub_name, l1s, l2s, l3s, _ in subs:
            for _, r in im.iterrows():
                if r["l1_name"] in l1s or r["l2_name"] in l2s or r["l3_name"] in l3s:
                    code2sub[r["ts_code"]] = (theme, sub_name)
    df = pq.read_table(PANEL_PARQUET, columns=["date", "ticker", "close", "total_mv"]).to_pandas()
    df["date"] = pd.to_datetime(df["date"])
    df = df[df["ticker"].isin(code2sub)].sort_values(["ticker", "date"])
    df["pct"] = df.groupby("ticker")["close"].pct_change(fill_method=None)
    df["prev_mv"] = df.groupby("ticker")["total_mv"].shift(1)
    df["pct_x_mv"] = df["pct"] * df["prev_mv"]
    df["theme"] = df["ticker"].map(lambda t: code2sub[t][0])
    df["sub"] = df["ticker"].map(lambda t: code2sub[t][1])
    g = df.groupby(["date", "theme", "sub"])
    out = pd.DataFrame({"ret_mv": g["pct_x_mv"].sum() / g["prev_mv"].sum()}).reset_index()
    out.to_parquet(SW_CACHE, index=False)
    return out


def run():
    sw = build_sw_index()
    cal = pd.DatetimeIndex(sorted(sw["date"].unique()))
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")["沪深300"].dropna()
    px = px[px > 0].reindex(cal).ffill()
    b_nav = (1 + px.pct_change(fill_method=None).fillna(0)).cumprod()

    # 主题收益：由下属互斥细分按前一日市值加权汇总（直接读 theme_daily 保持一致）
    th = pd.read_parquet(os.path.join(CACHE_DIR, "theme_daily.parquet"))
    th["date"] = pd.to_datetime(th["date"])
    ret_t = th.pivot(index="date", columns="theme", values="ret_mv").reindex(cal).fillna(0)
    rel_t = (1 + ret_t).cumprod().div(b_nav, axis=0)
    sig_t = (0.8 * (rel_t / rel_t.shift(120) - 1).rank(axis=1, pct=True)
             + 0.2 * (rel_t / rel_t.shift(20) - 1).rank(axis=1, pct=True)) * 100

    # 细分日收益：ETF 上市满120日且20日日均额≥0.5亿前用申万细分指数，之后用真实 ETF
    eb = pd.read_csv(ETF_BASIC_CSV)
    etf_codes = sorted({c for subs in SW_SUB_SECTORS.values() for *_, c in subs if c})
    ed = pd.read_csv(ETF_DAILY_CSV, usecols=["ts_code", "trade_date", "close", "pre_close", "amount"])
    ed = ed[ed["ts_code"].isin(etf_codes)].copy()
    ed["date"] = pd.to_datetime(ed["trade_date"].astype(str))
    ed = ed.sort_values(["ts_code", "date"])
    ed["bar_n"] = ed.groupby("ts_code").cumcount()
    ed["amt20"] = ed.groupby("ts_code")["amount"].transform(lambda s: s.rolling(20, min_periods=15).median() / 100000.0)
    ed["ret"] = ed["close"] / ed["pre_close"] - 1
    elig = ed[(ed["bar_n"] >= 120) & (ed["amt20"] >= 0.5)]
    # 若同一赛道对应多只ETF（此处一一对应），直接透视
    etf_r = elig.pivot(index="date", columns="ts_code", values="ret").reindex(cal)

    sub_names = [s for subs in SW_SUB_SECTORS.values() for s, *_ in subs]
    idx_r = sw.pivot(index="date", columns="sub", values="ret_mv").reindex(cal)[sub_names].fillna(0)
    hyb_ret = pd.DataFrame(index=cal, columns=sub_names, dtype=float)
    is_etf = pd.DataFrame(False, index=cal, columns=sub_names)
    code_of = {s: c for subs in SW_SUB_SECTORS.values() for s, *_, c in subs}
    for s in sub_names:
        c = code_of[s]
        if c and c in etf_r.columns:
            hyb_ret[s] = etf_r[c].fillna(idx_r[s])
            is_etf[s] = etf_r[c].notna()
        else:
            hyb_ret[s] = idx_r[s]
    rel_g = (1 + hyb_ret).cumprod().div(b_nav, axis=0)
    sig_g = (0.8 * (rel_g / rel_g.shift(120) - 1).rank(axis=1, pct=True)
             + 0.2 * (rel_g / rel_g.shift(20) - 1).rank(axis=1, pct=True)) * 100

    sub_cal = cal[cal >= "2017-01-06"]
    fri = [d for d in pd.Series(sub_cal, index=sub_cal).resample("W-FRI").last().dropna()]
    fri_set = set(fri)
    for label, mode in [("申万互斥细分 · 周频 Top2(60/40)", "top2"), ("申万互斥细分 · 周频 Top1(100%)", "top1")]:
        w_cur = {}; rl=[]; turn_sum=0.0
        for dt in sub_cal:
            rp = sum(wt * float(hyb_ret.loc[dt, g]) for g, wt in w_cur.items()) if w_cur else 0.0
            if dt in fri_set:
                mt = sig_t.loc[dt].dropna().idxmax()
                cand = [s for s, *_ in SW_SUB_SECTORS[mt]]
                s = sig_g.loc[dt, cand].dropna().nlargest(2)
                wts = [1.0] if mode == "top1" else [0.6, 0.4]
                w_new = {g: float(wt) for g, wt in zip(s.index, wts)}
                turn = sum(abs(w_new.get(g,0)-w_cur.get(g,0)) for g in set(w_new)|set(w_cur))/2
                if turn > 0.005: rp -= turn * B.COST * 2; turn_sum += turn
                w_cur = w_new
            rl.append(rp)
        rs = pd.Series(rl, index=sub_cal); ns=(1+rs).cumprod(); yrs=(sub_cal[-1]-sub_cal[0]).days/365.25
        cagr=(ns.iloc[-1]**(1/yrs)-1)*100; mdd=(ns/ns.cummax()-1).min()*100; sh=rs.mean()/rs.std()*np.sqrt(252)
        pre = rs.loc[:'2021-12-31']; post = rs.loc['2022-01-01':]
        pc = ((1+pre).prod()**(365.25/(pre.index[-1]-pre.index[0]).days)-1)*100
        oc = ((1+post).prod()**(365.25/(post.index[-1]-post.index[0]).days)-1)*100
        om = ((1+post).cumprod()/(1+post).cumprod().cummax()-1).min()*100
        print("%-36s | 年化 %+6.2f%% 回撤 %6.2f%% 夏普 %.2f 卡玛 %.2f | 17-21 %+.2f%% | 22后 %+.2f%% / %.2f%% | 换手 %.1f倍" % (
            label, cagr, mdd, sh, cagr/abs(mdd), pc, oc, om, turn_sum/yrs))

    # 最新一期申万细分排名
    last = sub_cal[-1]
    mt = sig_t.loc[last].idxmax()
    print("\n最新主线:", mt)
    for s, *_, c in SW_SUB_SECTORS[mt]:
        print("  %-14s 得分 %5.1f ｜ 120日超额 %+6.1f%% ｜ 20日超额 %+6.1f%% ｜ ETF %s (%s)" % (
            s, sig_g.loc[last, s], (rel_g[s]/rel_g[s].shift(120)-1).loc[last]*100,
            (rel_g[s]/rel_g[s].shift(20)-1).loc[last]*100, c, "ETF" if is_etf.loc[last, s] else "指数"))


if __name__ == "__main__":
    run()
