# -*- coding: utf-8 -*-
"""白银六维评分体系（黄金框架迁移 + 贵金属差异调整）→ web/silver.js

与黄金六维（build_gold.py）同构：CRD/RAT/FX 三维直接复用（贵金属共同的货币与金融属性），
差异在两维：
- IND 工业·避险（替代黄金的纯避险维）：铜价 13 周变化(+) 刻画工业需求（白银工业占比 50%+）、
  金融压力(+)、VIX(+) —— 白银避险属性弱于黄金、顺周期性强于黄金
- REL 相对价值（替代黄金的资金维）：金银比滚动分位(高=白银相对便宜,+)、
  金银比 13 周变化(下行=白银跑赢，动量确认,+)

TEC 技术维同黄金。方法论完全一致：156 周滚动分位标准化 → 白银自身四态状态自适应权重
（分状态 expanding IC、每 4 周重估、IC≤0.02 归零、样本<30 回退等权）→ 维度内加权 → 六维等权。
信号：综合分 ≥ 0 看多，< 0 空仓；滞后 1 周、单边万五已扣。
回测标的：伦敦银现货（2006 起）；实际可交易工具为白银 LOF（161226）/ 白银期货，存在跟踪误差。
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

OUT = os.path.join(ROOT, "web", "silver.js")
COST = 0.0005
DIM_LABEL = {"CRD": "信用 · 美元信用/财政", "RAT": "利率 · 机会成本", "FX": "美元 · 汇率",
             "IND": "工业 · 需求/避险", "REL": "相对价值 · 金银比", "TEC": "技术 · 趋势"}


def to_weekly(x, wd):
    s = x[~x.index.duplicated()].sort_index()
    return s.reindex(s.index.union(wd)).ffill().reindex(wd)


def zp(s, win=156):
    return (s.rolling(win, min_periods=52).rank(pct=True) - 0.5) * 2


def fred_weekly(sid, wd, shift_w=0):
    d = fred.series(sid)
    if not d:
        return None
    s = pd.Series({pd.Timestamp(k): float(v) for k, v in d.items() if v not in (".", "")})
    s = to_weekly(pd.to_numeric(s, errors="coerce"), wd)
    return s.shift(shift_w) if shift_w else s


def perf(r):
    nav = (1 + r).cumprod()
    yrs = len(r) / 52.0
    return dict(cagr=round(float(nav.iloc[-1] ** (1 / yrs) - 1) * 100, 1),
                sharpe=round(float(r.mean() * 52 / (r.std() * np.sqrt(52))), 2),
                mdd=round(float((nav / nav.cummax() - 1).min()) * 100, 1),
                vol=round(float(r.std() * np.sqrt(52)) * 100, 1))


def state_weights(zdf, fwd, state):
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



def _drop_today(s):
    """15:05 前丢弃当天未收盘的 bar（新浪等接口会返回盘中半成品）。"""
    import datetime as _dt
    now = _dt.datetime.now()
    if now.hour * 60 + now.minute < 15 * 60 + 5:
        return s[s.index < pd.Timestamp(now.strftime("%Y-%m-%d"))]
    return s

def main():
    sv = pd.read_csv(os.path.join(APP_DATA, "silver_daily.csv"), parse_dates=["date"]).set_index("date")["close"]
    sv = pd.to_numeric(sv, errors="coerce").dropna()
    # 长历史拼接：World Bank 月频白银（1960 起）→ 2006-12 前按重叠月比例对齐本地日频
    wb = pd.read_csv(os.path.join(APP_DATA, "wb_metals_monthly.csv"), parse_dates=["date"]).set_index("date")["silver_wb"].dropna()
    first_m = sv.index[0].replace(day=1)
    scale = float(sv.iloc[0]) / float(wb.asof(first_m))
    pre = wb[wb.index < first_m] * scale
    sv_long = pd.concat([pre, sv]).sort_index()
    sv_long = _drop_today(sv_long)
    wd = pd.Series(1, index=sv_long.index).resample("W-FRI").last().index
    wd = wd[wd >= "1968-01-02"]   # 1968 起（World Bank 月频），供 156 周预热
    # 允许最后一个不完整周（当周至今），标注到最后数据日，保证与其他数据同一 asof

    wd = wd[wd <= sv_long.index.max() + pd.Timedelta(days=6)]

    if len(wd) and wd[-1] > sv_long.index.max():

        wd = wd[:-1].append(pd.DatetimeIndex([sv_long.index.max()]))
    sw = to_weekly(sv_long, wd)
    ret = sw.pct_change()
    fwd13 = sw.shift(-13) / sw - 1

    gold = pd.read_csv(os.path.join(APP_DATA, "gold_brent.csv"), parse_dates=["date"]).set_index("date")["gold"]
    gold = pd.to_numeric(gold, errors="coerce").dropna()
    ratio = to_weekly(gold, wd) / sw                                # 金银比（滞后 ~2 周，慢变量可接受）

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
    copper = fred_weekly("PCOPPUSDM", wd)

    feats = [
        ("deficit_yoy", "CRD", +1, "财政赤字 MA12 同比", deficit.rolling(52, min_periods=40).mean().pct_change(52)),
        ("int_exp_yoy", "CRD", +1, "利息支出占比同比", (int_exp / revenue).pct_change(52)),
        ("real_rate", "RAT", -1, "美国 10Y 实际利率 13 周变化", dfii.diff(13)),
        ("ff_gap", "RAT", +1, "美国宽松预期（2Y 国债−联邦基金利率）", -(dgs2 - ff)),
        ("be_infl", "RAT", +1, "美国 10Y 盈亏平衡通胀 13 周变化", t10yie.diff(13)),
        ("usd_yoy", "FX", -1, "广义美元指数同比", usd.pct_change(52)),
        ("haven_fx", "FX", +1, "避险货币（日元/瑞郎）走强", -((jpy.pct_change(52) + chf.pct_change(52)) / 2)),
        ("copper_mom", "IND", +1, "铜价 13 周变化（工业需求）", copper.pct_change(13)),
        ("fin_stress", "IND", +1, "金融压力指数", stl),
        ("vix_lvl", "IND", +1, "VIX 水平", vix),
        ("gs_ratio", "REL", +1, "金银比（分位，高=白银便宜）", ratio),
        ("gs_ratio_chg", "REL", -1, "金银比 13 周变化（下行=白银跑赢）", ratio.diff(13)),
        ("mom13", "TEC", +1, "13 周动量", sw / sw.shift(13) - 1),
        ("ma52", "TEC", +1, "价格/52 周均线", sw / sw.rolling(52).mean() - 1),
        ("dd156", "TEC", +1, "距 3 年高点", sw / sw.rolling(156, min_periods=52).max() - 1),
        ("vol13", "TEC", -1, "13 周波动", -(ret.rolling(13).std() * np.sqrt(52))),
    ]
    labels = {f[0]: f[3] for f in feats}
    dim_of = {f[0]: f[1] for f in feats}
    zdf = pd.DataFrame({f[0]: zp(f[4]) * f[2] for f in feats if f[4] is not None})

    r13 = sw / sw.shift(13) - 1
    vol13 = ret.rolling(13).std() * np.sqrt(52)
    volp = vol13.rolling(156, min_periods=52).rank(pct=True)
    state = pd.Series("震荡", index=wd)
    state[volp > 0.8] = "高波动"
    state[(volp <= 0.8) & (r13 > 0.03)] = "上涨"
    state[(volp <= 0.8) & (r13 < -0.03)] = "下跌"

    W = state_weights(zdf, fwd13, state)

    dims = {}
    for dm in DIM_LABEL:
        cols = [c for c in zdf.columns if dim_of[c] == dm]
        if not cols:
            continue
        wsum = W[cols].sum(axis=1)
        num = (zdf[cols] * W[cols]).sum(axis=1)
        dims[dm] = (num / wsum.replace(0, np.nan)).fillna(zdf[cols].mean(axis=1))
    dims = pd.DataFrame(dims)
    score = dims.mean(axis=1)

    sig = (score >= 0).astype(float)
    pos = sig.shift(1)
    strat = pos * ret
    turn = pos.diff().abs().fillna(0)
    strat = strat - turn * COST
    valid = strat.dropna().index
    valid = valid[valid >= "1971-08-16"]   # 1968 起数据完成预热，回测自 1971-08-16（布雷顿森林体系解体当日之后）
    strat, bench, posv = strat.reindex(valid), ret.reindex(valid), pos.reindex(valid)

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
    val_pct_s = sw.rolling(520, min_periods=156).rank(pct=True)
    r13_s = sw / sw.shift(13) - 1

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
    st_comb, st_main_s, st_sub_s = metal_stage_series(sw, dims, kind="silver", ratio=ratio)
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
        dd_now=round(float((sw.iloc[-1] / sw.rolling(520, min_periods=156).max().iloc[-1] - 1)) * 100, 1),
        hist_n=int(m_state.sum()),
        hist_fwd_med=round(float(hist_fwd.median()) * 100, 1) if len(hist_fwd) > 30 else None,
        hist_fwd_win=round(float((hist_fwd > 0).mean()) * 100, 0) if len(hist_fwd) > 30 else None,
    )

    # ---------- 历史走势对比 · 历轮大回撤段（自 10 年高点回撤 ≥30%，路径自高点归一）----------
    peak_s = sw.rolling(520, min_periods=156).max()
    dd_s = (sw / peak_s - 1).fillna(0)

    def fmt_pct(x):
        return ("%+.0f%%" % x)
    # 历史走势对比 · 海外投行一致牛熊划分（天风《黄金百年复盘》、国盛《黄金沉浮六十年》交叉验证）
    # 机械规则（10 年新高锚点）在黄金上会把牛市中的新高误判为周期顶（2006/2008），
    # 并漏掉 2020-08 深度调整（-22% 未达 30% 阈值）——故采用一致划分硬编码
    SEG_TOPS = [("1980-01 顶 · 亨特泡沫破裂", "1980-01"),
                   ("2011-04 顶 · 长熊", "2011-04")]
    n = len(sw)
    segs = []
    for label, ym in SEG_TOPS:
        mend = pd.Timestamp(ym + "-01") + pd.offsets.MonthEnd(0)
        cand = wd[(wd >= ym + "-01") & (wd <= mend)]
        if not len(cand):
            continue
        ai = sw.loc[cand].idxmax()
        ai = wd.get_loc(ai)
        win = sw.iloc[ai:ai + 1100]          # 最长段约 20 年
        ti = ai + int(np.argmin(win.values))
        path = [round(float(x) * 100, 1)
                for x in (sw.iloc[ai:ti + 1] / sw.iloc[ai] - 1).values]
        segs.append(dict(label=label + "（谷底 " + fmt_pct(path[-1]) + "）", path=path))
    # 当前段：最近 104 周最高点起
    ai = n - 104 + int(np.argmax(sw.iloc[-104:].values))
    cur_seg = dict(label="当前（" + str(wd[ai].date())[:7] + " 顶起）",
                   path=[round(float(x) * 100, 1)
                         for x in (sw.iloc[ai:] / sw.iloc[ai] - 1).values])
    cur_pk = n - 1
    while cur_pk > 0 and dd_s.iloc[cur_pk] < -0.005:
        cur_pk -= 1
    cur_seg = None
    if cur_pk < n - 1:
        cur_seg = dict(label="当前（" + str(wd[cur_pk].date())[:7] + " 顶起）",
                       path=[round(float(x) * 100, 1)
                             for x in (sw.iloc[cur_pk:] / sw.iloc[cur_pk] - 1).values])

    # ---------- 完整历史（全周频价格 + 关键事件标注）与相似形态 ----------
    EVENTS = [
        dict(d="1971-08-15", label="尼克松冲击·美元脱钩"),
        dict(d="1979-06-01", label="亨特兄弟囤银"),
        dict(d="1980-01-21", label="亨特逼空破灭·50 见顶"),
        dict(d="2011-04-28", label="白银 49.8 见顶"),
        dict(d="2013-04-15", label="贵金属暴跌"),
        dict(d="2020-03-23", label="新冠·无限量 QE"),
        dict(d="2021-02-01", label="散户逼空尝试"),
        dict(d="2022-03-16", label="美联储激进加息"),
    ]
    def _nearest(ts):
        i = int(np.searchsorted(wd.values, np.datetime64(pd.Timestamp(ts))))
        return min(max(i, 0), len(wd) - 1)
    events = [dict(d=str(wd[_nearest(e["d"])].date()), label=e["label"]) for e in EVENTS]
    full = dict(dates=[str(d.date()) for d in wd],
                price=[round(float(x), 2) for x in sw.values],
                events=events)

    # 相似形态：当前 13 周路径 vs 历史 13 周窗口皮尔逊相关，取 top3，画其后 26 周
    w13 = 13
    cur_p = sw.iloc[-w13:] / sw.iloc[-w13] - 1
    cvals = []
    for i in range(156, n - w13 - 26):
        hp = sw.iloc[i:i + w13] / sw.iloc[i] - 1
        if hp.std() < 1e-9 or cur_p.std() < 1e-9:
            continue
        c = float(np.corrcoef(cur_p, hp)[0, 1])
        if np.isfinite(c):
            cvals.append((c, i))
    cvals.sort(key=lambda t: -t[0])
    sims = []
    for c, i in cvals[:3]:
        fwd = sw.iloc[i + w13:i + w13 + 26] / sw.iloc[i + w13] - 1
        sims.append(dict(label=str(wd[i].date())[:7] + " 起 · 相似度 " + str(round(c * 100)) + "%",
                         path=[round(float(x) * 100, 1) for x in fwd.values]))
    sim = dict(cur_label="当前（近 13 周）",
               cur_path=[round(float(x) * 100, 1) for x in cur_p.values],
               sims=sims)
    hist = dict(segs=segs[-5:], cur=cur_seg)

    cur = dict(score=round(float(score.iloc[i_last]), 2),
               state=str(state.iloc[i_last]),
               hold=bool(sig.iloc[i_last] > 0),
               ratio=round(float(ratio.dropna().iloc[-1]), 1),
               asof=str(wd[-1].date()))

    nav_s = (1 + strat.fillna(0)).cumprod()
    nav_b = (1 + bench.fillna(0)).cumprod()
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
        method="白银六维评分（信用/利率/美元/工业/金银比/技术）："
               "CRD/RAT/FX 与黄金同源；"
               "IND 用铜价刻画工业需求（"
               "美工业产出指标经测试与铜价信息重叠、月度滞后边际价值低，未纳入），"
               "金融压力/VIX 补充避险脉冲；REL 用金银比刻画相对价值（2010 年来均值约 72，衰退扩张/复苏缩窄，"
               "白银无 ETF 份额公开数据）。156 周滚动分位标准化 + 白银自身四态状态自适应权重（与 A 股/黄金同规则）；"
               "综合分 ≥ 0 看多，< 0 空仓；信号滞后 1 周、单边万五已扣。"
               "回测标的为伦敦银现货（1971-08 起）；实际可交易工具为白银 LOF（161226）/ 白银期货，存在跟踪误差；"
               "金银比分子（伦敦金）滞后约 2 周，属慢变量影响有限。供给端（矿产银伴生为主、库存需求比高）为慢变量，"
               "未纳入周频评分。",
    )
    js = "window.WAW = window.WAW || {};\nwindow.WAW.silver=%s;" % json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    open(OUT, "w", encoding="utf-8").write(js)
    print("白银六维评分 → %s（%.1f KB）" % (OUT, len(js) / 1024))
    print("综合分 %+.2f ｜ 状态 %s ｜ 金银比 %.1f ｜ %s ｜ IC13 %s" % (
        cur["score"], cur["state"], cur["ratio"], "看多" if cur["hold"] else "空仓", ic13))
    for dm in radar_cur:
        print("  %s %-16s 本周 %+.2f（上周 %+.2f）" % (dm, DIM_LABEL[dm], radar_cur[dm], radar_prev[dm]))
    print("策略 %s ｜ 持有 %s ｜ 持仓 %.0f%% ｜ 调仓 %d 次"
          % (perf(strat), perf(bench), posv.mean() * 100, turn.reindex(valid).sum()))
    for b in bands:
        print("  分档 %s：n=%d 未来13周均值 %+.1f%% 胜率 %.0f%%" % (b["label"], b["n"], b["mean"], b["win"]))


if __name__ == "__main__":
    main()
