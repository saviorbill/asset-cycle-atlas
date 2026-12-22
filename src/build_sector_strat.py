# -*- coding: utf-8 -*-
"""A股板块两层进攻轮动策略 → web/sector_strat.js

第一层（定主线）：20 大主题（市值加权）进攻得分 = 80% × 120日相对沪深300超额分位 + 20% × 20日相对超额分位，只选第 1 名主线。
第二层（选细分）：在主线内部，按同一进攻得分选前 2 个细分板块，权重 60% / 40%（不足 2 个细分时余仓留现金）。
数据口径：细分 ETF 上市满 120 个交易日且近 20 日日均成交额 ≥ 0.05 亿元前，使用全 A 面板聚合的市值加权细分行业指数；
         满足条件后切换为真实 ETF 复权日收益（close / pre_close - 1，含分红除权）。
调仓执行：每周五收盘评估，周五收盘价成交（尾盘竞价可执行），单边万五按换手双边扣除。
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
from config import INDEX_CSV, CACHE_DIR, APP_DATA, PANEL_PARQUET, STOCK_BASIC_CSV, ETF_DAILY_CSV, ETF_BASIC_CSV  # noqa: E402
from theme_map import THEME_MAP  # noqa: E402

OUT = os.path.join(ROOT, "web", "sector_strat.js")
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


PAPER_INIT_CAP = 1_000_000.0
PAPER_CASH_CODE = "511360.SH"
PAPER_PX_CACHE = os.path.join(CACHE_DIR, "paper_etf_daily.parquet")


def _fetch_em_etf(code, beg_ymd):
    """东财公开接口补齐 ETF 不复权日线（Tushare 过期时保证模拟盘能取到最新价）。"""
    import urllib.request
    secid = ("1." if code.endswith(".SH") else "0.") + code.split(".")[0]
    url = ("https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=%s"
           "&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57"
           "&klt=101&fqt=0&beg=%s&end=20500101" % (secid, beg_ymd))
    import time
    d = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"})
            with urllib.request.urlopen(req, timeout=10) as r:
                d = json.loads(r.read().decode())
            break
        except Exception:
            if attempt == 2:
                raise
            time.sleep(1.2 * (attempt + 1))
    d = d or {}
    rows = []
    for line in (d.get("data") or {}).get("klines", []):
        p = line.split(",")
        rows.append(dict(ts_code=code, date=pd.Timestamp(p[0]), open=float(p[1]), close=float(p[2])))
    return pd.DataFrame(rows)


def load_paper_px(codes):
    need = sorted(set(codes) | {PAPER_CASH_CODE})
    base = pd.read_csv(ETF_DAILY_CSV, usecols=["ts_code", "trade_date", "open", "close"])
    base = base[base["ts_code"].isin(need)].copy()
    base["date"] = pd.to_datetime(base["trade_date"].astype(str))
    frames = [base[["ts_code", "date", "open", "close"]]]
    today = pd.Timestamp.today().normalize()
    for c in need:
        sub = base[base["ts_code"] == c]
        last_d = sub["date"].max() if len(sub) else pd.Timestamp("2020-01-01")
        if last_d < today - pd.Timedelta(days=1):
            try:
                em = _fetch_em_etf(c, (last_d + pd.Timedelta(days=1)).strftime("%Y%m%d"))
                if len(em):
                    frames.append(em)
            except Exception as e:
                print("  [模拟盘] 东财补价 %s 失败：%s" % (c, e))
    df = pd.concat(frames, ignore_index=True).drop_duplicates(["ts_code", "date"], keep="last").sort_values(["ts_code", "date"])
    df.to_parquet(PAPER_PX_CACHE, index=False)
    return {c: g.set_index("date").sort_index() for c, g in df.groupby("ts_code")}


def run_sector_paper(picks, signal_date):
    """板块策略正式模拟盘：虚拟本金 100 万，周五信号 → 下周一开盘整手成交，余款按短融ETF计息，逐日估值。"""
    tw = {p["code"]: p["weight"] / 100.0 for p in picks}
    code2name = {p["code"]: p["label"] for p in picks}
    code2name[PAPER_CASH_CODE] = "短融ETF"
    # 旧持仓（以及待卖出的代码）也要取价，否则换仓日旧持仓缺价会在逐日估值里 KeyError
    held = []
    if os.path.exists(STATE_FP):
        try:
            _st0 = json.load(open(STATE_FP, encoding="utf-8"))
            if _st0.get("version") == "v3_paper":
                held = list((_st0.get("positions") or {}).keys())
                held += [x["code"] for x in ((_st0.get("pending") or {}).get("sell") or [])]
        except Exception:
            held = []
    px = load_paper_px(list(tw.keys()) + held)
    data_max = max(df.index.max() for df in px.values())

    if os.path.exists(STATE_FP):
        st = json.load(open(STATE_FP, encoding="utf-8"))
    else:
        st = {}
    if st.get("version") != "v3_paper":
        today_s = pd.Timestamp.today().strftime("%Y-%m-%d")
        st = dict(version="v3_paper", inception=today_s, cash=PAPER_INIT_CAP, positions={},
                  pending=None, nav=[dict(d=today_s, nav=1.0)], trades=[], last_signal_asof=None)

    # 1. 结算已到执行日且开盘价已入库的挂起订单
    pdg = st.get("pending")
    if pdg:
        ed = pd.Timestamp(pdg["exec_date"])
        ok = all(ed in px[c].index for c in list(pdg["target"].keys()) + [x["code"] for x in pdg.get("sell", [])])
        if ok and ed <= data_max:
            for leg in pdg.get("sell", []):
                p = float(px[leg["code"]].loc[ed, "open"])
                st["cash"] += leg["shares"] * p * (1 - COST)
                st["positions"].pop(leg["code"], None)
                st["trades"].append(dict(d=str(ed.date()), side="卖出", code=leg["code"],
                                         name=code2name.get(leg["code"], leg["code"]), px=round(p, 3), shares=int(leg["shares"])))
            nav_now = st["cash"] + sum(sh * float(px[c].loc[ed, "open"]) for c, sh in st["positions"].items())
            for code, wgt in pdg["target"].items():
                p = float(px[code].loc[ed, "open"])
                buy_val = wgt * nav_now - st["positions"].get(code, 0) * p
                if buy_val > 1:
                    sh = int(buy_val / (p * (1 + COST)))
                    if sh > 0:
                        st["cash"] -= sh * p * (1 + COST)
                        st["positions"][code] = st["positions"].get(code, 0) + sh
                        st["trades"].append(dict(d=str(ed.date()), side="买入", code=code,
                                                 name=code2name.get(code, code), px=round(p, 3), shares=int(sh)))
            if not st.get("inception"):
                st["inception"] = str(ed.date())
            st["pending"] = None

    # 2. 逐日估值（含现金短融计息）
    cash_ret = px[PAPER_CASH_CODE]["close"].pct_change() if PAPER_CASH_CODE in px else None
    start = pd.Timestamp(st["inception"])
    done = {r["d"] for r in st["nav"]}
    for d in pd.date_range(start, data_max, freq="B"):
        ds = str(d.date())
        if ds in done:
            continue
        if cash_ret is not None:
            st["cash"] *= (1 + float(cash_ret.asof(d) or 0.0))
        v = st["cash"] + sum(sh * float(px[c]["close"].asof(d)) for c, sh in st["positions"].items())
        st["nav"].append(dict(d=ds, nav=round(v / PAPER_INIT_CAP, 4)))

    # 3. 最新周度信号 → 挂下周一开盘单（忽略比上次信号更旧的日期；未成交挂单在目标代码变化时同步刷新）
    cur_codes, tgt_codes = set(st["positions"].keys()), set(tw.keys())
    if signal_date > (st.get("last_signal_asof") or "") or (st.get("pending") is not None and cur_codes != tgt_codes):
        if not st.get("last_signal_asof") and signal_date < pd.Timestamp.today().strftime("%Y-%m-%d"):
            signal_date = pd.Timestamp.today().strftime("%Y-%m-%d")
        d0 = pd.Timestamp(signal_date)
        exec_date = str((d0 + pd.Timedelta(days=(7 - d0.weekday()) % 7 or 7)).date())
        if cur_codes != tgt_codes or (not cur_codes and tw):
            sell = [dict(code=c, shares=sh) for c, sh in st["positions"].items() if c not in tgt_codes]
            st["pending"] = dict(signal_date=signal_date, exec_date=exec_date, target=tw, sell=sell,
                                 note="调仓至 " + " + ".join("%s %.0f%%" % (code2name[c], w * 100) for c, w in tw.items()))
        st["last_signal_asof"] = signal_date

    json.dump(st, open(STATE_FP, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    nav_hist = st["nav"]
    cur_nav = nav_hist[-1]["nav"] if nav_hist else 1.0
    last_d = pd.Timestamp(nav_hist[-1]["d"]) if nav_hist else data_max
    tot = cur_nav * PAPER_INIT_CAP
    pos_view = [dict(name=code2name.get(c, c), code=c,
                     w=round(sh * float(px[c]["close"].asof(last_d)) / tot * 100, 1),
                     val=round(sh * float(px[c]["close"].asof(last_d)))) for c, sh in st["positions"].items()]
    return dict(
        inception=st["inception"], init_cap=PAPER_INIT_CAP, cash=round(st["cash"]), nav=cur_nav,
        history=nav_hist[-520:], positions=pos_view, pending=st.get("pending"),
        trades=st["trades"][-20:], signal_asof=st.get("last_signal_asof"), asof=str(last_d.date()),
        method="虚拟本金 100 万，周五收盘出信号、下周一开盘价整手成交，双边万五已扣；余款按短融ETF(511360)日收益计息，逐日收盘估值。",
    )


def main():
    cal, ret_t, amt_t, hyb_ret, is_etf, etf_c, sig_t, sig_g, rel_t, rel_g, b_nav = load_inputs()
    sub_cal = cal[cal >= "2017-01-06"]
    # 周频评估日 = 每个完整交易周的最后交易日；未走完的本周不当作周五（避免周中拿最新一天当评估日）
    _wk = pd.Series(sub_cal, index=sub_cal).resample("W-FRI").last().dropna()
    fri = [v for k, v in _wk.items() if k <= sub_cal[-1]]
    fri_set = set(fri)

    # 两层策略（周频评估） + 原20主题Top1双周对照
    w_cur = {}
    r_list, turn_list = [], []
    r_bi = []
    w_bi = 0.0
    cur_bi = None
    switches = []
    for dt in sub_cal:
        r_p = sum(wt * float(hyb_ret.loc[dt, g]) for g, wt in w_cur.items()) if w_cur else 0.0
        if dt in fri_set:
            mt = sig_t.loc[dt].dropna().idxmax()
            cand = [g for g, th_name in SUB_TO_THEME.items() if th_name == mt]
            s = sig_g.loc[dt, cand].dropna().nlargest(2)
            w_new = {g: float(wt) for g, wt in zip(s.index, SUB_WEIGHTS)}
            turn = sum(abs(w_new.get(g, 0) - w_cur.get(g, 0)) for g in set(w_new) | set(w_cur)) / 2.0
            if turn > 0.005:
                r_p -= turn * COST * 2
                nxt = fri[fri.index(dt) + 1] if fri.index(dt) + 1 < len(fri) else sub_cal[-1]
                days = sub_cal[(sub_cal > dt) & (sub_cal <= nxt)]
                fwd = sum(wt * float(((1 + hyb_ret.loc[days, g]).prod() - 1) * 100) for g, wt in w_new.items())
                switches.append(dict(
                    date=str(dt.date()), theme=mt, theme_score=round(float(sig_t.loc[dt, mt]), 1),
                    picks=[dict(group=g, label=GROUP_ETF[g][0], weight=int(round(wt * 100)),
                                src="ETF" if is_etf.loc[dt, g] else "指数",
                                code=etf_c.loc[dt, g] if is_etf.loc[dt, g] else GROUP_ETF[g][1],
                                score=round(float(sig_g.loc[dt, g]), 1)) for g, wt in w_new.items()],
                    fwd_ret=round(fwd, 2) if len(days) else None,
                ))
            turn_list.append(turn)
            w_cur = w_new

        # 原 20 主题 Top1 双周对照
        r_b = float(ret_t.loc[dt, cur_bi]) if cur_bi else 0.0
        if dt in fri_set and fri.index(dt) % 2 == 0:
            mt_b = sig_t.loc[dt].dropna().idxmax()
            if mt_b != cur_bi:
                r_b -= COST * 2
                cur_bi = mt_b
        r_bi.append(r_b)
        r_list.append(r_p)

    r_s = pd.Series(r_list, index=sub_cal)
    strat_nav = (1 + r_s).cumprod()
    bi_nav = (1 + pd.Series(r_bi, index=sub_cal)).cumprod()
    hs_nav = (1 + b_nav.pct_change(fill_method=None).fillna(0).loc[sub_cal]).cumprod()
    ew_nav = (1 + ret_t.loc[sub_cal].mean(axis=1)).cumprod()
    old_top5 = load_old_curves(sub_cal)

    st = perf_detail(strat_nav, r_s, sub_cal)
    yrs = (sub_cal[-1] - sub_cal[0]).days / 365.25
    st["turnover"] = round(float(np.sum(turn_list) / yrs), 1)
    st["weeks"] = len(fri)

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
            if n_s is None:
                row[key] = None
                continue
            prev = n_s[n_s.index < sub_cal[mask][0]]
            base = prev.iloc[-1] if len(prev) else 1.0
            row[key] = round(float(n_s.iloc[np.where(mask)[0][-1]] / base - 1) * 100, 2)
        yearly.append(row)

    # 细分板块贡献（持仓期加权收益贡献）
    contrib = {}
    w_mat = pd.DataFrame(0.0, index=sub_cal, columns=hyb_ret.columns)
    cur_w = {}
    for dt in sub_cal:
        if dt in fri_set:
            mt = sig_t.loc[dt].dropna().idxmax()
            cand = [g for g, th_name in SUB_TO_THEME.items() if th_name == mt]
            s = sig_g.loc[dt, cand].dropna().nlargest(2)
            cur_w = {g: float(wt) for g, wt in zip(s.index, SUB_WEIGHTS)}
        for g, wt in cur_w.items():
            w_mat.loc[dt, g] = wt
    for g in hyb_ret.columns:
        m = w_mat[g] > 0
        if m.sum() < 5:
            continue
        sub_r = hyb_ret.loc[sub_cal, g][m]
        contrib[g] = dict(group=g, label=GROUP_ETF[g][0], code=GROUP_ETF[g][1], theme=SUB_TO_THEME[g], days=int(m.sum()),
                          ret=round(float(((1 + sub_r).prod() - 1) * 100), 2),
                          win=round(float((sub_r > 0).mean() * 100), 1))
    contrib_rows = sorted(contrib.values(), key=lambda x: -x["ret"])

    # 最新持仓与主线内细分排名
    last_d = sub_cal[-1]
    last_fri = fri[-1]
    cur_theme = sig_t.loc[last_fri].dropna().idxmax()
    cand = [g for g, th_name in SUB_TO_THEME.items() if th_name == cur_theme]
    sub_rk = sig_g.loc[last_fri, cand].dropna().sort_values(ascending=False)
    picks = []
    for i, (g, sc) in enumerate(sub_rk.head(2).items()):
        wt = int(round(SUB_WEIGHTS[i] * 100))
        etf_ok = bool(is_etf.loc[last_fri, g])
        picks.append(dict(group=g, label=GROUP_ETF[g][0], weight=wt, src="ETF" if etf_ok else "指数",
                          code=etf_c.loc[last_fri, g] if etf_ok else GROUP_ETF[g][1],
                          score=round(float(sc), 1),
                          rs120=round(float((rel_g[g] / rel_g[g].shift(120) - 1).loc[last_fri] * 100), 1),
                          rs20=round(float((rel_g[g] / rel_g[g].shift(20) - 1).loc[last_fri] * 100), 1)))
    cash_w = 100 - sum(p["weight"] for p in picks)
    sub_rank = [dict(group=g, label=GROUP_ETF[g][0], code=GROUP_ETF[g][1], score=round(float(sc), 1),
                     rs120=round(float((rel_g[g] / rel_g[g].shift(120) - 1).loc[last_fri] * 100), 1),
                     rs20=round(float((rel_g[g] / rel_g[g].shift(20) - 1).loc[last_fri] * 100), 1)) for g, sc in sub_rk.head(5).items()]
    theme_top5 = [dict(theme=t, score=round(float(v), 1),
                       rs120=round(float((rel_t[t] / rel_t[t].shift(120) - 1).loc[last_fri] * 100), 1),
                       rs20=round(float((rel_t[t] / rel_t[t].shift(20) - 1).loc[last_fri] * 100), 1))
                  for t, v in sig_t.loc[last_fri].dropna().sort_values(ascending=False).head(5).items()]

    tot_amt = amt_t.sum(axis=1).replace(0, np.nan)
    sh20 = amt_t.div(tot_amt, axis=0).rolling(20, min_periods=10).mean()
    crowd = float((sh20.iloc[-750:] <= sh20.iloc[-1]).mean().loc[cur_theme] * 100)

    next_fri = last_d + pd.Timedelta(days=(4 - last_d.weekday()) % 7 or 7)

    # 正式模拟盘（100 万本金，今日建账，下周一开盘成交）
    paper = run_sector_paper(picks, str(last_fri.date()))

    stats_tbl = [dict(name="本策略", **st)]
    for name, n_s in [("20主题等权", ew_nav), ("沪深300", hs_nav)]:
        rr = n_s.pct_change(fill_method=None).fillna(0).iloc[1:]
        stats_tbl.append(dict(name=name, **perf_detail(n_s / n_s.iloc[0], rr, sub_cal)))

    bt = {"strat": [round(float(x - 1), 4) for x in strat_nav],
          "hs300": [round(float(x - 1), 4) for x in hs_nav],
          "equal20": [round(float(x - 1), 4) for x in ew_nav]}

    payload = dict(
        asof=str(last_d.date()), start=str(sub_cal[0].date()), end=str(sub_cal[-1].date()),
        next_rebalance=str(next_fri.date()),
        metrics=st, subperiod=dict(pre=dict(label="2017–2021", **pre_st), post=dict(label="2022 至今", **post_st)),
        dates=[str(d.date()) for d in sub_cal], backtest=bt, stats_table=stats_tbl,
        yearly=yearly, switches=switches[-16:], contrib=contrib_rows,
        current=dict(theme=cur_theme, theme_score=round(float(sig_t.loc[last_fri, cur_theme]), 1),
                     theme_rs120=round(float((rel_t[cur_theme] / rel_t[cur_theme].shift(120) - 1).loc[last_fri] * 100), 1),
                     theme_rs20=round(float((rel_t[cur_theme] / rel_t[cur_theme].shift(20) - 1).loc[last_fri] * 100), 1),
                     theme_crowd=round(crowd, 1), picks=picks, cash_weight=cash_w,
                     sub_rank=sub_rank, theme_top5=theme_top5),
        paper=paper,
        method=("第一层：20 大主题（市值加权）进攻得分 = 80% × 120日相对沪深300超额分位 + 20% × 20日相对超额分位，只选第 1 名主线；"
                "第二层：在该主线内按同一得分选前 2 个细分赛道，权重 60%/40%（不足 2 个细分时余仓留现金）。"
                "细分 ETF 上市满 120 日且 20 日日均成交额 ≥0.5 亿前用市值加权细分行业指数，之后用真实 ETF 复权收益（食品饮料仅匹配不含白酒的全指食品ETF）。"
                "每周五收盘评估并成交，单边万五按换手双边扣除。历史业绩不代表未来表现。"),
    )
    js = "window.WAW = window.WAW || {};\nwindow.WAW.sector_strat=%s;\n" % json.dumps(
        payload, ensure_ascii=False, separators=(",", ":"))
    open(OUT, "w", encoding="utf-8").write(js)
    ptxt = " + ".join("%s %d%%" % (p["group"], p["weight"]) for p in picks)
    print("两层板块策略 → %s（%.1f KB）｜ 年化 %+.2f%% ｜ 回撤 %.2f%% ｜ 夏普 %.2f ｜ 卡玛 %.2f ｜ 当前：%s → %s" % (
        OUT, os.path.getsize(OUT) / 1024, st["cagr"], st["mdd"], st["sharpe"], st["calmar"], cur_theme, ptxt))


if __name__ == "__main__":
    main()
