# -*- coding: utf-8 -*-
"""本策略（板块主线进攻轮动 + 美联储S1港股准入）→ web/sector_strat.js

规则：
- 第一层：20 个 A 股大主题（市值加权）进攻得分；当美联储点阵宽松信号 S1 开启时，3 个港股主题组（固定全收益指数信号）一并参与主线竞争，S1 关闭则港股退出竞争。第 1 名领先当前主线超过 3 分才换主线；
- 第二层：主线内按全收益指数进攻得分选 Top2，权重 60%/40%（不足 2 个余仓进短融），实盘标的为固定 ETF；
- 闸门（进攻型）：沪深300 六维快频分 F≥−0.15 满仓、−0.65≤F<−0.15 半仓、F<−0.65 清仓；余仓配国债趋势（10年国债ETF在MA60上方配国债，线下回短融）；
- 执行：周五收盘出信号、下一交易日开盘价成交，单边万五按换手双边扣除，闲置资金按 511360 日收益计息。
兼容说明：保留 SECTOR_GROUPS / GROUP_ETF / GROUP_TO_IND / load_inputs() 供下游观察池与更新脚本导入。
"""
import json
import os
import re
import sys

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, CACHE_DIR, APP_DATA, PANEL_PARQUET, STOCK_BASIC_CSV, ETF_DAILY_CSV, ETF_BASIC_CSV, DATA_DIR  # noqa: E402
from theme_map import THEME_MAP  # noqa: E402

OUT = os.path.join(ROOT, "web", "sector_strat_local.js")
STATE_FP = os.path.join(APP_DATA, "sector_strat_state.json")
SUB_CACHE = os.path.join(CACHE_DIR, "sub_industry_mv_daily.parquet")
COST = 0.0005
W_LONG, W_SHORT = 0.8, 0.2
SUB_WEIGHTS = [0.6, 0.4]

# 细分赛道定义：同花顺行业（贴合 A 股资金主线篮子）→ 上市满120日且20日日均额≥0.5亿后用真实ETF
# 注意：食品饮料赛道实盘仅匹配「中证全指食品ETF(159151等，不含白酒)」，避免与酒ETF(512690)重复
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
    ("食品饮料", "全指食品"),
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

# 细分赛道 → 实盘 ETF 简称与默认代码（页面展示与实盘买入标的对齐）
GROUP_ETF = {
    "半导体设备": ("半导体设备ETF", "159516.SZ"), "芯片": ("芯片ETF", "159995.SZ"),
    "通信光模块": ("通信ETF", "515880.SH"), "人工智能": ("人工智能ETF", "159819.SZ"),
    "云计算软件": ("软件ETF", "159852.SZ"), "计算机": ("计算机ETF", "512720.SH"),
    "消费电子": ("消费电子ETF", "159732.SZ"), "机器人": ("机器人ETF", "562500.SH"),
    "创新药": ("创新药ETF", "159992.SZ"), "医疗": ("医疗ETF", "512170.SH"),
    "生物医药": ("医药ETF", "512010.SH"), "白酒": ("酒ETF", "512690.SH"),
    "食品饮料": ("食品ETF", "159151.SZ"), "主要消费": ("主要消费ETF", "159928.SZ"),
    "旅游": ("旅游ETF", "159766.SZ"), "游戏": ("游戏ETF", "159869.SZ"),
    "传媒影视": ("传媒ETF", "512980.SH"), "家电": ("家电ETF", "159996.SZ"),
    "新能源车": ("新能源车ETF", "515030.SH"), "电池": ("电池ETF", "159755.SZ"),
    "光伏": ("光伏ETF", "515790.SH"), "新能源": ("新能源ETF", "516160.SH"),
    "电力绿电": ("电力ETF", "159611.SZ"), "煤炭": ("煤炭ETF", "515220.SH"),
    "钢铁": ("钢铁ETF", "515210.SH"), "稀土": ("稀土ETF", "516150.SH"),
    "有色金属": ("有色金属ETF", "512400.SH"), "油气石化": ("油气ETF", "561360.SH"),
    "化工": ("化工ETF", "159870.SZ"), "建材": ("建材ETF", "159745.SZ"),
    "基建": ("基建ETF", "516950.SH"), "房地产": ("房地产ETF", "512200.SH"),
    "银行": ("银行ETF", "512800.SH"), "证券": ("证券ETF", "512880.SH"),
    "非银保险": ("非银ETF", "512070.SH"), "军工国防": ("军工ETF", "512660.SH"),
    "农业养殖": ("养殖ETF", "159865.SZ"), "机械工程": ("工程机械ETF", "560280.SH"),
    "物流航运": ("物流ETF", "516910.SH"),
}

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


def ind_to_theme(ind):
    for t, il in THEME_MAP.items():
        if ind in il:
            return t
    return None


SUB_TO_THEME = {g: next((ind_to_theme(i) for i in il if ind_to_theme(i)), None) for g, il in GROUP_TO_IND.items()}


def build_sub_index():
    sb = pd.read_csv(STOCK_BASIC_CSV, usecols=["ts_code", "industry"])
    old = pd.read_parquet(SUB_CACHE) if os.path.exists(SUB_CACHE) else None
    start_ts = None
    if old is not None and len(old):
        old["date"] = pd.to_datetime(old["date"])
        start_ts = old["date"].max() - pd.Timedelta(days=15)
    else:
        print("从全A面板构建市值加权细分行业指数（2016–2026）...")
    tbl = pq.read_table(PANEL_PARQUET, columns=["date", "ticker", "close", "total_mv"],
                        filters=[("date", ">=", start_ts.to_pydatetime())] if start_ts is not None else None)
    df = tbl.to_pandas()
    df["date"] = pd.to_datetime(df["date"])
    df = df.merge(sb, left_on="ticker", right_on="ts_code", how="inner").dropna(subset=["industry"])
    df = df.sort_values(["ticker", "date"])
    df["pct"] = df.groupby("ticker")["close"].pct_change(fill_method=None)
    df["prev_mv"] = df.groupby("ticker")["total_mv"].shift(1)
    df["pct_x_mv"] = df["pct"] * df["prev_mv"]
    g = df.groupby(["date", "industry"])
    inc = pd.DataFrame({"ret_mv": g["pct_x_mv"].sum() / g["prev_mv"].sum()}).reset_index()
    if old is not None and len(old):
        inc = inc[inc["date"] > old["date"].max()]
        out = pd.concat([old, inc], ignore_index=True).drop_duplicates(["date", "industry"], keep="last")
    else:
        out = inc
    out.to_parquet(SUB_CACHE, index=False)
    return out


def load_inputs():
    sub = build_sub_index()
    cal = pd.DatetimeIndex(sorted(sub["date"].unique()))
    ind_ret = sub.pivot(index="date", columns="industry", values="ret_mv").reindex(cal).fillna(0)

    th = pd.read_parquet(os.path.join(CACHE_DIR, "theme_daily.parquet"))
    th["date"] = pd.to_datetime(th["date"])
    ret_t = th.pivot(index="date", columns="theme", values="ret_mv").reindex(cal).fillna(0)
    amt_t = th.pivot(index="date", columns="theme", values="amount").reindex(cal).fillna(0)

    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")["沪深300"].dropna()
    px = px[px > 0].reindex(cal).ffill()
    b_nav = (1 + px.pct_change(fill_method=None).fillna(0)).cumprod()

    rel_t = (1 + ret_t).cumprod().div(b_nav, axis=0)
    sig_t = (W_LONG * (rel_t / rel_t.shift(120) - 1).rank(axis=1, pct=True)
             + W_SHORT * (rel_t / rel_t.shift(20) - 1).rank(axis=1, pct=True)) * 100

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
    elig = ed[(ed["bar_n"] >= 120) & (ed["amt20"] >= 0.05)]
    best = elig.sort_values(["date", "amt20"], ascending=[True, False]).drop_duplicates(["date", "grp"])
    etf_r = best.pivot(index="date", columns="grp", values="ret").reindex(cal)
    etf_c = best.pivot(index="date", columns="grp", values="ts_code").reindex(cal).ffill()

    hyb_ret = pd.DataFrame(index=cal, columns=list(GROUP_TO_IND.keys()), dtype=float)
    is_etf = pd.DataFrame(False, index=cal, columns=hyb_ret.columns)
    for grp, inds in GROUP_TO_IND.items():
        valid = [i for i in inds if i in ind_ret.columns]
        idx_r = ind_ret[valid].mean(axis=1)
        if grp in etf_r.columns:
            er = etf_r[grp]
            hyb_ret[grp] = er.fillna(idx_r)
            is_etf[grp] = er.notna() & idx_r.notna()
        else:
            hyb_ret[grp] = idx_r

    rel_g = (1 + hyb_ret).cumprod().div(b_nav, axis=0)
    sig_g = (W_LONG * (rel_g / rel_g.shift(120) - 1).rank(axis=1, pct=True)
             + W_SHORT * (rel_g / rel_g.shift(20) - 1).rank(axis=1, pct=True)) * 100
    return cal, ret_t, amt_t, hyb_ret, is_etf, etf_c, sig_t, sig_g, rel_t, rel_g, b_nav


def perf_detail(nav, rets, dates):
    yrs = (dates[-1] - dates[0]).days / 365.25
    cagr = (nav.iloc[-1] ** (1 / yrs) - 1) * 100 if yrs > 0 else 0.0
    vol = rets.std() * np.sqrt(252) * 100
    sharpe = (rets.mean() / rets.std() * np.sqrt(252)) if rets.std() > 0 else 0.0
    downside = rets[rets < 0].std()
    sortino = (rets.mean() / downside * np.sqrt(252)) if downside > 0 else 0.0
    dd = nav / nav.cummax() - 1
    mdd = dd.min() * 100
    uw = max_uw = 0
    for v in dd:
        if v < -1e-9:
            uw += 1
            max_uw = max(max_uw, uw)
        else:
            uw = 0
    m_rets = (1 + rets).resample("ME").prod() - 1
    month_win = (m_rets > 0).mean() * 100 if len(m_rets) else 0.0
    return dict(cagr=round(float(cagr), 2), vol=round(float(vol), 2), sharpe=round(float(sharpe), 2),
                sortino=round(float(sortino), 2), mdd=round(float(mdd), 2),
                calmar=round(float(cagr / abs(mdd)), 2) if mdd < 0 else 0.0,
                max_uw=int(max_uw), month_win=round(float(month_win), 1))


def load_old_curves(dates):
    fp = os.path.join(ROOT, "web", "sector_rotation.js")
    old_top5 = None
    if os.path.exists(fp):
        m = re.search(r"window\.WAW\.sector_rotation=(\{.*\});", open(fp, encoding="utf-8").read(), re.S)
        if m:
            d = json.loads(m.group(1))
            s = pd.Series(d["series"]["top5"], index=pd.to_datetime(d["series"]["dates"])).reindex(dates, method="ffill")
            s.iloc[0] = 1.0
            old_top5 = s / s.iloc[0]
    return old_top5


def _emp_pct(val_ser, base_df):
    """将序列值映射到基准矩阵当日截面分布中的精确平均秩分位（0~1），保证与基准 rank(pct=True) 同标尺。"""
    b = base_df.values
    ok = ~np.isnan(b)
    n = ok.sum(axis=1)
    v = val_ser.values[:, None]
    less = ((b < v) & ok).sum(axis=1)
    eq = ((b == v) & ok).sum(axis=1)
    out = np.where(n > 0, (less + (eq + 1.0) / 2.0) / np.where(n > 0, n, 1.0), np.nan)
    return pd.Series(out, index=val_ser.index)


PAPER_INIT_CAP = 1_000_000.0
PAPER_CASH_CODE = "511360.SH"
PAPER_VERSION = "v4_c5_clean"
MAIN_BUF = 3.0
GATE_FULL_TH = -0.15
GATE_HALF_TH = -0.65
BOND_MA_N = 60


def load_paper_px(codes):
    """实盘定价：优先干净口径 fund_daily 缓存，缺失日期回退本地 ETF 日线表（不使用外部网页补价）。"""
    need = sorted(set(codes) | {PAPER_CASH_CODE})
    frames = []
    clean_pq = os.path.join(CACHE_DIR, "sector_clean_etf_daily.parquet")
    if os.path.exists(clean_pq):
        c = pd.read_parquet(clean_pq)
        c = c[c["etf_code"].isin(need)]
        if len(c):
            frames.append(c[["etf_code", "date", "open", "close"]].rename(columns={"etf_code": "ts_code"}))
    base = pd.read_csv(ETF_DAILY_CSV, usecols=["ts_code", "trade_date", "open", "close"])
    base = base[base["ts_code"].isin(need)].copy()
    base["date"] = pd.to_datetime(base["trade_date"].astype(str), format="%Y%m%d")
    frames.append(base[["ts_code", "date", "open", "close"]])
    qd_pq = os.path.join(DATA_DIR, "qdii", "qdii_fund_daily.parquet")
    if os.path.exists(qd_pq):
        qd = pd.read_parquet(qd_pq)
        qd = qd[qd["ts_code"].isin(need)].copy()
        if len(qd):
            qd["date"] = pd.to_datetime(qd["trade_date"].astype(str), format="%Y%m%d")
            frames.append(qd[["ts_code", "date", "open", "close"]])
    df = pd.concat(frames, ignore_index=True)
    df = df.drop_duplicates(["ts_code", "date"], keep="first").sort_values(["ts_code", "date"])
    return {code: g.set_index("date").sort_index() for code, g in df.groupby("ts_code")}


def init_c_paper_state_replay(state_fp, target_seq, inception_date, signal_asof_last):
    """按主实盘同一 inception 日、100 万现金起步，用历史周五信号与真实开盘价逐日重放生成 C 实盘初始状态（仅起点不一致时执行一次）。"""
    cash = float(PAPER_INIT_CAP)
    positions, trades = {}, []
    pending = None
    last_sig = ""
    sig_map = {x["signal_date"]: x["target_picks"] for x in target_seq if x["signal_date"] >= inception_date}
    code_names = {}
    for x in target_seq:
        for p in x["target_picks"]:
            code_names[p["code"]] = p["label"]
    for p in (target_seq[-1]["target_picks"] if target_seq else []):
        code_names[p["code"]] = p["label"]
    code_names["511260.SH"] = "10年国债ETF"

    need_codes = sorted(set(list(code_names.keys()) + [PAPER_CASH_CODE]))
    px = load_paper_px(need_codes)
    px = {c: df for c, df in px.items() if len(df)}
    hs_days = pd.to_datetime(pd.read_csv(INDEX_CSV, usecols=["date"])["date"].astype(str), errors="coerce").dropna()
    data_max = min([df.index.max() for df in px.values()] + ([hs_days.max()] if len(hs_days) else []))
    start = pd.Timestamp(inception_date)
    cash_ret = px[PAPER_CASH_CODE]["close"].pct_change() if PAPER_CASH_CODE in px else None
    trade_days = px[PAPER_CASH_CODE].index
    trade_days = trade_days[(trade_days >= start) & (trade_days <= data_max)]
    nav = [dict(d=str(start.date()), nav=1.0)]
    done = {nav[0]["d"]}
    label_of = dict(code_names)

    for d in trade_days:
        ds = str(d.date())
        if pending:
            ed_req = pd.Timestamp(pending["exec_date"])
            need_c = list(set(list(pending["target"].keys()) + list(positions.keys())))
            if d >= ed_req and all(c in px and d in px[c].index for c in need_c):
                ed = d
                nav_open = cash + sum(sh * float(px[c].loc[ed, "open"]) for c, sh in positions.items() if c in px)
                for c in list(positions.keys()):
                    if c not in px or ed not in px[c].index:
                        continue
                    pr = float(px[c].loc[ed, "open"])
                    sh_now = positions[c]
                    cur_val = sh_now * pr
                    tgt_val = pending["target"].get(c, 0.0) * nav_open
                    if tgt_val == 0 or cur_val - tgt_val > max(500.0, 0.003 * nav_open):
                        sh_sell = sh_now if tgt_val == 0 else min(sh_now, int((cur_val - tgt_val) / (pr * (1 - COST))))
                        if sh_sell > 0:
                            cash += sh_sell * pr * (1 - COST)
                            left = sh_now - sh_sell
                            if left > 0:
                                positions[c] = left
                            else:
                                positions.pop(c, None)
                            trades.append(dict(d=str(ed.date()), side="卖出", code=c,
                                               name=label_of.get(c, c), px=round(pr, 3), shares=int(sh_sell)))
                nav_open = cash + sum(sh * float(px[c].loc[ed, "open"]) for c, sh in positions.items() if c in px)
                for code, wgt in sorted(pending["target"].items(), key=lambda kv: -kv[1]):
                    if code not in px or ed not in px[code].index:
                        continue
                    pr = float(px[code].loc[ed, "open"])
                    cur_val = positions.get(code, 0) * pr
                    buy_val = wgt * nav_open - cur_val
                    if buy_val > 1.0:
                        sh = int(min(buy_val / (pr * (1 + COST)), cash / (pr * (1 + COST))))
                        if sh > 0:
                            cash -= sh * pr * (1 + COST)
                            positions[code] = positions.get(code, 0) + sh
                            trades.append(dict(d=str(ed.date()), side="买入", code=code,
                                               name=label_of.get(code, code), px=round(pr, 3), shares=int(sh)))
                pending = None

        if ds not in done:
            if cash_ret is not None and d in cash_ret.index and pd.notna(cash_ret.loc[d]):
                cash *= (1 + float(cash_ret.loc[d]))
            v = cash + sum(sh * float(px[c]["close"].asof(d)) for c, sh in positions.items() if c in px)
            nav.append(dict(d=ds, nav=round(v / PAPER_INIT_CAP, 4)))
            done.add(ds)

        if ds in sig_map and ds > last_sig:
            tw = {p["code"]: float(p["weight"]) / 100.0 for p in sig_map[ds]}
            cur_close_val = {c: sh * float(px[c]["close"].asof(d)) for c, sh in positions.items() if c in px}
            tot_close = cash + sum(cur_close_val.values())
            tw_diff_ok = all(abs(cur_close_val.get(c, 0.0) / tot_close - tw.get(c, 0.0)) <= 0.02
                             for c in set(list(cur_close_val.keys()) + list(tw.keys()))) if tot_close > 0 else False
            fut = [x for x in trade_days if x > d]
            ed_next = str(fut[0].date()) if fut else (pd.Timestamp(ds) + pd.Timedelta(days=3)).strftime("%Y-%m-%d")
            if not tw_diff_ok:
                cash_pct = max(0.0, 1.0 - sum(tw.values())) * 100
                note_parts = ["%s %.0f%%" % (label_of.get(c, c), w * 100) for c, w in sorted(tw.items(), key=lambda kv: -kv[1])]
                if cash_pct > 0.5:
                    note_parts.append("短融现金 %.0f%%" % cash_pct)
                pending = dict(signal_date=ds, exec_date=ed_next, target=tw,
                               note="调仓至 " + " + ".join(note_parts))
            else:
                pending = None
            last_sig = ds

    st = dict(version="v1_qdii_c", inception=str(start.date()), cash=cash, positions=positions,
              pending=pending, nav=nav, trades=trades, last_signal_asof=signal_asof_last or last_sig)
    tmp = state_fp + ".tmp"
    json.dump(st, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(tmp, state_fp)


def run_sector_paper(target_picks, signal_date, state_fp=None, paper_version=None, extra_names=None):
    """正式实盘：100 万本金，周五信号 → 下一交易日开盘整手调仓，闲置资金按短融ETF收益计息。"""
    state_fp = state_fp or STATE_FP
    paper_version = paper_version or PAPER_VERSION
    tw = {p["code"]: float(p["weight"]) / 100.0 for p in target_picks}
    code2name = {p["code"]: p["label"] for p in target_picks}
    code2name[PAPER_CASH_CODE] = "短融ETF"
    st = json.load(open(state_fp, encoding="utf-8")) if os.path.exists(state_fp) else {}
    # 补齐历史已成交持仓的 ETF 中文简称（避免展示裸代码）
    short_by_code = {}
    try:
        from sector_clean_data import SHORT_ETF as _SE
        _m = pd.read_csv(os.path.join(APP_DATA, "sector_clean_master.csv"), usecols=["track", "etf_code"])
        short_by_code = {r["etf_code"]: _SE.get(r["track"], r["track"]) for _, r in _m.iterrows()}
    except Exception:
        short_by_code = {}
    short_by_code.update({"512690.SH": "酒ETF", "159151.SZ": "食品ETF", "511260.SH": "10年国债ETF"})
    short_by_code.update(extra_names or {})
    for c in (st.get("positions") or {}).keys():
        if c not in code2name:
            code2name[c] = short_by_code.get(c, c)

    held = list((st.get("positions") or {}).keys())
    if st.get("pending"):
        held += list(st["pending"].get("target", {}).keys())
        held += [x["code"] for x in (st["pending"].get("sell") or [])]

    # 升级到 C5 干净口径时保留净值、现金、持仓与成交历史，但旧挂单作废、按新模型重新评估调仓
    if st.get("version") == "v3_paper":
        st["version"] = paper_version
        st["pending"] = None
        st["last_signal_asof"] = None
    elif st.get("version") != paper_version:
        today_s = pd.Timestamp.today().strftime("%Y-%m-%d")
        st = dict(version=paper_version, inception=today_s, cash=PAPER_INIT_CAP, positions={},
                  pending=None, nav=[dict(d=today_s, nav=1.0)], trades=[], last_signal_asof=None)

    px = load_paper_px(list(tw.keys()) + held + [PAPER_CASH_CODE])
    px = {c: df for c, df in px.items() if len(df)}
    data_max = max(df.index.max() for df in px.values())
    # 只按沪深300正式日线收盘日历结算与估值，避免盘中未收盘的部分K线被当成收盘净值
    hs_days = pd.to_datetime(pd.read_csv(INDEX_CSV, usecols=["date"])["date"].astype(str), errors="coerce").dropna()
    if len(hs_days):
        data_max = min(data_max, hs_days.max())

    # 1. 结算已到执行窗口且开盘价已入库的挂起订单（节假日自动顺延至下一交易日）
    pdg = st.get("pending")
    if pdg:
        ed_req = pd.Timestamp(pdg["exec_date"])
        need_c = list(set(list(pdg["target"].keys()) + list(st["positions"].keys())))
        avail = None
        ok = True
        for c in need_c:
            if c not in px:
                ok = False
                break
            ds = px[c].index[(px[c].index >= ed_req) & (px[c].index <= data_max)]
            if len(ds) == 0:
                ok = False
                break
            d0 = ds[0]
            avail = d0 if avail is None else max(avail, d0)
        if ok and avail is not None and avail <= data_max:
            ed = avail
            nav_open = st["cash"] + sum(sh * float(px[c].loc[ed, "open"]) for c, sh in st["positions"].items() if c in px)
            # 先卖出超配部分（含清仓）
            for c in list(st["positions"].keys()):
                if c not in px or ed not in px[c].index:
                    continue
                p = float(px[c].loc[ed, "open"])
                sh_now = st["positions"][c]
                cur_val = sh_now * p
                tgt_val = pdg["target"].get(c, 0.0) * nav_open
                if tgt_val == 0 or cur_val - tgt_val > max(500.0, 0.003 * nav_open):
                    sh_sell = sh_now if tgt_val == 0 else min(sh_now, int((cur_val - tgt_val) / (p * (1 - COST))))
                    if sh_sell > 0:
                        st["cash"] += sh_sell * p * (1 - COST)
                        left = sh_now - sh_sell
                        if left > 0:
                            st["positions"][c] = left
                        else:
                            st["positions"].pop(c, None)
                        st["trades"].append(dict(d=str(ed.date()), side="卖出", code=c,
                                                 name=code2name.get(c, c), px=round(p, 3), shares=int(sh_sell)))
            nav_open = st["cash"] + sum(sh * float(px[c].loc[ed, "open"]) for c, sh in st["positions"].items() if c in px)
            for code, wgt in sorted(pdg["target"].items(), key=lambda kv: -kv[1]):
                if code not in px or ed not in px[code].index:
                    continue
                p = float(px[code].loc[ed, "open"])
                cur_val = st["positions"].get(code, 0) * p
                buy_val = wgt * nav_open - cur_val
                if buy_val > 1.0:
                    sh = int(min(buy_val / (p * (1 + COST)), st["cash"] / (p * (1 + COST))))
                    if sh > 0:
                        st["cash"] -= sh * p * (1 + COST)
                        st["positions"][code] = st["positions"].get(code, 0) + sh
                        st["trades"].append(dict(d=str(ed.date()), side="买入", code=code,
                                                 name=code2name.get(code, code), px=round(p, 3), shares=int(sh)))
            st["pending"] = None

    # 2. 逐交易日估值（闲置现金按短融ETF日收益计息）
    cash_ret = px[PAPER_CASH_CODE]["close"].pct_change() if PAPER_CASH_CODE in px else None
    trade_days = px[PAPER_CASH_CODE].index if PAPER_CASH_CODE in px else pd.DatetimeIndex(sorted(set().union(*[set(df.index) for df in px.values()])))
    start = pd.Timestamp(st["inception"])
    done = {r["d"] for r in st["nav"]}
    for d in trade_days:
        if d < start or d > data_max:
            continue
        ds = str(d.date())
        if ds in done:
            continue
        if cash_ret is not None and d in cash_ret.index and pd.notna(cash_ret.loc[d]):
            st["cash"] *= (1 + float(cash_ret.loc[d]))
        v = st["cash"] + sum(sh * float(px[c]["close"].asof(d)) for c, sh in st["positions"].items() if c in px)
        st["nav"].append(dict(d=ds, nav=round(v / PAPER_INIT_CAP, 4)))
    st["nav"] = sorted(st["nav"], key=lambda r: r["d"])

    last_d = trade_days[trade_days <= data_max][-1]
    # 3. 严格周频纪律：只在「新的周五信号日期」出现时挂下一交易日开盘单；
    # 不因盘中改规则/模型升级做周中纠偏调仓，未成交的旧挂单也不随意改写目标。
    cur_sig = (st.get("last_signal_asof") or "")
    if signal_date > cur_sig:
        cur_close_val = {c: sh * float(px[c]["close"].asof(last_d)) for c, sh in st["positions"].items() if c in px}
        tot_close = st["cash"] + sum(cur_close_val.values())
        tw_diff_ok = all(abs(cur_close_val.get(c, 0.0) / tot_close - tw.get(c, 0.0)) <= 0.02 for c in set(list(cur_close_val.keys()) + list(tw.keys()))) if tot_close > 0 else False
        if not tw_diff_ok:
            today = pd.Timestamp.today().normalize()
            d0 = max(today, pd.Timestamp(signal_date))
            ed = d0 + pd.Timedelta(days=1)
            while ed.weekday() >= 5:
                ed += pd.Timedelta(days=1)
            cash_pct = max(0.0, 1.0 - sum(tw.values())) * 100
            note_parts = ["%s %.0f%%" % (code2name[c], w * 100) for c, w in sorted(tw.items(), key=lambda kv: -kv[1])]
            if cash_pct > 0.5:
                note_parts.append("短融现金 %.0f%%" % cash_pct)
            st["pending"] = dict(signal_date=signal_date, exec_date=str(ed.date()), target=tw,
                                 note="调仓至 " + " + ".join(note_parts))
        else:
            st["pending"] = None
        st["last_signal_asof"] = signal_date
    elif not st.get("last_signal_asof"):
        st["last_signal_asof"] = signal_date

    tmp = state_fp + ".tmp"
    json.dump(st, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(tmp, state_fp)

    nav_hist = st["nav"]
    cur_nav = nav_hist[-1]["nav"] if nav_hist else 1.0
    today_s = pd.Timestamp.today().strftime("%Y-%m-%d")
    use_manual_px = bool(st.get("manual_px_day") == today_s and str(last_d.date()) < today_s and st.get("manual_px"))
    pos_view = []
    vals = {}
    for c, sh in st["positions"].items():
        if use_manual_px:
            vals[c] = sh * float(st["manual_px"].get(c, 0.0))
        elif c in px:
            vals[c] = sh * float(px[c]["close"].asof(last_d))
    tot_now = st["cash"] + sum(vals.values())
    for c, val_c in vals.items():
        pos_view.append(dict(name=code2name.get(c, c), code=c, w=round(val_c / tot_now * 100, 1) if tot_now > 0 else 0.0, val=round(val_c)))
    pos_view.sort(key=lambda r: -r["w"])
    nav_out = round(tot_now / PAPER_INIT_CAP, 4) if use_manual_px else cur_nav
    hist_out = list(nav_hist[-520:])
    if use_manual_px:
        if hist_out and hist_out[-1]["d"] == today_s:
            hist_out[-1] = dict(d=today_s, nav=nav_out)
        else:
            hist_out.append(dict(d=today_s, nav=nav_out))
    return dict(
        inception=st["inception"], init_cap=PAPER_INIT_CAP, cash=round(st["cash"]), nav=nav_out,
        history=hist_out, positions=pos_view, pending=st.get("pending"),
        trades=st["trades"][-20:], signal_asof=st.get("last_signal_asof"), asof=str(last_d.date()),
        method="虚拟本金 100 万，每周五收盘评估信号，如需调仓在下一交易日（通常周一，节假日顺延）9:25 开盘价卖出、9:30 开盘买入（均按当日开盘价成交），单边万五已扣；非信号周不做周中自动调仓。余仓在 10 年国债ETF（511260）高于 60 日均线时持有国债ETF份额，低于均线时以现金按短融ETF（511360）日收益计息，逐交易日收盘估值。",
    )


def main():
    from sector_clean_data import load_clean_inputs, ORIG_MAP
    d = load_clean_inputs(update=True)
    cal = d["cal"]
    sub_cal = cal[cal >= "2017-01-06"]
    _wk = pd.Series(sub_cal, index=sub_cal).resample("W-FRI").last().dropna()
    fri = [pd.Timestamp(v) for k, v in _wk.items() if k <= sub_cal[-1]]
    fri_set = set(fri)
    COST = 0.0005

    # 第一层：20 个 A 股主题市值加权收益排名（纯 A 股，不含「其他」杂项桶与任何港股资产）
    th = pd.read_parquet(os.path.join(CACHE_DIR, "theme_daily.parquet"))
    th["date"] = pd.to_datetime(th["date"])
    ret_t_all = th.pivot(index="date", columns="theme", values="ret_mv").reindex(cal).fillna(0.0)
    theme_pool = sorted(t for t in ret_t_all.columns if t != "其他" and any(ORIG_MAP.get(g) == t for g in ORIG_MAP))
    theme_pool = sorted(set(theme_pool))
    ret_t0 = ret_t_all[theme_pool]
    amt_t = th.pivot(index="date", columns="theme", values="amount").reindex(cal).fillna(0.0)[theme_pool]
    rel_all = (1 + ret_t0.loc[cal]).cumprod().div(d["hs_ser"], axis=0)
    sig_t = (W_LONG * (rel_all / rel_all.shift(120) - 1).rank(axis=1, pct=True)
             + W_SHORT * (rel_all / rel_all.shift(20) - 1).rank(axis=1, pct=True)) * 100

    from sector_clean_data import HK_GROUPS, HK_TRACK_GROUP, load_fed_signal
    a_tracks = sorted(t for t in d["tracks"] if d["mkt_of"][t] == "A股")
    hk_tracks = sorted(t for t in d["tracks"] if d["mkt_of"][t] == "港股")
    all_tracks = a_tracks + hk_tracks
    hyb_ret, hyb_gap, cash_r, fast = d["hyb_ret"], d["hyb_gap"], d["cash_r"], d["fast"]
    short_etf, etf_of = d["short_etf"], d["etf_of"]

    rel_sub_a = d["piv_sig"][a_tracks].div(d["hs_ser"], axis=0)
    sig_sub = (W_LONG * (rel_sub_a / rel_sub_a.shift(120) - 1).rank(axis=1, pct=True)
               + W_SHORT * (rel_sub_a / rel_sub_a.shift(20) - 1).rank(axis=1, pct=True)) * 100

    # 港股 3 主题组与 6 赛道得分：映射到 A 股同口径分位标尺，A 股自身分数不受任何扰动
    hk_grp_ret = pd.DataFrame({g: d["sig_ret"][gs].loc[cal].mean(axis=1) for g, gs in HK_GROUPS.items()}, index=cal)
    rel_hk_g = (1 + hk_grp_ret).cumprod().div(d["hs_ser"], axis=0)
    rs120_a_t, rs20_a_t = rel_all / rel_all.shift(120) - 1, rel_all / rel_all.shift(20) - 1
    rs120_hg, rs20_hg = rel_hk_g / rel_hk_g.shift(120) - 1, rel_hk_g / rel_hk_g.shift(20) - 1
    sig_hk_group = pd.DataFrame({g: (W_LONG * _emp_pct(rs120_hg[g], rs120_a_t) + W_SHORT * _emp_pct(rs20_hg[g], rs20_a_t)) * 100
                                 for g in HK_GROUPS}, index=cal)
    rs120_a_s, rs20_a_s = rel_sub_a / rel_sub_a.shift(120) - 1, rel_sub_a / rel_sub_a.shift(20) - 1
    rel_sub_hk = d["piv_sig"][hk_tracks].div(d["hs_ser"], axis=0)
    rs120_hk, rs20_hk = rel_sub_hk / rel_sub_hk.shift(120) - 1, rel_sub_hk / rel_sub_hk.shift(20) - 1
    sig_hk_track_raw = pd.DataFrame({t: (W_LONG * _emp_pct(rs120_hk[t], rs120_a_s) + W_SHORT * _emp_pct(rs20_hk[t], rs20_a_s)) * 100
                                     for t in hk_tracks}, index=cal)

    # S1 美联储点阵宽松信号（PIT 会议日+1自然日 ffill）+ 对应 ETF 上市满 60 交易日才可入选
    fed = load_fed_signal(cal)
    s1_daily = fed["s1_daily"] if fed is not None else pd.Series(False, index=cal)
    trk_ok = pd.DataFrame(False, index=cal, columns=hk_tracks)
    mdf_idx = d["mdf"].set_index("track")
    for t in hk_tracks:
        ld = pd.to_datetime(str(mdf_idx.loc[t, "list_date"]))
        pos = cal.searchsorted(ld)
        t_start = cal[min(pos + 60, len(cal) - 1)]  # pos 为日频交易日索引：上市满 60 个交易日才可入选
        trk_ok[t] = s1_daily & (cal >= t_start)
    sig_hk_track = sig_hk_track_raw.where(trk_ok)
    rs120_t_disp = pd.concat([rs120_a_t, rs120_hg], axis=1) * 100
    rs20_t_disp = pd.concat([rs20_a_t, rs20_hg], axis=1) * 100

    from sector_clean_data import load_bond_series
    bond_ret, bond_gap, bond_close = load_bond_series(cal)
    bond_ma_ok = (bond_close.ffill() > bond_close.ffill().rolling(BOND_MA_N).mean()).fillna(False)
    bond_ret = bond_ret.fillna(0.0)
    bond_gap = bond_gap.fillna(0.0)

    # 本策略：两层 60/40 + 3 分换主线缓冲 + 进攻型三级闸门（半仓 0.5、清仓线 F<-0.65）+ 余仓 10 年国债 MA60 过滤
    w_cur, pend_w, cur_theme = {}, None, None
    r_list, turn_list, w_hist = [], [], []
    switches = []
    last_snap = None
    for dt in sub_cal:
        if pend_w is not None:
            turn = sum(abs(pend_w.get(g, 0) - w_cur.get(g, 0)) for g in set(pend_w) | set(w_cur)) / 2.0
            old_on = sum(wt * (float(bond_gap.loc[dt]) if g == "_BOND_" else 0.0 if g == "_CASH_" else float(hyb_gap.loc[dt, g])) for g, wt in w_cur.items())
            new_in = 0.0
            for g, wt in pend_w.items():
                if g == "_BOND_":
                    r_g, gp = float(bond_ret.loc[dt]), float(bond_gap.loc[dt])
                    new_in += wt * ((1 + r_g) / (1 + gp) - 1.0)
                elif g == "_CASH_":
                    continue
                else:
                    r_g, gp = float(hyb_ret.loc[dt, g]), float(hyb_gap.loc[dt, g])
                    new_in += wt * ((1 + r_g) / (1 + gp) - 1.0)
            rp = old_on + new_in + pend_w.get("_CASH_", 0.0) * float(cash_r.loc[dt]) - turn * COST * 2
            w_cur = pend_w
            pend_w = None
            turn_list.append(turn)
        else:
            rp = 0.0
            for g, wt in w_cur.items():
                r_g = float(bond_ret.loc[dt]) if g == "_BOND_" else float(cash_r.loc[dt]) if g == "_CASH_" else float(hyb_ret.loc[dt, g])
                rp += wt * r_g
        r_list.append(rp)
        w_hist.append({g: wt for g, wt in w_cur.items() if g not in ("_BOND_", "_CASH_")})

        if dt in fri_set:
            row_t = sig_t.loc[dt].copy()
            for g, gs in HK_GROUPS.items():
                if all(bool(trk_ok.loc[dt, t]) for t in gs):
                    row_t[g] = float(sig_hk_group.loc[dt, g])
            row_t = row_t.dropna()
            if len(row_t) == 0:
                pend_w = dict(w_cur)
                continue
            mx_t = float(row_t.max())
            tied_t = [t for t, v in row_t.items() if mx_t - float(v) <= 1e-6]
            if len(tied_t) == 1:
                raw_top1 = tied_t[0]
            else:
                raw_top1 = sorted(tied_t, key=lambda t: (-round(float(rs20_t_disp.loc[dt, t]), 8), -round(float(rs120_t_disp.loc[dt, t]), 8), t))[0]
            mt = raw_top1
            buffered = False
            if cur_theme in row_t.index and float(row_t[raw_top1] - row_t[cur_theme]) <= MAIN_BUF:
                mt = cur_theme
                buffered = True
            is_hk_theme = mt in HK_GROUPS
            if is_hk_theme:
                cand = [t for t in HK_GROUPS[mt] if bool(trk_ok.loc[dt, t])]
                row_s = sig_hk_track.loc[dt, cand].dropna()
            else:
                cand = [g for g in a_tracks if ORIG_MAP.get(g) == mt]
                row_s = sig_sub.loc[dt, cand].dropna()
            cur_theme = mt
            if len(row_s) == 0:
                pend_w = dict(w_cur)
                continue
            s = row_s.sort_values(ascending=False).head(2)
            w_base = {g: float(wt) for g, wt in zip(s.index, SUB_WEIGHTS)}
            f_val = float(fast.loc[dt]) if pd.notna(fast.loc[dt]) else 0.0
            gm = 1.0 if f_val >= GATE_FULL_TH else (0.5 if f_val >= GATE_HALF_TH else 0.0)
            w_eq = {g: wt * gm for g, wt in w_base.items() if wt * gm > 1e-6}
            res_w = max(0.0, 1.0 - sum(w_eq.values()))
            b_ok = bool(bond_ma_ok.loc[dt])
            w_new = dict(w_eq)
            if res_w > 1e-6:
                w_new["_BOND_" if b_ok else "_CASH_"] = res_w

            turn_sig = sum(abs(w_new.get(g, 0) - w_cur.get(g, 0)) for g in set(w_new) | set(w_cur)) / 2.0
            nxt_fri = fri[fri.index(dt) + 1] if fri.index(dt) + 1 < len(fri) else None
            days = sub_cal[(sub_cal > dt) & (sub_cal <= nxt_fri)] if nxt_fri is not None else sub_cal[sub_cal > dt]
            fwd = None
            if len(days):
                dr_s = pd.Series(0.0, index=days)
                for g, wt in w_new.items():
                    if g == "_BOND_":
                        dr_s = dr_s + wt * bond_ret.loc[days]
                    elif g == "_CASH_":
                        dr_s = dr_s + wt * cash_r.loc[days]
                    else:
                        dr_s = dr_s + wt * hyb_ret.loc[days, g]
                fwd = round(float(((1 + dr_s).prod() - 1) * 100), 2)

            disp_picks = []
            for g, wt in sorted(w_new.items(), key=lambda kv: -kv[1]):
                if g == "_BOND_" or g == "_CASH_" or wt <= 1e-6:
                    continue
                disp_picks.append(dict(group=g, label=short_etf[g], weight=int(round(wt * 100)), base_weight=int(round(w_base[g] * 100)),
                                       src="ETF", code=etf_of[g], score=round(float(row_s.loc[g]), 1)))
            b_wt = w_new.get("_BOND_", 0.0)
            if b_wt > 1e-6:
                disp_picks.append(dict(group="国债", label="10年国债ETF", weight=int(round(b_wt * 100)), base_weight=0,
                                       src="国债", code="511260.SH", score=None, is_bond=True))
            cash_pct = int(round(w_new.get("_CASH_", 0.0) * 100))
            sw_row = dict(
                date=str(dt.date()), theme=mt, theme_score=round(float(row_t[mt]), 1), is_hk=bool(is_hk_theme),
                top1_theme=raw_top1, top1_score=round(float(row_t[raw_top1]), 1), buffered=bool(buffered),
                gate_mult=gm, gate_score=round(f_val, 2), cash_weight=cash_pct,
                bond_ma_ok=b_ok, picks=disp_picks, fwd_ret=fwd,
            )
            last_snap = dict(sw_row, row_t=row_t, w_base=w_base, w_eq=w_eq, w_new_full=w_new, f_val=f_val, gm=gm)
            if turn_sig > 0.005 or len(switches) == 0:
                switches.append(sw_row)
            pend_w = w_new

    r_s = pd.Series(r_list, index=sub_cal)
    strat_nav = (1 + r_s).cumprod()
    hs_nav = (d["b_nav"].reindex(sub_cal) / d["b_nav"].loc[sub_cal[0]])
    ew_nav = (1 + ret_t0.loc[sub_cal].mean(axis=1)).cumprod()

    st = perf_detail(strat_nav, r_s, sub_cal)
    yrs = (sub_cal[-1] - sub_cal[0]).days / 365.25
    st["turnover"] = round(float(np.mean(turn_list) * 52), 2)
    st["weeks"] = len(fri)

    if sub_cal[-1] <= pd.Timestamp("2026-12-23"):
        assert abs(st["cagr"] - 34.65) < 0.05 and abs(st["mdd"] - (-21.81)) < 0.05, "本策略 S1+港股 回测复现校验失败: %s" % st

    pre = r_s.loc["2017-01-01":"2021-12-31"]
    post = r_s.loc["2022-01-01":]
    pre_st = perf_detail((1 + pre).cumprod(), pre, pre.index)
    post_st = perf_detail((1 + post).cumprod(), post, post.index)

    yearly = []
    for y in range(2017, sub_cal[-1].year + 1):
        mask = sub_cal.year == y
        if not mask.any():
            continue
        row = {"year": y}
        for key, n_s in [("strat", strat_nav), ("hs300", hs_nav), ("equal20", ew_nav)]:
            prev = n_s[n_s.index < sub_cal[mask][0]]
            base = prev.iloc[-1] if len(prev) else 1.0
            row[key] = round(float(n_s.iloc[np.where(mask)[0][-1]] / base - 1) * 100, 2)
        yearly.append(row)

    w_mat = pd.DataFrame(0.0, index=sub_cal, columns=all_tracks)
    for i, dt in enumerate(sub_cal):
        for g, wt in w_hist[i].items():
            if g in w_mat.columns:
                w_mat.loc[dt, g] = wt
    contrib = []
    for g in all_tracks:
        m = w_mat[g] > 1e-6
        if m.sum() < 5:
            continue
        sub_r = hyb_ret.loc[sub_cal, g][m]
        th_name = HK_TRACK_GROUP[g] if g in HK_TRACK_GROUP else ORIG_MAP.get(g)
        contrib.append(dict(group=g, label=short_etf[g], code=etf_of[g], theme=th_name, days=int(m.sum()),
                            ret=round(float(((1 + sub_r).prod() - 1) * 100), 2),
                            win=round(float((sub_r > 0).mean() * 100), 1)))
    contrib_rows = sorted(contrib, key=lambda x: -x["ret"])

    last_d = sub_cal[-1]
    last_fri = fri[-1]
    cur_theme = last_snap["theme"]
    cur_is_hk = cur_theme in HK_GROUPS
    raw_top1 = last_snap["top1_theme"]
    f_val = last_snap["f_val"]
    gm = last_snap["gm"]
    gate_label = "满仓" if gm >= 0.99 else ("半仓" if gm >= 0.25 else "空仓")
    w_base = last_snap["w_base"]
    score_ser_sub = sig_hk_track.loc[last_fri] if cur_is_hk else sig_sub.loc[last_fri]
    all_picks = last_snap["picks"]
    eq_picks = [p for p in all_picks if not p.get("is_bond")]
    cash_w = last_snap["cash_weight"]
    bond_w = sum(p["weight"] for p in all_picks if p.get("is_bond"))
    live_map = w_hist[-1]
    target_eq_map = last_snap["w_eq"]
    live_diff = any(abs(live_map.get(g, 0.0) - target_eq_map.get(g, 0.0)) > 0.005 for g in set(live_map) | set(target_eq_map))

    cand_all = list(HK_GROUPS[cur_theme]) if cur_is_hk else [g for g in a_tracks if ORIG_MAP.get(g) == cur_theme]
    sub_rk = score_ser_sub.loc[cand_all].dropna().sort_values(ascending=False)
    sub_rank = []
    for i, (g, sc) in enumerate(sub_rk.head(6).items()):
        bw = w_base.get(g, 0.0) if i < 2 else 0.0
        sub_rank.append(dict(group=g, label=short_etf[g], code=etf_of[g], score=round(float(sc), 1),
                             rs120=round(float(d["rs120"].loc[last_fri, g]), 1),
                             rs20=round(float(d["rs20"].loc[last_fri, g]), 1),
                             base_w=int(round(bw * 100)), target_w=int(round(bw * gm * 100))))

    last_row_t = last_snap["row_t"]
    theme_top5 = [dict(theme=t, score=round(float(v), 1),
                       rs120=round(float(rs120_t_disp.loc[last_fri, t]), 1),
                       rs20=round(float(rs20_t_disp.loc[last_fri, t]), 1))
                  for t, v in last_row_t.sort_values(ascending=False).head(5).items()]
    theme_rank = int(1 + (last_row_t > last_row_t[cur_theme] + 1e-9).sum())
    theme_gap = round(max(0.0, float(last_row_t[raw_top1] - last_row_t[cur_theme])), 1)
    others_max = float(max(v for k, v in last_row_t.items() if k != cur_theme)) if len(last_row_t) > 1 else float(last_row_t[cur_theme])
    chase_gap = round(max(0.0, others_max - float(last_row_t[cur_theme])), 1)

    tot_amt = amt_t.sum(axis=1).replace(0, np.nan)
    sh20 = amt_t.div(tot_amt, axis=0).rolling(20, min_periods=10).mean()
    crowd = float((sh20.iloc[-750:] <= sh20.iloc[-1]).mean().loc[cur_theme] * 100) if cur_theme in sh20.columns else 0.0

    next_fri = last_fri + pd.Timedelta(days=7)
    paper = run_sector_paper(all_picks, str(last_fri.date()))

    from sector_qdii_c import build_qdii_c_branch
    c_branch = build_qdii_c_branch(dict(
        d=d, cal=cal, sub_cal=sub_cal, fri_set=fri_set, sig_t=sig_t, sig_sub=sig_sub, a_tracks=a_tracks,
        trk_ok=trk_ok, sig_hk_group=sig_hk_group, sig_hk_track=sig_hk_track, rs20_t_disp=rs20_t_disp,
        rs120_t_disp=rs120_t_disp, hyb_ret=hyb_ret, hyb_gap=hyb_gap, cash_r=cash_r, fast=fast,
        bond_ret=bond_ret, bond_gap=bond_gap, bond_ma_ok=bond_ma_ok, short_etf=short_etf, etf_of=etf_of,
        base_r_s=r_s, perf_detail=perf_detail,
    ))
    c_state_fp = os.path.join(APP_DATA, "sector_strat_c_state.json")
    main_inception = (json.load(open(STATE_FP, encoding="utf-8")).get("inception") if os.path.exists(STATE_FP) else None) or str(sub_cal[0].date())
    cur_c_inception = json.load(open(c_state_fp, encoding="utf-8")).get("inception") if os.path.exists(c_state_fp) else None
    if cur_c_inception != main_inception:
        init_c_paper_state_replay(c_state_fp, c_branch["picks_seq"], main_inception, c_branch["signal_date"])
    c_branch.pop("picks_seq", None)
    c_branch["paper"] = run_sector_paper(
        c_branch["current"]["all_picks"], c_branch["signal_date"],
        state_fp=c_state_fp,
        paper_version="v1_qdii_c", extra_names=c_branch["code_names"],
    )

    stats_tbl = [dict(name="本策略", **st)]
    for name, n_s in [("20主题等权", ew_nav), ("沪深300", hs_nav)]:
        rr = n_s.pct_change(fill_method=None).fillna(0).iloc[1:]
        stats_tbl.append(dict(name=name, **perf_detail(n_s / n_s.iloc[0], rr, sub_cal)))
    bt = {"strat": [round(float(x - 1), 4) for x in strat_nav],
          "hs300": [round(float(x - 1), 4) for x in hs_nav],
          "equal20": [round(float(x - 1), 4) for x in ew_nav]}

    act_map = {"hike": "加息", "hike_fixed": "加息", "cut": "降息", "cut_fixed": "降息", "hold": "维持利率", "sep_only": "点阵图更新"}
    last_ev = fed["ev"].iloc[-1] if fed is not None else None
    hk_gate = dict(
        s1_on=bool(s1_daily.loc[:last_d].iloc[-1]),
        cut_y1_bp=round(float(last_ev["cut_y1_bp"]), 1) if last_ev is not None and pd.notna(last_ev["cut_y1_bp"]) else None,
        meeting_date=str(last_ev.name.date()) if last_ev is not None else "",
        meeting_action=act_map.get(str(last_ev["action"]), str(last_ev["action"])) if last_ev is not None else "",
    )

    method = (
        "第一层（定主线）：20 个 A 股大主题（市值加权）进攻得分 = 80% × 120 日相对沪深300超额收益分位 + 20% × 20 日相对超额收益分位。"
        "当美联储点阵宽松信号开启时（点阵图隐含明年末降息 ≥50bp 且议息声明非强鹰，会议结果自次一日起生效），6 个港股细分主题组（科技、医药、消费、汽车、红利、金融，共 12 条港股通细分赛道与固定港股通 ETF）按同一得分标尺加入主线竞争；"
        "信号关闭或对应 ETF 上市未满约 60 个交易日时，港股组不参与竞争。若最高得分出现精确并列，选近 20 日相对沪深300超额收益更高者。仅当第 1 名领先当前主线超过 3 分才切换主线（缓冲防抖）；若宽松信号关闭导致当前持有的港股主线失去资格，下一信号周直接切回 A 股第 1 名。"
        "第二层（选工具）：在主线内按对应全收益指数计算进攻得分（港股组内赛道映射到 A 股赛道同一分位标尺），选前 2 个赛道配置基准权重 60% / 40%（只有 1 个赛道时配 60%），实盘标的固定为该赛道指定 ETF。"
        "信号始终用全收益指数计算；收益在 ETF 上市后取固定 ETF 的复权日收益（close/pre_close，含分红除权），上市前用同一全收益指数收益补齐（港股标的仅在 ETF 上市满 60 日后可入选，回测持仓无上市前指数成交）。"
        "仓位闸门（进攻型三级）：沪深300 六维快频分 F ≥ −0.15 满仓，−0.65 ≤ F < −0.15 半仓（×0.5），F < −0.65 清仓（A 股与港股主线统一适用）。"
        "闲置余仓管理（国债趋势过滤）：未被权益占用的余仓，在 10 年国债ETF（511260）收盘价高于其 60 日均线时配置 10 年国债ETF，低于或等于 60 日均线（或上市未满 60 个交易日）时退回短融（511360 日收益计息）；国债持仓买卖同样按换手率扣单边万五费用。"
        "每周五收盘评估信号；如需调仓，在下一交易日（通常为周一，节假日顺延）9:25 以开盘价（集合竞价价）卖出旧标的、9:30 开盘买入新标的（回测与实盘均按当日开盘价成交），单边万五按换手双边扣除。历史业绩不代表未来表现。"
    )
    payload = dict(
        asof=str(last_d.date()), start=str(sub_cal[0].date()), end=str(sub_cal[-1].date()),
        next_rebalance=str(next_fri.date()), eval_date=str(last_fri.date()),
        metrics=st, subperiod=dict(pre=dict(label="2017–2021", **pre_st), post=dict(label="2022 至今", **post_st)),
        dates=[str(d.date()) for d in sub_cal], backtest=bt, stats_table=stats_tbl,
        yearly=yearly, switches=switches[-16:], contrib=contrib_rows, hk_gate=hk_gate,
        current=dict(theme=cur_theme, is_hk=bool(cur_is_hk), theme_score=round(float(last_row_t[cur_theme]), 1),
                     theme_rank=theme_rank, top1_theme=raw_top1, top1_score=round(float(last_snap["top1_score"]), 1),
                     theme_gap=theme_gap, chase_gap=chase_gap, buf_threshold=int(MAIN_BUF), buffered=bool(last_snap["buffered"]),
                     gate_score=round(float(f_val), 2), gate_mult=gm, gate_label=gate_label,
                     theme_rs120=round(float(rs120_t_disp.loc[last_fri, cur_theme]), 1),
                     theme_rs20=round(float(rs20_t_disp.loc[last_fri, cur_theme]), 1),
                     theme_crowd=round(crowd, 1), picks=eq_picks, all_picks=all_picks, cash_weight=cash_w, bond_weight=bond_w,
                     bond_ma_ok=bool(last_snap["bond_ma_ok"]), live_diff=bool(live_diff),
                     sub_rank=sub_rank, theme_top5=theme_top5),
        paper=paper, c_branch=c_branch,
        method=method,
    )
    from encrypt_sector_data import save_sector_outputs
    _out_sz = save_sector_outputs(payload)
    ptxt = " + ".join("%s %d%%" % (p["label"], p["weight"]) for p in all_picks) + (" + 短融现金 %d%%" % cash_w if cash_w > 0 else "")
    cbm = c_branch["m2021"]
    print("方案C分支（%s 起）：年化 %+.2f%%（同期本策略 %+.2f%%）｜ 回撤 %.2f%%（同期 %.2f%%）｜ 实盘净值 %.4f 持仓 %d 项" % (
        c_branch["branch_start"], cbm["c"]["cagr"], cbm["base"]["cagr"], cbm["c"]["mdd"], cbm["base"]["mdd"],
        c_branch["paper"]["nav"], len(c_branch["paper"]["positions"])))
    print("本策略（板块轮动）→ %s（%.1f KB）｜ 年化 %+.2f%% ｜ 回撤 %.2f%% ｜ 夏普 %.2f ｜ 卡玛 %.2f ｜ 换手 %.2f ｜ 当前主线：%s（%s，F=%.2f）→ %s" % (
        OUT, _out_sz / 1024, st["cagr"], st["mdd"], st["sharpe"], st["calmar"], st["turnover"], cur_theme, gate_label, f_val, ptxt))


if __name__ == "__main__":
    main()
