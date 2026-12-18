# -*- coding: utf-8 -*-
"""全周期两层板块轮动实验（2017–2026）：
第一层：20 大主题（市值加权）进攻得分第 1 名定主线；
第二层：主线内部选细分板块；细分 ETF 上市满120日且20日日均额≥0.5亿前用市值加权细分行业指数，之后用真实 ETF 收益。
"""
import os
import sys
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import CACHE_DIR, INDEX_CSV, PANEL_PARQUET, STOCK_BASIC_CSV, ETF_DAILY_CSV, ETF_BASIC_CSV  # noqa: E402
from theme_map import THEME_MAP  # noqa: E402
from experiment_etf_pool import SECTOR_GROUPS  # noqa: E402

COST = 0.0005
SUB_CACHE = os.path.join(CACHE_DIR, "sub_industry_mv_daily.parquet")

# 细分ETF赛道 -> 未上市时使用的同花顺细分行业（市值加权）
GROUP_TO_IND = {
    "半导体设备": ["半导体"], "芯片": ["半导体"], "消费电子": ["元器件", "IT设备"],
    "通信光模块": ["通信设备"], "人工智能": ["互联网", "软件服务"], "云计算软件": ["软件服务", "互联网"],
    "计算机": ["IT设备", "软件服务"],
    "机器人": ["专用机械", "电器仪表"], "机械工程": ["工程机械", "专用机械", "机械基件"],
    "创新药": ["生物制药", "化学制药"], "医疗": ["医疗保健"], "生物医药": ["化学制药", "生物制药", "中成药"],
    "白酒": ["白酒"], "食品饮料": ["食品", "乳制品", "软饮料"], "主要消费": ["百货", "超市连锁", "商品城"],
    "旅游": ["旅游景点", "旅游服务", "酒店餐饮"], "游戏": ["互联网", "影视音像"], "传媒影视": ["影视音像", "出版业", "广告包装"],
    "家电": ["家用电器"], "新能源车": ["汽车整车", "汽车配件"], "电池": ["电气设备"], "光伏": ["电气设备"],
    "新能源": ["电气设备"], "电力绿电": ["水力发电", "火力发电", "新型电力"],
    "煤炭": ["煤炭开采", "焦炭加工"], "钢铁": ["普钢", "特种钢", "钢加工"],
    "稀土": ["小金属"], "有色金属": ["铜", "铝", "铅锌", "小金属"],
    "油气石化": ["石油开采", "石油加工", "石油贸易"], "化工": ["化工原料", "化纤", "农药化肥"],
    "建材": ["水泥", "玻璃", "其他建材"], "基建": ["建筑工程", "路桥"],
    "房地产": ["全国地产", "区域地产", "园区开发"], "银行": ["银行"],
    "证券": ["证券"], "非银保险": ["保险", "多元金融"],
    "军工国防": ["航空", "船舶"], "农业养殖": ["饲料", "种植业", "渔业", "农业综合"],
    "物流航运": ["仓储物流", "水运", "港口"],
}


def build_sub_index():
    if os.path.exists(SUB_CACHE):
        return pd.read_parquet(SUB_CACHE)
    print("从全A面板构建市值加权细分行业指数（2016–2026）...")
    sb = pd.read_csv(STOCK_BASIC_CSV, usecols=["ts_code", "industry"])
    df = pq.read_table(PANEL_PARQUET, columns=["date", "ticker", "close", "total_mv"]).to_pandas()
    df["date"] = pd.to_datetime(df["date"])
    df = df.merge(sb, left_on="ticker", right_on="ts_code", how="inner").dropna(subset=["industry"])
    df = df.sort_values(["ticker", "date"])
    df["pct"] = df.groupby("ticker")["close"].pct_change()
    df["prev_mv"] = df.groupby("ticker")["total_mv"].shift(1)
    df["pct_x_mv"] = df["pct"] * df["prev_mv"]
    g = df.groupby(["date", "industry"])
    out = pd.DataFrame({"ret_mv": g["pct_x_mv"].sum() / g["prev_mv"].sum()}).reset_index()
    out.to_parquet(SUB_CACHE, index=False)
    return out


def load_hybrid():
    sub = build_sub_index()
    cal = pd.DatetimeIndex(sorted(sub["date"].unique()))
    ind_ret = sub.pivot(index="date", columns="industry", values="ret_mv").reindex(cal).fillna(0)

    th = pd.read_parquet(os.path.join(CACHE_DIR, "theme_daily.parquet"))
    th["date"] = pd.to_datetime(th["date"])
    ret_t = th.pivot(index="date", columns="theme", values="ret_mv").reindex(cal).fillna(0)

    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")["沪深300"].dropna()
    px = px[px > 0].reindex(cal).ffill()
    b_nav = (1 + px.pct_change(fill_method=None).fillna(0)).cumprod()

    # 主题相对强度
    rel_t = (1 + ret_t).cumprod().div(b_nav, axis=0)
    sig_t = (0.8 * (rel_t / rel_t.shift(120) - 1).rank(axis=1, pct=True)
             + 0.2 * (rel_t / rel_t.shift(20) - 1).rank(axis=1, pct=True)) * 100

    # 细分ETF池（按赛道分组，保留每日 amt20 与上市天数）
    eb = pd.read_csv(ETF_BASIC_CSV)
    code2grp = {}
    for _, r in eb.iterrows():
        nm = str(r["name"])
        if "ETF" not in nm or "联接" in nm or r["fund_type"] != "股票型":
            continue
        if any(x in nm for x in ["港股", "香港", "中韩", "QDII", "恒生", "H股", "中概", "纳斯达克", "标普", "日经", "债", "黄金", "白银", "原油", "期货", "REIT"]):
            continue
        for grp, pat in SECTOR_GROUPS:
            if grp in GROUP_TO_IND and pd.Series([nm]).str.contains(pat, regex=True).iloc[0]:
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
    ed["eligible"] = (ed["bar_n"] >= 120) & (ed["amt20"] >= 0.5)

    # 每个交易日、每个赛道：若有合格ETF选流动性最大者，否则用细分行业指数（市值加权）
    hyb_ret = pd.DataFrame(index=cal, columns=list(GROUP_TO_IND.keys()), dtype=float)
    src_is_etf = pd.DataFrame(False, index=cal, columns=hyb_ret.columns)
    rep_code = pd.DataFrame(index=cal, columns=hyb_ret.columns, dtype=object)

    elig = ed[ed["eligible"]]
    # 每日各赛道最佳ETF
    best_etf = elig.sort_values(["date", "amt20"], ascending=[True, False]).drop_duplicates(["date", "grp"])
    etf_lookup = {(r["date"], r["grp"]): (r["ts_code"], r["ret"]) for _, r in best_etf.iterrows()}

    # 预计算细分行业指数收益（多行业取市值加权均值近似：简单等权平均行业日收益或各自独立赛道）
    for grp, inds in GROUP_TO_IND.items():
        valid_inds = [i for i in inds if i in ind_ret.columns]
        idx_r = ind_ret[valid_inds].mean(axis=1) if valid_inds else pd.Series(0.0, index=cal)
        hyb_ret[grp] = idx_r
        for d in cal:
            key = (d, grp)
            if key in etf_lookup:
                code, r = etf_lookup[key]
                if pd.notna(r):
                    hyb_ret.loc[d, grp] = r
                    src_is_etf.loc[d, grp] = True
                    rep_code.loc[d, grp] = code

    # 用混合收益链式生成连续相对净值（避免ETF上市切换造成信号跳变）
    rel_g = (1 + hyb_ret.fillna(0)).cumprod().div(b_nav, axis=0)
    sig_g = (0.8 * (rel_g / rel_g.shift(120) - 1).rank(axis=1, pct=True)
             + 0.2 * (rel_g / rel_g.shift(20) - 1).rank(axis=1, pct=True)) * 100
    return cal, ret_t, hyb_ret, sig_t, sig_g, src_is_etf, rep_code, b_nav


def run():
    cal, ret_t, hyb_ret, sig_t, sig_g, src_is_etf, rep_code, b_nav = load_hybrid()
    sub_cal = cal[cal >= "2017-01-06"]
    fri = [d for d in pd.Series(sub_cal, index=sub_cal).resample("W-FRI").last().dropna()]
    fri_set = set(fri)

    # 对照：纯20主题 Top1 双周
    for label, use_two_stage, step in [
        ("纯20主题Top1 · 双周（原策略）", False, 2),
        ("两层模型（主题闸门+细分指数/ETF）· 周频", True, 1),
        ("两层模型（主题闸门+细分指数/ETF）· 双周", True, 2),
        ("两层模型 · 仅主题内第1细分·月度(4周)", True, 4),
    ]:
        cur = None; cur_type = None; r_list = []; nsw = 0; etf_days = 0; tot_hold = 0
        logs = []
        for dt in sub_cal:
            if cur is None:
                r_p = 0.0
            elif cur_type == "theme":
                r_p = float(ret_t.loc[dt, cur])
            else:
                r_p = float(hyb_ret.loc[dt, cur])
                tot_hold += 1
                if src_is_etf.loc[dt, cur]: etf_days += 1
            if dt in fri_set and fri.index(dt) % step == 0:
                mt = sig_t.loc[dt].dropna().idxmax()
                if not use_two_stage:
                    new_c, new_t = mt, "theme"
                else:
                    cand = [g for g, il in GROUP_TO_IND.items() if any(ind_to_theme(i) == mt for i in il)]
                    s = sig_g.loc[dt, cand].dropna()
                    new_c, new_t = (s.idxmax(), "group") if len(s) else (mt, "theme")
                if new_c != cur or new_t != cur_type:
                    if cur is not None: nsw += 1
                    r_p -= COST * 2
                    cur, cur_type = new_c, new_t
                    logs.append((str(dt.date()), mt, cur, "ETF" if (cur_type=="group" and src_is_etf.loc[dt, cur]) else "指数"))
            r_list.append(r_p)
        r_s = pd.Series(r_list, index=sub_cal)
        ns = (1 + r_s).cumprod()
        yrs = (sub_cal[-1] - sub_cal[0]).days / 365.25
        cagr = (ns.iloc[-1] ** (1 / yrs) - 1) * 100
        mdd = (ns / ns.cummax() - 1).min() * 100
        sh = r_s.mean() / r_s.std() * np.sqrt(252)
        print("\n%s | 年化 %+6.2f%% 回撤 %6.2f%% 夏普 %.2f 卡玛 %.2f | 年换仓 %.1f次 | ETF收益占比 %s" % (
            label, cagr, mdd, sh, cagr / abs(mdd), nsw / yrs,
            ("%.0f%%" % (etf_days / tot_hold * 100)) if tot_hold else "0%"))
        if use_two_stage and step == 2:
            for y in range(2017, 2027):
                sy = r_s[r_s.index.year == y]
                if len(sy): print("   %d: %+6.2f%%" % (y, ((1 + sy).prod() - 1) * 100))
            print("   最近5次调仓:", logs[-5:])


def ind_to_theme(ind):
    for t, il in THEME_MAP.items():
        if ind in il:
            return t
    return None


if __name__ == "__main__":
    run()
