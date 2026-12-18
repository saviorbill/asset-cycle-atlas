# -*- coding: utf-8 -*-
"""细分行业/主题 ETF 池回测：进攻动量 + 每周评估/非固定换仓"""
import os
import sys
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import ETF_DAILY_CSV, ETF_BASIC_CSV, INDEX_CSV  # noqa: E402

COST = 0.0005

# 细分赛道关键词（顺序即优先级，命中即归入该赛道，避免半导体/芯片/证券等多只ETF重复占位）
SECTOR_GROUPS = [
    ("半导体设备", "半导体材料设备|半导体设备|半导体产业|半导体ETF"),
    ("芯片", "芯片"),
    ("通信光模块", "通信设备|5G通信|通信ETF"),
    ("人工智能", "人工智能|AIETF"),
    ("云计算软件", "云计算|软件"),
    ("计算机", "计算机"),
    ("消费电子", "消费电子"),
    ("机器人", "机器人"),
    ("创新药", "创新药"),
    ("医疗", "医疗ETF|医疗器械"),
    ("生物医药", "医药卫生|医药ETF|生物医药|疫苗"),
    ("白酒", "酒ETF"),
    ("食品饮料", "食品饮料|细分食品"),
    ("主要消费", "主要消费"),
    ("旅游", "旅游"),
    ("游戏", "游戏"),
    ("传媒影视", "传媒|影视"),
    ("家电", "家电"),
    ("新能源车", "新能源汽车|智能电动车"),
    ("电池", "电池"),
    ("光伏", "光伏"),
    ("新能源", "新能源ETF"),
    ("电力绿电", "电力|绿色电力"),
    ("煤炭", "煤炭"),
    ("钢铁", "钢铁"),
    ("稀土", "稀土"),
    ("有色金属", "有色金属|工业有色|有色ETF"),
    ("油气石化", "油气|石化|石油"),
    ("化工", "化工"),
    ("建材", "建筑材料|建材"),
    ("基建", "基建"),
    ("房地产", "房地产|地产ETF"),
    ("银行", "银行ETF"),
    ("证券", "证券公司|证券ETF|券商ETF"),
    ("非银保险", "非银|保险"),
    ("军工国防", "军工|国防|航天航空"),
    ("农业养殖", "农业|畜牧|养殖"),
    ("机械工程", "工程机械|机械设备|细分机械"),
    ("物流航运", "物流|航运"),
]


def load_pool(min_amt=0.5):
    eb = pd.read_csv(ETF_BASIC_CSV)
    code2grp = {}
    for _, r in eb.iterrows():
        nm = str(r["name"])
        if "ETF" not in nm or "联接" in nm or r["fund_type"] != "股票型":
            continue
        if any(x in nm for x in ["港股", "香港", "中韩", "QDII", "恒生", "H股", "中概", "纳斯达克", "标普", "日经", "债", "黄金", "白银", "原油", "期货", "REIT"]):
            continue
        for grp, pat in SECTOR_GROUPS:
            if pd.Series([nm]).str.contains(pat, regex=True).iloc[0]:
                code2grp[r["ts_code"]] = grp
                break
    ed = pd.read_csv(ETF_DAILY_CSV, usecols=["ts_code", "trade_date", "close", "pre_close", "amount"])
    ed = ed[ed["ts_code"].isin(code2grp)].copy()
    ed["date"] = pd.to_datetime(ed["trade_date"].astype(str))
    ed = ed.sort_values(["ts_code", "date"])
    ed["grp"] = ed["ts_code"].map(code2grp)
    ed["bar_n"] = ed.groupby("ts_code").cumcount()
    ed["amt20"] = ed.groupby("ts_code")["amount"].transform(lambda s: s.rolling(20, min_periods=15).median() / 100000.0)
    ed["ret"] = ed["close"] / ed["pre_close"] - 1
    # 每个周五：各赛道选「上市≥120日 且 20日日均额≥min_amt」中成交额最大的 ETF
    ed = ed[(ed["bar_n"] >= 120) & (ed["amt20"] >= min_amt)]
    print("细分赛道数: %d，覆盖ETF数: %d" % (len(SECTOR_GROUPS), ed["ts_code"].nunique()))
    return ed


def run():
    ed = load_pool(0.5)
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")["沪深300"].dropna()
    px = px[px > 0]
    b_ret = px.pct_change(fill_method=None).fillna(0)
    b_nav = (1 + b_ret).cumprod()

    # 日度宽表（按赛道聚合：若同一赛道当日有数据则取当日代表性ETF）
    ret_g = ed.pivot_table(index="date", columns="grp", values="ret")
    # 代表性ETF映射（按周五选当日amt20最大者）
    rep = {}
    for d, g in ed.groupby("date"):
        rep[d] = g.sort_values("amt20", ascending=False).drop_duplicates("grp").set_index("grp")["ts_code"].to_dict()
    rep_s = pd.Series(rep)
    rep_f = rep_s.reindex(ret_g.index, method="ffill")

    cal = ret_g.index
    nav_g = (1 + ret_g.fillna(0)).cumprod()
    rel = nav_g.div(b_nav.reindex(cal).ffill(), axis=0)
    sig = (0.8 * (rel / rel.shift(120) - 1).rank(axis=1, pct=True)
           + 0.2 * (rel / rel.shift(20) - 1).rank(axis=1, pct=True)) * 100
    rs20 = rel / rel.shift(20) - 1
    rel_ma50 = rel.rolling(50).mean()

    start = pd.Timestamp("2022-01-07")
    sub_cal = cal[cal >= start]
    fri = [d for d in pd.Series(sub_cal, index=sub_cal).resample("W-FRI").last().dropna()]
    fri_set = set(fri)
    print("回测区间: %s ~ %s (%d 周)，期末赛道数: %d" % (sub_cal[0].date(), sub_cal[-1].date(), len(fri), sig.iloc[-1].notna().sum()))

    rules = [
        ("细分ETF·固定周频", "fixed", 1),
        ("细分ETF·固定双周", "fixed", 2),
        ("细分ETF·每周评估 Top3缓冲", "topk", 3),
        ("细分ETF·每周评估 Top5缓冲", "topk", 5),
        ("细分ETF·每周评估 挑战者领先8分", "margin", 8),
        ("细分ETF·每周评估 四维投票≥2项", "vote", 2),
        ("细分ETF·每周评估 四维投票≥3项", "vote", 3),
    ]
    for label, mode, param in rules:
        cur = None; prev_sc = None; r_list = []; nsw = 0
        for dt in sub_cal:
            r_p = float(ret_g.loc[dt, cur]) if (cur and pd.notna(ret_g.loc[dt, cur])) else 0.0
            if dt in fri_set:
                s = sig.loc[dt].dropna()
                best = s.idxmax(); best_sc = s[best]
                do_sw = False
                if cur is None:
                    do_sw = True
                elif mode == "fixed":
                    if fri.index(dt) % param == 0 and best != cur: do_sw = True
                else:
                    cur_sc = s.get(cur, 0.0)
                    cur_rk = int((s > cur_sc).sum() + 1)
                    if mode == "topk" and cur_rk > param and best != cur: do_sw = True
                    elif mode == "margin" and best != cur and best_sc - cur_sc >= param: do_sw = True
                    elif mode == "vote":
                        nv = int(cur_rk > 3) + int(prev_sc is not None and cur_sc - prev_sc < -12) + int(rs20.loc[dt, cur] < 0) + int(rel.loc[dt, cur] < rel_ma50.loc[dt, cur])
                        if best != cur and nv >= param: do_sw = True
                if do_sw:
                    if cur is not None: nsw += 1
                    cur = best; r_p -= COST * 2
                if cur: prev_sc = s.get(cur, np.nan)
            r_list.append(r_p)
        r_s = pd.Series(r_list, index=sub_cal)
        ns = (1 + r_s).cumprod()
        yrs = (sub_cal[-1] - sub_cal[0]).days / 365.25
        cagr = (ns.iloc[-1] ** (1 / yrs) - 1) * 100
        mdd = (ns / ns.cummax() - 1).min() * 100
        sh = r_s.mean() / r_s.std() * np.sqrt(252)
        oos = r_s.loc["2024-01-01":]
        oc = ((1 + oos).prod() ** (365.25 / (oos.index[-1] - oos.index[0]).days) - 1) * 100
        print("%-34s | 年化 %+6.2f%% 回撤 %6.2f%% 夏普 %.2f 卡玛 %.2f | 24后 %+6.2f%% | 年换仓 %4.1f次" % (
            label, cagr, mdd, sh, cagr / abs(mdd), oc, nsw / yrs))

    # 打印固定双周最近持仓
    sig_last = sig.iloc[-1].dropna().sort_values(ascending=False).head(8)
    print("\n最新(%s) 细分赛道 Top8:" % cal[-1].date())
    for g, v in sig_last.items():
        code = rep_f.iloc[-1][g]
        print("  %-8s %s  得分 %5.1f ｜ 120日超额 %+6.1f%% ｜ 20日超额 %+6.1f%%" % (
            g, code, v, (rel[g]/rel[g].shift(120)-1).iloc[-1]*100, rs20[g].iloc[-1]*100))


if __name__ == "__main__":
    run()
