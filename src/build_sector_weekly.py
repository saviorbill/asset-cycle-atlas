# -*- coding: utf-8 -*-
"""A股板块配置价值评估（本周变动总览 · 板块子页）→ web/sector_weekly.js

数据源（全部本地/公开接口，缺密钥或断网时回退本地缓存）：
  1. 板块行情：应用数据/cache/theme_daily.parquet（20 主题，市值加权）
                应用数据/cache/industry_daily.parquet（110 同花顺行业，等权）
  2. 资金流：  alt_moneyflow_tushare.csv 个股大单+超大单净流入，按行业/主题聚合（亿元）
  3. 龙虎榜：  alt_top_list_tushare.csv（Tushare top_list 增量补齐）
  4. 催化：    alt_limit_cpt.csv（涨停概念）+ alt_dc_hot.csv（东财人气榜）+ policy_events.csv

五维评分（0–100，越高越优；拥挤度单独展示并扣分）：
  RS   相对强度 25%：20 日与 60 日相对沪深300 超额收益的横截面分位
  CAP  资金趋势 25%：20 日主力净流入/成交额 横截面分位 + 近 4 周净流入周数微调
  VAL  估值位置 15%：板块 PE 中位数在自身近 5 年（1250 日）中的分位（越低越高分）
  CAT  事件催化 15%：20 日龙虎榜净买入强度分位 + 涨停概念命中 + 政策关键词命中
  POS  拥挤安全 20%：100 − 成交占比在自身近 3 年（750 日）中的分位
"""
import json
import math
import os
import sys
import time

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import (  # noqa: E402
    INDEX_CSV, CACHE_DIR, STOCK_BASIC_CSV, MONEYFLOW_CSV, TOP_LIST_CSV,
    LIMIT_CPT_CSV, DC_HOT_CSV, EVENTS_CSV, PANEL_PARQUET,
)
from theme_map import industry_to_theme, THEME_MAP  # noqa: E402
from fetch_index_val import _env  # noqa: E402

OUT_JS = os.path.join(ROOT, "web", "sector_weekly.js")
FLOW_CACHE = os.path.join(CACHE_DIR, "sector_flow_daily.parquet")

THEME_KW = {
    "半导体电子": ["半导体", "芯片", "集成电路", "存储", "光刻", "消费电子", "苹果", "华为", "元器件", "PCB", "AI眼镜", "智能音箱"],
    "计算机软件": ["人工智能", "AI", "DeepSeek", "大模型", "AIGC", "智能体", "算力", "数据", "软件", "信创", "云计算", "通信", "5G", "6G", "光模块", "CPO", "液冷", "数据中心", "互联网", "游戏", "数字货币", "区块链", "网络安全"],
    "医药生物": ["医药", "创新药", "医疗", "生物", "疫苗", "中药", "CXO", "器械", "养老", "医保"],
    "食品饮料": ["白酒", "食品", "饮料", "消费", "乳业", "啤酒", "预制菜", "调味品"],
    "家用电器": ["家电", "家用", "机器人", "智能家居"],
    "新能源设备": ["新能源", "光伏", "锂电", "电池", "储能", "风电", "充电桩", "固态电池", "钠离子", "氢能", "碳中和", "特高压", "电网", "电力设备", "新能源汽车"],
    "汽车": ["汽车", "智能驾驶", "无人驾驶", "车联网", "零部件", "特斯拉", "比亚迪", "低空"],
    "银行": ["银行", "降准", "存款利率", "净息差"],
    "非银金融": ["证券", "券商", "保险", "金融", "资本市场", "稳市", "中长期资金", "平准基金", "汇金", "回购增持", "互换便利", "融资保证金", "期货"],
    "房地产": ["房地产", "地产", "楼市", "城中村", "保障房", "化债", "物业"],
    "建筑建材": ["基建", "建筑", "建材", "水泥", "玻璃", "水利", "城市更新", "地下管网", "工程"],
    "有色金属": ["有色", "铜", "铝", "黄金", "白银", "稀土", "锂", "钴", "镍", "小金属", "金属"],
    "煤炭": ["煤炭", "焦炭", "动力煤"],
    "钢铁": ["钢铁", "特钢", "普钢"],
    "石油石化": ["石油", "石化", "原油", "油气", "天然气", "炼化"],
    "基础化工": ["化工", "化学", "农药", "化肥", "氟", "磷", "硅", "橡胶", "塑料", "染料", "化纤"],
    "机械装备": ["机械", "机器人", "人形机器人", "工业母机", "机床", "工程机械", "设备更新", "智能制造", "农机"],
    "公用环保": ["电力", "水电", "火电", "核电", "环保", "水务", "燃气", "港口", "航运", "机场", "公路", "铁路", "公用"],
    "消费传媒": ["消费", "零售", "免税", "旅游", "酒店", "餐饮", "影视", "传媒", "出版", "广告", "服装", "纺织", "家居", "首发经济", "冰雪"],
    "军工农业其他": ["军工", "国防", "航天", "航空", "船舶", "卫星", "商业航天", "大飞机", "农业", "种业", "粮食", "生猪", "养殖", "饲料", "渔业", "物流", "造纸"],
}


def _update_alt_data(latest_ymd):
    """用 Tushare SDK 增量补齐龙虎榜、涨停概念、东财人气榜；失败保留本地文件。"""
    status = {}
    tok = _env("TUSHARE_TOKEN")
    url = _env("TUSHARE_API_URL")
    if not tok:
        return status
    try:
        import tushare as ts
        pro = ts.pro_api(tok)
        if url:
            pro._DataApi__http_url = url
        cal = pd.read_csv(INDEX_CSV, usecols=["date"])["date"].astype(str).str.replace("-", "")
        for api, path in [("top_list", TOP_LIST_CSV), ("limit_cpt_list", LIMIT_CPT_CSV), ("dc_hot", DC_HOT_CSV)]:
            old = pd.read_csv(path, dtype={"trade_date": str}, low_memory=False) if os.path.exists(path) else pd.DataFrame()
            last_d = old["trade_date"].max() if len(old) else "20160101"
            todo = [d for d in sorted(cal.unique()) if last_d < d <= latest_ymd]
            added = []
            for d in todo:
                try:
                    df = pro.query(api, trade_date=d)
                    if df is not None and len(df):
                        added.append(df)
                except Exception:
                    pass
                time.sleep(0.08)
            if added:
                new = pd.concat([old] + added, ignore_index=True)
                new["trade_date"] = new["trade_date"].astype(str)
                subset = ["trade_date", "ts_code", "reason"] if api == "top_list" else ["trade_date", "ts_code"]
                new = new.drop_duplicates(subset=subset, keep="last").sort_values("trade_date")
                new.to_csv(path, index=False)
            status[api] = str(max(latest_ymd if added else last_d, last_d))
    except Exception as e:  # noqa: BLE001
        print("[warn] 另类数据增量更新跳过：%s" % str(e)[:80])
    return status


def _load_flow_daily():
    """个股大单+超大单净流入 → 行业/主题日度净流入（亿元），按源文件 mtime 缓存。"""
    src_mtime = os.path.getmtime(MONEYFLOW_CSV)
    if os.path.exists(FLOW_CACHE):
        try:
            meta_fp = FLOW_CACHE + ".mtime"
            if os.path.exists(meta_fp):
                tag = open(meta_fp).read().strip()
                if tag.startswith("v2:") and float(tag[3:]) >= src_mtime:
                    return pd.read_parquet(FLOW_CACHE)
        except Exception:
            pass
    use = ["ts_code", "trade_date", "buy_lg_amount", "sell_lg_amount", "buy_elg_amount", "sell_elg_amount"]
    mf = pd.read_csv(MONEYFLOW_CSV, usecols=use, dtype={"trade_date": str})
    mf["net_mf"] = (mf["buy_lg_amount"] + mf["buy_elg_amount"] - mf["sell_lg_amount"] - mf["sell_elg_amount"]) / 1e4
    sb = pd.read_csv(STOCK_BASIC_CSV, usecols=["ts_code", "industry"]).dropna(subset=["industry"])
    sb["theme"] = sb["industry"].map(industry_to_theme)
    mf = mf.merge(sb, on="ts_code", how="inner")
    mf["date"] = pd.to_datetime(mf["trade_date"])
    gi = mf.groupby(["date", "industry"])["net_mf"].sum().reset_index().rename(columns={"industry": "sector"})
    gi["kind"] = "industry"
    gt = mf.groupby(["date", "theme"])["net_mf"].sum().reset_index().rename(columns={"theme": "sector"})
    gt["kind"] = "theme"
    out = pd.concat([gi, gt], ignore_index=True)
    out.to_parquet(FLOW_CACHE, index=False)
    try:
        open(FLOW_CACHE + ".mtime", "w").write("v2:" + str(src_mtime))
    except Exception:
        pass
    return out


def _load_lhb_daily():
    if not os.path.exists(TOP_LIST_CSV):
        return pd.DataFrame(columns=["date", "sector", "net", "stocks"])
    cols = ["trade_date", "ts_code", "name", "net_amount", "amount"]
    df = pd.read_csv(TOP_LIST_CSV, usecols=cols, dtype={"trade_date": str})
    sb = pd.read_csv(STOCK_BASIC_CSV, usecols=["ts_code", "industry"]).dropna(subset=["industry"])
    sb["theme"] = sb["industry"].map(industry_to_theme)
    df = df.merge(sb, on="ts_code", how="inner")
    df["net"] = pd.to_numeric(df["net_amount"], errors="coerce").fillna(0) / 1e8
    df["date"] = pd.to_datetime(df["trade_date"])
    gi = df.groupby(["date", "industry"]).agg(net=("net", "sum"), stocks=("ts_code", "nunique")).reset_index().rename(columns={"industry": "sector"})
    gi["kind"] = "industry"
    gt = df.groupby(["date", "theme"]).agg(net=("net", "sum"), stocks=("ts_code", "nunique")).reset_index().rename(columns={"theme": "sector"})
    gt["kind"] = "theme"
    return pd.concat([gi, gt], ignore_index=True)


def _match_sectors(text):
    hits = []
    for sec, kws in THEME_KW.items():
        if any(k in text for k in kws):
            hits.append(sec)
    return hits


def _hot_catalysts(ref_date):
    """近 5 个交易日涨停概念 + 人气榜 + 近 45 天政策事件。"""
    start5 = ref_date - pd.Timedelta(days=9)
    start45 = ref_date - pd.Timedelta(days=45)
    concept_rows = []
    sec_concept_hits = {}
    if os.path.exists(LIMIT_CPT_CSV):
        c = pd.read_csv(LIMIT_CPT_CSV, dtype={"trade_date": str})
        c["dt"] = pd.to_datetime(c["trade_date"])
        c = c[(c["dt"] >= start5) & (c["dt"] <= ref_date)].copy()
        for col in ["up_nums", "cons_nums", "pct_chg"]:
            c[col] = pd.to_numeric(c[col], errors="coerce").fillna(0)
        for nm, g in c.groupby("name"):
            days = int(g["dt"].nunique())
            up_sum = int(g["up_nums"].sum())
            max_cons = int(g["cons_nums"].max())
            best = g.sort_values(["up_nums", "pct_chg"], ascending=False).iloc[0]
            secs = _match_sectors(str(nm))
            for s in secs:
                sec_concept_hits[s] = sec_concept_hits.get(s, 0) + up_sum
            concept_rows.append(dict(
                name=nm, days=days, up_nums=up_sum, cons_nums=max_cons,
                up_stat=str(best.get("up_stat") or ""), pct_chg=round(float(best["pct_chg"]), 2),
                sectors=secs[:4], last=str(g["dt"].max().date()),
            ))
    concept_rows.sort(key=lambda x: (x["up_nums"], x["cons_nums"]), reverse=True)

    hot_counts = {}
    if os.path.exists(DC_HOT_CSV):
        h = pd.read_csv(DC_HOT_CSV, usecols=["trade_date", "ts_code", "rank", "data_type"], dtype={"trade_date": str})
        h["dt"] = pd.to_datetime(h["trade_date"])
        h = h[(h["dt"] >= start5) & (h["dt"] <= ref_date) & (h["data_type"] == "A股市场") & (pd.to_numeric(h["rank"], errors="coerce") <= 200)]
        sb = pd.read_csv(STOCK_BASIC_CSV, usecols=["ts_code", "industry"]).dropna(subset=["industry"])
        sb["theme"] = sb["industry"].map(industry_to_theme)
        h = h.merge(sb, on="ts_code", how="inner")
        for col in ["industry", "theme"]:
            for k, v in h.groupby(col)["ts_code"].nunique().items():
                hot_counts[k] = int(v)

    events = []
    sec_event_hits = {}
    if os.path.exists(EVENTS_CSV):
        ev = pd.read_csv(EVENTS_CSV, parse_dates=["date"])
        ev = ev[(ev["date"] >= start45) & (ev["date"] <= ref_date)].sort_values("date", ascending=False)
        for _, r in ev.iterrows():
            secs = _match_sectors(str(r["title"]) + " " + str(r.get("note", "")))
            for s in secs:
                sec_event_hits.setdefault(s, []).append(str(r["title"]))
            events.append(dict(date=str(r["date"].date()), type=str(r["type"]), title=str(r["title"]),
                               note="" if pd.isna(r.get("note")) else str(r["note"]), sectors=secs))
    return concept_rows[:12], sec_concept_hits, hot_counts, events, sec_event_hits


def _pct_rank(s):
    return float(pd.Series(s).rank(pct=True).iloc[0] * 100)


def _metrics_for_table(df_daily, flow_map, lhb_map, bench, kind, concepts_hit, hot_counts, events_hit, ref_date):
    """kind='theme' 用 ret_mv；kind='industry' 用 ret_equal。"""
    flow_piv = flow_map.get(kind, pd.DataFrame())
    lhb_piv = lhb_map.get(kind, pd.DataFrame())
    ret_col = "ret_mv" if kind == "theme" else "ret_equal"
    b = bench.reindex(df_daily["date"].unique()).sort_index().fillna(0)
    b_nav = (1 + b).cumprod()
    b_ret20 = float(b_nav.iloc[-1] / b_nav.iloc[-21] - 1) * 100
    b_ret60 = float(b_nav.iloc[-1] / b_nav.iloc[-61] - 1) * 100
    b_wk = float(b_nav.iloc[-1] / b_nav.iloc[-6] - 1) * 100
    wk_days = sorted(df_daily["date"].unique())[-6]
    prev_y_end = b[b.index < "%d-01-01" % ref_date.year]
    b_ytd = float(b_nav.iloc[-1] / ((1 + prev_y_end).cumprod().iloc[-1]) - 1) * 100 if len(prev_y_end) else None

    tot_amt = df_daily.groupby("date")["amount"].sum().sort_index()
    tot_amt_20 = float(tot_amt.iloc[-20:].mean())
    rows = []
    histories = {}

    for sec, g in df_daily.groupby("sector"):
        g = g.sort_values("date").set_index("date")
        r = pd.to_numeric(g[ret_col], errors="coerce").fillna(0)
        nav = (1 + r).cumprod()
        rs_nav = nav / b_nav.reindex(nav.index).ffill()
        last_d = nav.index[-1]
        ret20 = float(nav.iloc[-1] / nav.iloc[-21] - 1) * 100
        ret60 = float(nav.iloc[-1] / nav.iloc[-61] - 1) * 100
        wk = float(nav.iloc[-1] / nav.iloc[-6] - 1) * 100
        prev_y = nav[nav.index < "%d-01-01" % ref_date.year]
        ytd = float(nav.iloc[-1] / prev_y.iloc[-1] - 1) * 100 if len(prev_y) else None
        y1 = nav.iloc[-250:]
        mdd_1y = float((y1 / y1.cummax() - 1).min() * 100)
        dd_now = float((nav.iloc[-1] / y1.max() - 1) * 100)

        # 相对强度（横截面分位）
        rs20, rs60 = ret20 - b_ret20, ret60 - b_ret60
        rs_raw = 0.5 * rs20 + 0.5 * rs60

        # 资金流
        fl = flow_piv[sec].reindex(nav.index).fillna(0) if sec in flow_piv else pd.Series(0.0, index=nav.index)
        amt = pd.to_numeric(g["amount"], errors="coerce").fillna(0)
        mf20 = float(fl.iloc[-20:].sum())
        mf5 = float(fl.iloc[-5:].sum())
        amt20_yi = float(amt.iloc[-20:].sum()) / 1e8
        flow_ratio = mf20 / amt20_yi * 100 if amt20_yi > 0 else 0.0
        fl_w = fl.resample("W-FRI").sum().iloc[-4:]
        pos_wks = int((fl_w > 0).sum())
        flow_raw = flow_ratio + 0.04 * (pos_wks - 2)

        # 拥挤度：20 日平均成交占比在自身近 750 日分位
        share = (amt / tot_amt.reindex(amt.index).replace(0, np.nan)).fillna(0)
        sh20 = share.rolling(20, min_periods=10).mean().dropna()
        crowd_pct = float((sh20.iloc[-750:] <= sh20.iloc[-1]).mean() * 100) if len(sh20) else 50.0
        pos_score = max(0.0, min(100.0, 100.0 - crowd_pct))

        # 估值：PE 中位数在自身近 1250 日分位
        pe = pd.to_numeric(g["pe_median"], errors="coerce").dropna()
        pe = pe[pe > 0]
        if len(pe) >= 60:
            pe_pct = float((pe.iloc[-1250:] <= pe.iloc[-1]).mean() * 100)
            val_score = 100.0 - pe_pct
        else:
            pe_pct, val_score = None, 50.0

        # 龙虎榜（近 20 日净买入占成交额）
        lh = lhb_piv[sec].reindex(nav.index).fillna(0) if sec in lhb_piv else pd.Series(0.0, index=nav.index)
        lhb20 = float(lh.iloc[-20:].sum())
        lhb_ratio = lhb20 / amt20_yi * 100 if amt20_yi > 0 else 0.0

        c_hits = int(concepts_hit.get(sec, 0))
        h_cnt = int(hot_counts.get(sec, 0))
        ev_list = events_hit.get(sec, [])
        cat_raw = lhb_ratio * 10 + min(c_hits, 40) * 0.6 + min(h_cnt, 15) * 1.2 + min(len(ev_list), 3) * 8.0

        rows.append(dict(
            sector=sec, kind=kind, wk=wk, wk_ex=wk - b_wk, ret20=ret20, ret60=ret60, ytd=ytd,
            rs20=rs20, rs60=rs60, rs_raw=rs_raw, mdd_1y=mdd_1y, dd_now=dd_now,
            mf5=mf5, mf20=mf20, flow_ratio=flow_ratio, pos_wks=pos_wks, flow_raw=flow_raw,
            amt_share=float(share.iloc[-20:].mean() * 100), tot_amt_20=tot_amt_20,
            crowd_pct=crowd_pct, pos_score=pos_score, pe=float(pe.iloc[-1]) if len(pe) else None,
            pe_pct=pe_pct, val_score=val_score, lhb20=lhb20, lhb_ratio=lhb_ratio,
            c_hits=c_hits, hot_cnt=h_cnt, ev_list=ev_list[:3], cat_raw=cat_raw,
        ))

        # 详情历史：近 250 日归一化净值 + 近 12 周主力净流入
        wk_nav = nav.resample("W-FRI").last().dropna().iloc[-104:]
        wk_b = b_nav.reindex(wk_nav.index).ffill()
        wk_rs = rs_nav.resample("W-FRI").last().dropna().reindex(wk_nav.index).ffill()
        wk_fl = fl.resample("W-FRI").sum().iloc[-12:]
        histories[sec] = dict(
            dates=[str(d.date()) for d in wk_nav.index],
            nav=[round(float(x / wk_nav.iloc[0] * 100), 2) for x in wk_nav],
            bench=[round(float(x / wk_b.iloc[0] * 100), 2) for x in wk_b],
            rs=[round(float(x / wk_rs.iloc[0] * 100), 2) for x in wk_rs],
            flow_dates=[str(d.date()) for d in wk_fl.index],
            flow_wk=[round(float(x), 2) for x in wk_fl.values],
        )

    df = pd.DataFrame(rows)
    df["rs_score"] = df["rs_raw"].rank(pct=True) * 100
    df["cap_score"] = df["flow_raw"].rank(pct=True) * 100
    df["cat_score"] = df["cat_raw"].rank(pct=True) * 100
    df["score"] = (0.25 * df["rs_score"] + 0.25 * df["cap_score"] + 0.15 * df["val_score"] +
                   0.15 * df["cat_score"] + 0.20 * df["pos_score"]).round(1)
    df = df.sort_values("score", ascending=False).reset_index(drop=True)

    out_rows = []
    for rank, r in df.iterrows():
        sc = float(r["score"])
        crowded = bool(r["crowd_pct"] >= 85)
        if sc >= 68 and not crowded:
            grade = "重点配置"
        elif sc >= 56:
            grade = "积极关注"
        elif sc >= 44:
            grade = "中性观察"
        else:
            grade = "暂避偏弱"
        pros, cons = [], []
        if r["rs_score"] >= 75:
            pros.append("相对强度前 %d%%（20日超额 %s%.1f%%）" % (max(1, round(100 - r["rs_score"])), "+" if r["rs20"] >= 0 else "", r["rs20"]))
        elif r["rs_score"] <= 25:
            cons.append("近 20 日跑输沪深300 %.1f%%" % abs(r["rs20"]))
        if r["mf20"] > 0 and r["cap_score"] >= 60:
            pros.append("主力 20 日净流入 %.1f 亿（连续 %d 周）" % (r["mf20"], r["pos_wks"]))
        elif r["mf20"] < 0 and r["cap_score"] <= 35:
            cons.append("主力 20 日净流出 %.1f 亿" % abs(r["mf20"]))
        elif r["mf20"] < 0 and r["cap_score"] >= 75:
            pros.append("全市场流出中相对抗跌（资金分位前 %d%%）" % max(1, round(100 - r["cap_score"])))
        if r["c_hits"] > 0 or r["ev_list"]:
            cat_txt = []
            if r["c_hits"] > 0:
                cat_txt.append("涨停概念活跃")
            if r["ev_list"]:
                ev_t = r["ev_list"][0]
                parts = [p for p in ev_t.replace("；", "，").split("，") if p]
                short_ev = "，".join(parts[:2]) if len("，".join(parts[:2])) <= 26 else parts[0][:24]
                cat_txt.append("政策催化「%s」" % short_ev)
            pros.append("、".join(cat_txt))
        if r["crowd_pct"] >= 85:
            cons.append("成交拥挤度达 %d%% 分位，谨防追高" % round(r["crowd_pct"]))
        elif pd.notna(r["pe_pct"]) and r["pe_pct"] >= 85:
            cons.append("估值处 5 年 %d%% 分位偏高" % round(r["pe_pct"]))
        elif r["crowd_pct"] <= 30 and r["rs20"] > 0:
            pros.append("低拥挤（%d%% 分位）下强度转强" % round(r["crowd_pct"]))
        if r["lhb20"] > 0:
            pros.append("龙虎榜净买 %.1f 亿" % r["lhb20"])
        reason = "；".join((pros[:2] + cons[:1]) or ["量价与资金信号中性，等待方向确认"])
        out_rows.append(dict(
            rank=rank + 1, sector=r["sector"], kind=kind, grade=grade, score=sc, crowded=crowded,
            wk=round(r["wk"], 2), wk_ex=round(r["wk_ex"], 2), ret20=round(r["ret20"], 2), ret60=round(r["ret60"], 2),
            ytd=round(r["ytd"], 2) if pd.notna(r["ytd"]) else None,
            rs20=round(r["rs20"], 2), rs60=round(r["rs60"], 2), mdd_1y=round(r["mdd_1y"], 2), dd_now=round(r["dd_now"], 2),
            mf5=round(r["mf5"], 2), mf20=round(r["mf20"], 2), flow_ratio=round(r["flow_ratio"], 2), pos_wks=int(r["pos_wks"]),
            amt_share=round(r["amt_share"], 2), crowd_pct=round(r["crowd_pct"]),
            pe=round(r["pe"], 1) if pd.notna(r["pe"]) else None,
            pe_pct=round(r["pe_pct"]) if pd.notna(r["pe_pct"]) else None,
            lhb20=round(r["lhb20"], 2), c_hits=int(r["c_hits"]), hot_cnt=int(r["hot_cnt"]),
            rs_score=round(r["rs_score"]), cap_score=round(r["cap_score"]), val_score=round(r["val_score"]),
            cat_score=round(r["cat_score"]), pos_score=round(r["pos_score"]),
            ev_list=r["ev_list"], reason=reason,
        ))
    return out_rows, histories, b_wk, b_ret20, b_ytd


def _clean_stock_name(raw):
    s = str(raw).replace(" ", "").strip()
    for p in ("XD", "XR", "DR"):
        if s.startswith(p):
            s = s[len(p):]
            break
    if len(s) == 4 and s.endswith("股"):
        s += "份"
    return s


def _build_breakdowns(ref_date, ind_rows):
    """为 20 大主题构建细分行业拆解：市值占比、行业评分、市值前 3 龙头股及周涨跌。"""
    import pyarrow.parquet as pq
    ind_map = {r["sector"]: r for r in ind_rows}
    sb = pd.read_csv(STOCK_BASIC_CSV, usecols=["ts_code", "name", "industry"]).dropna(subset=["industry"])
    start_d = ref_date - pd.Timedelta(days=20)
    try:
        tbl = pq.read_table(PANEL_PARQUET, columns=["date", "ticker", "close", "total_mv"],
                            filters=[("date", ">=", start_d.to_pydatetime())])
        df = tbl.to_pandas()
    except Exception:
        df = pq.read_table(PANEL_PARQUET, columns=["date", "ticker", "close", "total_mv"]).to_pandas()
        df = df[df["date"] >= start_d]
    df["date"] = pd.to_datetime(df["date"])
    df = df[df["date"] <= ref_date].sort_values(["ticker", "date"])
    df = df.merge(sb, left_on="ticker", right_on="ts_code", how="inner")
    last_g = df.groupby("ticker").last()
    first_g = df.groupby("ticker").first()
    last_g["wk"] = (last_g["close"] / first_g["close"] - 1) * 100

    ind_mv, ind_n, ind_leaders = {}, {}, {}
    for ind_name, g in last_g.groupby("industry"):
        tot = float(g["total_mv"].sum())
        ind_mv[ind_name] = tot
        ind_n[ind_name] = int(len(g))
        top3 = g.nlargest(3, "total_mv")
        ind_leaders[ind_name] = [
            dict(name=_clean_stock_name(r["name"]), code=idx,
                 mv_yi=round(float(r["total_mv"]) / 1e4, 0),
                 wk=round(float(r["wk"]), 1) if pd.notna(r["wk"]) else None)
            for idx, r in top3.iterrows()
        ]

    out = {}
    for theme, inds in THEME_MAP.items():
        tot = sum(ind_mv.get(i, 0.0) for i in inds)
        items = []
        for i in inds:
            if i not in ind_map or ind_mv.get(i, 0) <= 0:
                continue
            r = ind_map[i]
            items.append(dict(
                name=i, mv_share=round(ind_mv[i] / tot * 100, 1) if tot > 0 else 0,
                n=ind_n.get(i, 0), score=r["score"], grade=r["grade"], wk=r["wk"],
                mf20=r["mf20"], leaders=ind_leaders.get(i, []),
            ))
        items.sort(key=lambda x: -x["mv_share"])
        out[theme] = items
    return out


def main():
    ind = pd.read_parquet(os.path.join(CACHE_DIR, "industry_daily.parquet"))
    th = pd.read_parquet(os.path.join(CACHE_DIR, "theme_daily.parquet"))
    ind["date"] = pd.to_datetime(ind["date"])
    th["date"] = pd.to_datetime(th["date"])
    # 「其他」是 1~14 只小票的杂项桶（数据 2026-07 起已停更），不参与 20 大主题排行
    th = th[th["theme"] != "其他"].copy()
    ref_date = max(ind["date"].max(), th["date"].max())
    latest_ymd = ref_date.strftime("%Y%m%d")

    upd = _update_alt_data(latest_ymd)
    lhb_asof = upd.get("top_list") or (pd.read_csv(TOP_LIST_CSV, usecols=["trade_date"], dtype=str)["trade_date"].max()
                                       if os.path.exists(TOP_LIST_CSV) else "")

    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")["沪深300"].dropna()
    bench = px.pct_change(fill_method=None)

    print("聚合个股主力资金流（10 年缓存）…")
    flow_df = _load_flow_daily()
    flow_map = {k: g.pivot(index="date", columns="sector", values="net_mf") for k, g in flow_df.groupby("kind")}
    lhb_df = _load_lhb_daily()
    lhb_map = {k: g.pivot(index="date", columns="sector", values="net") for k, g in lhb_df.groupby("kind")}

    concepts, concepts_hit, hot_counts, events, events_hit = _hot_catalysts(ref_date)

    th_in = th.rename(columns={"theme": "sector"})
    ind_in = ind.rename(columns={"industry": "sector"})
    theme_rows, theme_hist, b_wk, b_ret20, b_ytd = _metrics_for_table(
        th_in, flow_map, lhb_map, bench, "theme", concepts_hit, hot_counts, events_hit, ref_date)
    ind_rows, ind_hist, _, _, _ = _metrics_for_table(
        ind_in, flow_map, lhb_map, bench, "industry", concepts_hit, hot_counts, events_hit, ref_date)

    print("构建 20 大主题细分行业拆解与龙头股…")
    breakdowns = _build_breakdowns(ref_date, ind_rows)
    payload = dict(
        asof=str(ref_date.date()), week_end=str(ref_date.date()), lhb_asof=lhb_asof,
        bench=dict(name="沪深300", wk=round(b_wk, 2), ret20=round(b_ret20, 2),
                   ytd=round(b_ytd, 2) if pd.notna(b_ytd) else None),
        themes=theme_rows, industries=ind_rows, histories=dict(themes=theme_hist, industries=ind_hist),
        breakdowns=breakdowns,
        hot_concepts=concepts, events=events[:8],
        method="RS 相对强度25% + CAP 资金趋势25% + VAL 估值位置15% + CAT 事件催化15% + POS 拥挤安全20%",
    )
    js = "window.WAW = window.WAW || {};\nwindow.WAW.weekly_sector=%s;\n" % json.dumps(
        payload, ensure_ascii=False, separators=(",", ":"))
    open(OUT_JS, "w", encoding="utf-8").write(js)
    print("板块观察页 → %s（%.1f KB，基准日 %s，龙虎榜截至 %s）" % (
        OUT_JS, os.path.getsize(OUT_JS) / 1024, ref_date.date(), lhb_asof))
    for r in theme_rows[:5]:
        print("  #%d %-8s %5.1f %s ｜ 20日超额 %+.1f%% ｜ 20日主力 %+.1f亿 ｜ %s" % (
            r["rank"], r["sector"], r["score"], r["grade"], r["rs20"], r["mf20"], r["reason"][:42]))


if __name__ == "__main__":
    main()
