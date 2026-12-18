# -*- coding: utf-8 -*-
"""黄金六维评分体系 V3（对齐 A 股六维框架）→ web/gold.js

维度（八份研报共识收敛，全部 FRED/本地公开数据，周频）：
- CRD 信用：美财政赤字 MA12 同比(+)、利息支出/经常收入同比(+)   —— 美元信用（浙商/申万：第一属性）
- RAT 利率：10Y 实际利率 13 周变化(−)、市场隐含宽松 −(2Y−FF)(+)、盈亏平衡通胀 13 周变化(+)  —— 机会成本
- FX  美元：广义美元指数同比(−)、避险货币（日元+瑞郎）同比走强(+)
- RSK 避险：圣路易斯金融压力(+)、VIX 水平(+)                    —— 地缘无公开周频数据，用金融压力代理
- FND 资金：国内黄金 ETF 份额 4 周/13 周变化(+)                 —— 申万"短周期资金面"；SPDR 无公开源，用 518880/518800/159934/159937 代理
- TEC 技术：13 周动量(+)、价格/52 周均线(+)、距 3 年高点(+)、13 周波动(−)

方法论与 A 股六维一致：156 周滚动分位标准化 → 方向调整 → 状态自适应权重
（黄金自身价格划分 上涨/下跌/震荡/高波动 四态，每 4 周用当时可见样本重估分状态 IC，
IC≤0.02 权重归零、样本<30 回退等权，expanding、无未来函数）→ 维度内加权 → 六维等权综合。
信号：综合分 ≥ 0 持有 518880，< 0 换短融（511360）；信号滞后 1 周、月度调仓、单边万五已扣。
另保留浙商/国盛双因子摘要（配置/交易/边际/过热）供对照。
"""
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR, APP_DATA  # noqa: E402
from metal_stage import metal_stage_series  # noqa: E402
import fred  # noqa: E402

OUT = os.path.join(ROOT, "web", "gold.js")
GOLD_ETF, CASH_ETF = "518880.SH", "511360.SH"
GOLD_ETFS = ["518880.SH", "518800.SH", "159934.SZ", "159937.SZ"]
COST = 0.0005
DIM_LABEL = {"CRD": "信用 · 美元信用/财政", "RAT": "利率 · 机会成本", "FX": "美元 · 汇率",
             "RSK": "避险 · 风险偏好", "FND": "资金 · ETF 申赎", "TEC": "技术 · 趋势"}



def _drop_today(s):
    """15:05 前丢弃当天未收盘的 bar（新浪等接口会返回盘中半成品）。"""
    import datetime as _dt
    now = _dt.datetime.now()
    if now.hour * 60 + now.minute < 15 * 60 + 5:
        return s[s.index < pd.Timestamp(now.strftime("%Y-%m-%d"))]
    return s

def to_weekly(x, wd):
    s = x[~x.index.duplicated()].sort_index()
    return s.reindex(s.index.union(wd)).ffill().reindex(wd)


def zp(s, win=156):
    """滚动分位标准化到 [-1,1]（与 A 股六维一致）。"""
    return (s.rolling(win, min_periods=52).rank(pct=True) - 0.5) * 2


def ez(s, minp=156):
    mu = s.expanding(minp).mean()
    sd = s.expanding(minp).std()
    return ((s - mu) / sd.replace(0, np.nan)).clip(-3, 3)


def fred_weekly(sid, wd, shift_w=0):
    d = fred.series(sid)
    if not d:
        return None
    s = pd.Series({pd.Timestamp(k): float(v) for k, v in d.items() if v not in (".", "")})
    s = to_weekly(pd.to_numeric(s, errors="coerce"), wd)
    return s.shift(shift_w) if shift_w else s


def etf_ret(code):
    d = pd.read_csv(os.path.join(DATA_DIR, "alt_etf_daily.csv"),
                    usecols=["ts_code", "trade_date", "pct_chg"])
    d = d[d.ts_code == code]
    d["d"] = pd.to_datetime(d["trade_date"].astype(str))
    return d.sort_values("d").drop_duplicates("d").set_index("d")["pct_chg"].astype(float) / 100


def gold_etf_share(wd):
    """国内四大黄金 ETF 份额合计（净申赎代理）。"""
    import glob
    frames = []
    for f in sorted(glob.glob(os.path.join(DATA_DIR, "ml_data", "fund_share", "*.parquet"))):
        frames.append(pd.read_parquet(f, columns=["ts_code", "trade_date", "fd_share"]))
    fs = pd.concat(frames, ignore_index=True)
    fs["trade_date"] = pd.to_datetime(fs["trade_date"].astype(str))
    sh = fs[fs.ts_code.isin(GOLD_ETFS)].groupby("trade_date")["fd_share"].sum()
    return to_weekly(sh, wd)


def perf(r):
    nav = (1 + r).cumprod()
    yrs = len(r) / 52.0
    return dict(cagr=round(float(nav.iloc[-1] ** (1 / yrs) - 1) * 100, 1),
                sharpe=round(float(r.mean() * 52 / (r.std() * np.sqrt(52))), 2),
                mdd=round(float((nav / nav.cummax() - 1).min()) * 100, 1),
                vol=round(float(r.std() * np.sqrt(52)) * 100, 1))


def state_weights(zdf, fwd, state):
    """状态自适应权重（与 build_indexsix 同逻辑）：分状态 expanding IC，每 4 周重估。"""
    W = pd.DataFrame(np.nan, index=zdf.index, columns=zdf.columns)
    last = None
    n = len(zdf.index)
    for k in range(n):
        if k >= 156 and (k - 156) % 4 == 0:
            st = state.iloc[k]
            row = {}
            for c in zdf.columns:
                z = zdf[c].iloc[:k]
                f = fwd.iloc[:k]
                m = (state.iloc[:k] == st)
                df = pd.concat([z[m], f[m]], axis=1).dropna()
                if len(df) >= 30:
                    ic = df.iloc[:, 0].corr(df.iloc[:, 1], method="spearman")
                    row[c] = 0.0 if (np.isnan(ic) or ic <= 0.02) else float(ic - 0.02)
                else:
                    row[c] = np.nan
            last = row
        if last is not None:
            W.iloc[k] = [last.get(c, np.nan) for c in zdf.columns]
    for k in range(n):
        row = W.iloc[k]
        if row.isna().all() or row.sum(skipna=True) <= 0:
            W.iloc[k] = [1.0 if pd.notna(zdf[c].iloc[k]) else 0.0 for c in zdf.columns]
    return W


def main():
    # 定价序列：伦敦金现货。1975-01 起为 gold_brent.csv 日频；
    # 1971-08-16 起用 World Bank 月频黄金按重叠月比例对齐拼接（覆盖布雷顿森林体系解体、1970s 大牛市）
    gold_d = pd.read_csv(os.path.join(APP_DATA, "gold_brent.csv"), parse_dates=["date"]).set_index("date")["gold"]
    gold_d = pd.to_numeric(gold_d, errors="coerce").dropna()
    wb_g = pd.read_csv(os.path.join(APP_DATA, "wb_metals_monthly.csv"), parse_dates=["date"]).set_index("date")["gold_wb"].dropna()
    first_m = gold_d.index[0].replace(day=1)
    scale = float(gold_d.iloc[0]) / float(wb_g.asof(first_m))
    pre = wb_g[wb_g.index < first_m] * scale
    gold_d = pd.concat([pre, gold_d]).sort_index()
    gold_d = _drop_today(gold_d)
    wd = pd.Series(1, index=gold_d.index).resample("W-FRI").last().index
    wd = wd[wd >= "1968-01-02"]   # 1968 伦敦自由市场重开起（月频），供 156 周预热
    # 允许最后一个不完整周（当周至今），标注到最后数据日，保证与其他数据同一 asof

    wd = wd[wd <= gold_d.index.max() + pd.Timedelta(days=6)]

    if len(wd) and wd[-1] > gold_d.index.max():

        wd = wd[:-1].append(pd.DatetimeIndex([gold_d.index.max()]))
    gw = to_weekly(gold_d, wd)
    ret = gw.pct_change()
    fwd13 = gw.shift(-13) / gw - 1

    # ---------- 指标池 ----------
    deficit = fred_weekly("MTSDS133FMS", wd, shift_w=4)
    int_exp = fred_weekly("A091RC1Q027SBEA", wd, shift_w=13)
    revenue = fred_weekly("FGRECPT", wd, shift_w=13)
    dfii = fred_weekly("DFII10", wd)
    dgs2 = fred_weekly("DGS2", wd)
    ff = fred_weekly("FEDFUNDS", wd)
    t10yie = fred_weekly("T10YIE", wd)
    usd = fred_weekly("DTWEXBGS", wd)
    jpy = fred_weekly("DEXJPUS", wd)
    chf = fred_weekly("DEXSZUS", wd)
    stl = fred_weekly("STLFSI4", wd)
    vix = fred_weekly("VIXCLS", wd)
    sh = gold_etf_share(wd)

    feats = [
        ("deficit_yoy", "CRD", +1, "财政赤字 MA12 同比", deficit.rolling(52, min_periods=40).mean().pct_change(52)),
        ("int_exp_yoy", "CRD", +1, "利息支出占比同比", (int_exp / revenue).pct_change(52)),
        ("real_rate", "RAT", -1, "美国 10Y 实际利率 13 周变化", dfii.diff(13)),
        ("ff_gap", "RAT", +1, "美国宽松预期（2Y 国债−联邦基金利率）", -(dgs2 - ff)),
        ("be_infl", "RAT", +1, "美国 10Y 盈亏平衡通胀 13 周变化", t10yie.diff(13)),
        ("usd_yoy", "FX", -1, "广义美元指数同比", usd.pct_change(52)),
        ("haven_fx", "FX", +1, "避险货币（日元/瑞郎）走强", -((jpy.pct_change(52) + chf.pct_change(52)) / 2)),
        ("fin_stress", "RSK", +1, "金融压力指数", stl),
        ("vix_lvl", "RSK", +1, "VIX 水平", vix),
        ("etf_share4", "FND", +1, "黄金 ETF 份额 4 周变化", sh / sh.shift(4) - 1),
        ("etf_share13", "FND", +1, "黄金 ETF 份额 13 周变化", sh / sh.shift(13) - 1),
        ("mom13", "TEC", +1, "13 周动量", gw / gw.shift(13) - 1),
        ("ma52", "TEC", +1, "价格/52 周均线", gw / gw.rolling(52).mean() - 1),
        ("dd156", "TEC", +1, "距 3 年高点", gw / gw.rolling(156, min_periods=52).max() - 1),
        ("vol13", "TEC", -1, "13 周波动", -(ret.rolling(13).std() * np.sqrt(52))),
    ]
    labels = {f[0]: f[3] for f in feats}
    dim_of = {f[0]: f[1] for f in feats}
    zdf = pd.DataFrame({f[0]: zp(f[4]) * f[2] for f in feats if f[4] is not None})

    # ---------- 黄金自身市场状态（与 A 股同规则）----------
    r13 = gw / gw.shift(13) - 1
    vol13 = ret.rolling(13).std() * np.sqrt(52)
    volp = vol13.rolling(156, min_periods=52).rank(pct=True)
    state = pd.Series("震荡", index=wd)
    state[volp > 0.8] = "高波动"
    state[(volp <= 0.8) & (r13 > 0.03)] = "上涨"
    state[(volp <= 0.8) & (r13 < -0.03)] = "下跌"

    # ---------- 状态自适应权重 → 维度分 → 综合分 ----------
    W = state_weights(zdf, fwd13, state)

    def dim_scores(wdf):
        out = {}
        for dm in DIM_LABEL:
            cols = [c for c in zdf.columns if dim_of[c] == dm]
            if not cols:
                continue
            wsum = wdf[cols].sum(axis=1)
            num = (zdf[cols] * wdf[cols]).sum(axis=1)
            eq = zdf[cols].mean(axis=1)
            out[dm] = (num / wsum.replace(0, np.nan)).fillna(eq)
        return pd.DataFrame(out)

    dims = dim_scores(W)
    score = dims.mean(axis=1)

    # ---------- 回测 ----------
    # 月度调仓：只在每月最后一周重估信号，其余周沿用（周频采样会反复打脸，回撤 −61%→−40%）
    sig_w = (score >= 0).astype(float)
    _marks = pd.DatetimeIndex(sig_w.index.to_series().groupby(sig_w.index.to_period("M")).max().values)
    sig = sig_w.reindex(_marks).reindex(sig_w.index, method="ffill")
    pos = sig.shift(1)
    cashw = to_weekly((1 + etf_ret(CASH_ETF)).cumprod(), wd).pct_change().fillna(0)
    strat = pos * ret + (1 - pos) * cashw
    turn = pos.diff().abs().fillna(0)
    strat = strat - turn * COST
    valid = strat.dropna().index
    valid = valid[valid >= "1971-08-16"]   # 1968 起数据完成 156 周预热，回测自 1971-08-16（布雷顿森林体系解体当日之后）
    strat, bench, posv = strat.reindex(valid), ret.reindex(valid), pos.reindex(valid)

    # 分档（5 档，未来 13 周收益）
    dfq = pd.concat([score, fwd13], axis=1).dropna()
    dfq.columns = ["s", "f"]
    dfq = dfq[dfq.index >= dfq.index[-1] - pd.Timedelta(days=365 * 10)]
    ic13 = round(float(dfq["s"].corr(dfq["f"], method="spearman")), 3)
    bands = []
    if len(dfq) > 104:
        q = pd.qcut(dfq["s"], 5, labels=False, duplicates="drop")
        for b in range(5):
            sel = dfq[q == b]["f"]
            if len(sel) >= 10:
                bands.append(dict(label=["极弱", "偏弱", "中性", "偏强", "极强"][b], n=int(len(sel)),
                                  mean=round(float(sel.mean()) * 100, 1),
                                  win=round(float((sel > 0).mean()) * 100, 1)))

    # ---------- 双因子摘要（浙商/国盛口径，保留对照）----------
    f_def = ez(deficit.rolling(52, min_periods=40).mean().pct_change(52))
    f_int = ez((int_exp / revenue).pct_change(52))
    alloc_f = (f_def + f_int) / 2
    dgs1 = fred_weekly("DGS1", wd)
    trade_f = (ez(-((jpy.pct_change(52) + chf.pct_change(52)) / 2)) + ez(-dgs1.diff(13))
               + ez(-(dgs2 - ff)) + ez(-usd.pct_change(52)) + ez(stl)) / 5
    idx2 = (alloc_f + trade_f) / 2
    mom_up = idx2.diff(13) > 0
    hot_th = r13.rolling(156, min_periods=78).quantile(0.9)
    overheat = r13 > hot_th

    # ---------- 明细与雷达 ----------
    i_last, i_prev = -1, -5
    radar_cur = {dm: round(float(dims[dm].iloc[i_last]), 2) for dm in dims.columns}
    radar_prev = {dm: round(float(dims[dm].iloc[i_prev]), 2) for dm in dims.columns}
    det = []
    for c in zdf.columns:
        det.append(dict(id=c, name=labels[c], dim=dim_of[c],
                        z=round(float(zdf[c].iloc[i_last]), 2) if pd.notna(zdf[c].iloc[i_last]) else None,
                        w=round(float(W[c].iloc[i_last]), 2) if pd.notna(W[c].iloc[i_last]) else 0.0,
                        chal=False))

    # ---------- 当前位置（对齐 A 股定位页口径：520 周分位 × 13 周动量定阶段）----------
    val_pct_s = gw.rolling(520, min_periods=156).rank(pct=True)
    r13_s = gw / gw.shift(13) - 1

    def _phase(vp, r):
        if pd.isna(vp) or pd.isna(r):
            return None
        if vp >= 0.7:
            return "扩张" if r > 0 else "回落"
        if vp <= 0.3:
            return "修复" if r > 0 else "收缩"
        return "震荡"

    phase_s = pd.Series([_phase(v, r) for v, r in zip(val_pct_s, r13_s)], index=wd)
    cur_phase = phase_s.iloc[-1]
    cur_state2 = str(state.iloc[-1])
    weeks_in = 0
    for i in range(len(state) - 1, -1, -1):
        if str(state.iloc[i]) == cur_state2:
            weeks_in += 1
        else:
            break
    m_state = state == cur_state2
    hist_fwd = fwd13[m_state].dropna()
    st_comb, st_main_s, st_sub_s = metal_stage_series(gw, dims, kind="gold")
    st_val = st_comb.dropna()
    cur_stage = st_val.iloc[-1]
    cur_main, cur_sub = cur_stage.split(" · ", 1)
    prev_stage = st_val.iloc[-2] if len(st_val) >= 2 else cur_stage
    prev_main, prev_sub = prev_stage.split(" · ", 1)
    weeks_st = 0
    for i in range(len(st_comb) - 1, -1, -1):
        if st_comb.iloc[i] == cur_stage:
            weeks_st += 1
        else:
            break
    m_st = st_comb == cur_stage
    if int(m_st.sum()) < 30:
        m_st = st_main_s == cur_main
    hist_st = fwd13[m_st].dropna()
    pos = dict(
        phase=cur_phase, state=cur_state2, weeks=weeks_in,
        main=cur_main, sub=cur_sub, prev_main=prev_main, prev_sub=prev_sub, stage_weeks=weeks_st,
        stage_n=int(m_st.sum()),
        stage_fwd_med=round(float(hist_st.median()) * 100, 1) if len(hist_st) > 10 else None,
        stage_fwd_win=round(float((hist_st > 0).mean()) * 100, 0) if len(hist_st) > 10 else None,
        band=[dict(d=d.strftime("%Y-%m-%d"), m=v) for d, v in st_main_s.dropna().iloc[-520:].items()],
        val_pct=round(float(val_pct_s.iloc[-1]) * 100, 0) if pd.notna(val_pct_s.iloc[-1]) else None,
        dd_now=round(float((gw.iloc[-1] / gw.rolling(520, min_periods=156).max().iloc[-1] - 1)) * 100, 1),
        hist_n=int(m_state.sum()),
        hist_fwd_med=round(float(hist_fwd.median()) * 100, 1) if len(hist_fwd) > 30 else None,
        hist_fwd_win=round(float((hist_fwd > 0).mean()) * 100, 0) if len(hist_fwd) > 30 else None,
    )

    # ---------- 历史走势对比 · 历轮大回撤段（自 10 年高点回撤 ≥30%，路径自高点归一）----------
    peak_s = gw.rolling(520, min_periods=156).max()
    dd_s = (gw / peak_s - 1).fillna(0)

    def fmt_pct(x):
        return ("%+.0f%%" % x)
    # 历史走势对比 · 海外投行一致牛熊划分（天风《黄金百年复盘》、国盛《黄金沉浮六十年》交叉验证）
    # 机械规则（10 年新高锚点）在黄金上会把牛市中的新高误判为周期顶（2006/2008），
    # 并漏掉 2020-08 深度调整（-22% 未达 30% 阈值）——故采用一致划分硬编码
    SEG_TOPS = [("1980-01 顶 · 沃尔克大熊", "1980-01"),
                   ("2011-09 顶 · 强美元熊市", "2011-09"),
                   ("2020-08 顶 · 加息调整", "2020-08")]
    n = len(gw)
    segs = []
    for label, ym in SEG_TOPS:
        mend = pd.Timestamp(ym + "-01") + pd.offsets.MonthEnd(0)
        cand = wd[(wd >= ym + "-01") & (wd <= mend)]
        if not len(cand):
            continue
        ai = gw.loc[cand].idxmax()
        ai = wd.get_loc(ai)
        win = gw.iloc[ai:ai + 1100]          # 最长段约 20 年
        ti = ai + int(np.argmin(win.values))
        path = [round(float(x) * 100, 1)
                for x in (gw.iloc[ai:ti + 1] / gw.iloc[ai] - 1).values]
        segs.append(dict(label=label + "（谷底 " + fmt_pct(path[-1]) + "）", path=path))
    # 当前段：最近 104 周最高点起
    ai = n - 104 + int(np.argmax(gw.iloc[-104:].values))
    cur_seg = dict(label="当前（" + str(wd[ai].date())[:7] + " 顶起）",
                   path=[round(float(x) * 100, 1)
                         for x in (gw.iloc[ai:] / gw.iloc[ai] - 1).values])
    cur_pk = n - 1
    while cur_pk > 0 and dd_s.iloc[cur_pk] < -0.005:
        cur_pk -= 1
    cur_seg = None
    if cur_pk < n - 1:
        cur_seg = dict(label="当前（" + str(wd[cur_pk].date())[:7] + " 顶起）",
                       path=[round(float(x) * 100, 1)
                             for x in (gw.iloc[cur_pk:] / gw.iloc[cur_pk] - 1).values])

    # ---------- 完整历史（全周频价格 + 关键事件标注）与相似形态 ----------
    EVENTS = [
        dict(d="1971-08-15", label="尼克松冲击·美元脱钩"),
        dict(d="1973-03-01", label="史密森协定瓦解"),
        dict(d="1979-10-06", label="沃尔克激进加息"),
        dict(d="1980-01-21", label="金价 850 见顶"),
        dict(d="1985-09-22", label="广场协议"),
        dict(d="1999-09-26", label="央行售金协议 CBGA"),
        dict(d="2008-09-15", label="金融危机·QE"),
        dict(d="2011-09-06", label="欧债危机·1920 顶"),
        dict(d="2013-04-15", label="黄金两日暴跌"),
        dict(d="2020-03-23", label="新冠·无限量 QE"),
        dict(d="2022-02-24", label="俄乌冲突"),
        dict(d="2022-03-16", label="美联储激进加息"),
    ]
    def _nearest(ts):
        i = int(np.searchsorted(wd.values, np.datetime64(pd.Timestamp(ts))))
        return min(max(i, 0), len(wd) - 1)
    events = [dict(d=str(wd[_nearest(e["d"])].date()), label=e["label"]) for e in EVENTS]
    full = dict(dates=[str(d.date()) for d in wd],
                price=[round(float(x), 2) for x in gw.values],
                events=events)

    # 相似形态：当前 13 周路径 vs 历史 13 周窗口皮尔逊相关，取 top3，画其后 26 周
    w13 = 13
    cur_p = gw.iloc[-w13:] / gw.iloc[-w13] - 1
    cvals = []
    for i in range(156, n - w13 - 26):
        hp = gw.iloc[i:i + w13] / gw.iloc[i] - 1
        if hp.std() < 1e-9 or cur_p.std() < 1e-9:
            continue
        c = float(np.corrcoef(cur_p, hp)[0, 1])
        if np.isfinite(c):
            cvals.append((c, i))
    cvals.sort(key=lambda t: -t[0])
    sims = []
    for c, i in cvals[:3]:
        fwd = gw.iloc[i + w13:i + w13 + 26] / gw.iloc[i + w13] - 1
        sims.append(dict(label=str(wd[i].date())[:7] + " 起 · 相似度 " + str(round(c * 100)) + "%",
                         path=[round(float(x) * 100, 1) for x in fwd.values]))
    sim = dict(cur_label="当前（近 13 周）",
               cur_path=[round(float(x) * 100, 1) for x in cur_p.values],
               sims=sims)
    hist = dict(segs=segs[-5:], cur=cur_seg)

    cur = dict(score=round(float(score.iloc[i_last]), 2),
               state=str(state.iloc[i_last]),
               hold=bool(sig.iloc[i_last] > 0),
               alloc=round(float(alloc_f.dropna().iloc[-1]), 2),
               trade=round(float(trade_f.dropna().iloc[-1]), 2),
               mom_up=bool(mom_up.dropna().iloc[-1]),
               overheat=bool(overheat.reindex(wd).fillna(False).iloc[-1]),
               asof=str(wd[-1].date()))

    nav_s = (1 + strat).cumprod()
    nav_b = (1 + bench).cumprod()
    dates = [d.strftime("%Y-%m-%d") for d in valid]
    out = dict(
        asof=dates[-1], current=cur, pos=pos, hist=hist, full=full, sim=sim,
        radar=dict(cur=radar_cur, prev=radar_prev, labels=DIM_LABEL),
        detail=det,
        dim_series=dict(dates=[d.strftime("%Y-%m-%d") for d in dims.index[-520:]],
                        **{dm: [None if pd.isna(x) else round(float(x), 2) for x in dims[dm].iloc[-520:]]
                           for dm in dims.columns}),
        stats=dict(strategy=perf(strat), hold=perf(bench)),
        ic13=ic13, bands=bands,
        exposure=round(float(posv.mean()) * 100, 1),
        switches=int(turn.reindex(valid).sum()),
        chart=dict(dates=dates,
                   nav_s=[round(float(x), 3) for x in nav_s],
                   nav_b=[round(float(x), 3) for x in nav_b],
                   score=[round(float(x), 2) for x in score.reindex(valid)]),
        method="黄金六维评分（信用/利率/美元/避险/资金/技术）；定价序列 1968 起（1968 伦敦自由市场重开）拼接 1975 起的伦敦金日频，回测自 1971-08-16（布雷顿森林体系解体）："
               "指标经 156 周滚动分位标准化并调整方向；按黄金自身市场状态（上涨/下跌/震荡/高波动）做状态自适应权重"
               "（分状态历史 IC，每 4 周只用当时可见数据重估，失效归零、样本不足回退等权）；维度内加权、六维等权。"
               "综合分 ≥ 0 持有黄金（可交易工具为黄金ETF 518880），< 0 换短融（511360 上市前按 0 收益）；信号滞后 1 周、单边万五已扣。"
               "另附双因子摘要（配置/交易/边际/过热）供对照。央行购金与 SPDR 持仓无公开周频数据，"
               "分别以财政变量和国内黄金 ETF 份额代理。",
    )
    js = "window.WAW = window.WAW || {};\nwindow.WAW.gold=%s;" % json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    open(OUT, "w", encoding="utf-8").write(js)
    print("黄金六维评分 → %s（%.1f KB）" % (OUT, len(js) / 1024))
    print("综合分 %+.2f ｜ 状态 %s ｜ %s ｜ IC13 %s" % (cur["score"], cur["state"],
          "持有" if cur["hold"] else "空仓", ic13))
    for dm in radar_cur:
        print("  %s %-18s 本周 %+.2f（上周 %+.2f）" % (dm, DIM_LABEL[dm], radar_cur[dm], radar_prev[dm]))
    print("策略 %s ｜ 持有 %s ｜ 持仓 %.0f%% ｜ 调仓 %d 次"
          % (perf(strat), perf(bench), posv.mean() * 100, turn.reindex(valid).sum()))
    for b in bands:
        print("  分档 %s：n=%d 未来13周均值 %+.1f%% 胜率 %.0f%%" % (b["label"], b["n"], b["mean"], b["win"]))


if __name__ == "__main__":
    main()
