# -*- coding: utf-8 -*-
"""市场定位（分指数：牛/熊/震荡 + 子阶段 + 日频相似走势 + 指标历史）→ web/phase.js

阶段规则（周频，对每个指数）：
  above = 收盘 > 52 周均线；mom26 = 26 周动量；mom13 = 13 周动量；dd52 = 距 52 周高点
  牛市：above 且 mom26 > +3%   → 趋势上行（dd52 > −5%）/ 高位震荡
  熊市：非 above 且 mom26 < −3% → 底部修复（mom13 > 0）/ 趋势下行
  震荡市：其余                  → 趋势修复（mom13 > 0）/ 弱势整理

相似走势（日频，三个窗口 1 周=5 日 / 1 月=21 日 / 3 月=63 日）：
  当前过去 L 日累计路径（终点归 0），在历史上同「子状态」的交易日中找路径欧氏
  距离最近的 12 段（间隔 ≥ L 日），输出各段过去/后续 L 日路径（起点分别归一，
  在「现在」点连续）。后续收益统计表用全部同阶段周（周频 1/4/13 周）。

指标分位：近 10 年；估值用 cache/index_dailybasic.csv 全历史 PE（2000 年起），
其余由价格/面板计算。每个指标附 10 年周度历史序列供前端画走势。
"""
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, CACHE_DIR, CANONICAL_CYCLES  # noqa: E402

OUT = os.path.join(ROOT, "web", "phase.js")
INDICES = ["沪深300", "上证50", "创业板指", "科创50", "中证500", "中证1000", "中证2000"]
WINDOWS = {"w1": 5, "m1": 21, "m3": 63}
K, TEN_Y = 12, pd.Timedelta(days=365 * 10)


def phase_of(above, m26, m13, dd):
    if above and m26 > 0.03:
        return ("牛市", "趋势上行" if dd > -0.05 else "高位震荡")
    if not above and m26 < -0.03:
        return ("熊市", "底部修复" if m13 > 0 else "趋势下行")
    return ("震荡市", "趋势修复" if m13 > 0 else "弱势整理")


def find_analog(d, lab_d, key, L, min_corr=None):
    """d 日收盘 Series；lab_d 同索引的阶段标签。按 Pearson 相关排序选段，返回 {cur, hist[]}。"""
    n = len(d)
    if n < 2 * L + 30:
        return None
    curp = (d.iloc[-L:].values / d.iloc[-L - 1] - 1) * 100
    cur_n = curp - curp[-1]                      # 终点归 0
    if cur_n.std() < 1e-9:
        return None
    cands = []
    lab_v = lab_d.values
    dv = d.values
    for t in range(L, n - L - 1):
        if lab_v[t] != key or (n - 1 - t) < L:
            continue
        p = (dv[t - L + 1:t + 1] / dv[t - L] - 1) * 100
        pn = p - p[-1]
        if pn.std() < 1e-9:
            continue
        corr = float(np.corrcoef(cur_n, pn)[0, 1])
        cands.append((corr, t, pn))
    cands.sort(key=lambda x: -x[0])
    picked = []
    for corr, t, pn in cands:
        if min_corr is not None and corr < min_corr:
            break
        if all(abs(t - j) >= L for _, j in [(0, q[1]) for q in picked]):
            fwd = (dv[t + 1:t + L + 1] / dv[t] - 1) * 100
            picked.append((corr, t, pn, [round(float(x), 2) for x in fwd]))
        if len(picked) >= K:
            break
    return dict(
        L=L,
        cur=[round(float(x), 2) for x in cur_n],
        hist=[dict(d=str(d.index[t].date()), sim=round(corr, 3),
                   past=[round(float(x), 2) for x in pn], fwd=f)
              for corr, t, pn, f in picked],
    )


def confirm_labels(raw, need=2):
    """滞回：新状态需连续 need 周确认才切换，避免牛熊边界抖动。"""
    out = []
    cur = None
    pend = None
    pn = 0
    for v in raw:
        if v is None:
            out.append(None)
            continue
        if cur is None:
            cur = v
        elif v != cur:
            if v == pend:
                pn += 1
            else:
                pend, pn = v, 1
            if pn >= need:
                cur, pend, pn = v, None, 0
        else:
            pend, pn = None, 0
        out.append(cur)
    return out


def price_stage_series(s):
    """纯价格相位（与 A 股定位同规则，供黄金/白银等无人工牛熊段标的统一术语）：
    收盘 vs 52 周均线 + 26 周动量 ±3% 定牛/熊/震荡，13 周动量与距 52 周高点分子状态，连续 2 周确认。"""
    ma52 = s.rolling(52).mean()
    m26 = s / s.shift(26) - 1
    m13 = s / s.shift(13) - 1
    dd52 = s / s.rolling(52).max() - 1
    raw = [phase_of(s.iloc[i] > ma52.iloc[i], m26.iloc[i], m13.iloc[i], dd52.iloc[i])
           if pd.notna(ma52.iloc[i]) and pd.notna(m26.iloc[i]) and pd.notna(dd52.iloc[i]) else None
           for i in range(len(s))]
    return pd.Series(confirm_labels(raw), index=s.index)


def zigzag_segments(d, threshold=0.20, min_ret=15.0):
    """自身价格 ZigZag 分段（20% 反转确认、最小 40 交易日、段幅 ≥15%）。
    用于无专属规范段的指数（中证500/1000/2000/科创50），保证熊市段必为下跌。
    返回 [(phase, start_ts, end_ts)]，含未确认的本阶段（最后 pivot 至今，回撤 ≥10% 拆出本轮 bear）。"""
    s = d.values
    idx = d.index
    n = len(s)
    if n < 60:
        return []
    pivots = [(0, s[0], "peak" if s[1] <= s[0] else "trough")]
    direction = 1 if s[1] > s[0] else -1
    ei, ev = 0, float(s[0])
    for i in range(1, n):
        v = float(s[i])
        if direction == 1:
            if v > ev:
                ei, ev = i, v
            elif ev > 0 and (ev - v) / ev >= threshold:
                pivots.append((ei, ev, "peak"))
                direction = -1
                ei, ev = i, v
        else:
            if v < ev:
                ei, ev = i, v
            elif ev > 0 and (v - ev) / ev >= threshold:
                pivots.append((ei, ev, "trough"))
                direction = 1
                ei, ev = i, v
    segs = []
    for k in range(len(pivots) - 1):
        i0, v0, t0 = pivots[k]
        i1, v1, _ = pivots[k + 1]
        if i1 - i0 < 40:
            continue
        ret = (v1 / v0 - 1) * 100
        if t0 == "trough" and ret >= min_ret:
            segs.append(("bull", idx[i0], idx[i1]))
        elif t0 == "peak" and abs(ret) >= min_ret:
            segs.append(("bear", idx[i0], idx[i1]))
    # 未确认的本阶段
    li, lv, lt = pivots[-1]
    if lt == "peak":
        if (s[-1] / lv - 1) <= -0.10:
            segs.append(("bear", idx[li], idx[-1]))
    else:
        pk_i = li + int(np.argmax(s[li:]))
        if pk_i > li and (s[-1] / s[pk_i] - 1) <= -0.10:
            segs.append(("bull", idx[li], idx[pk_i]))
            segs.append(("bear", idx[pk_i], idx[-1]))
        else:
            segs.append(("bull", idx[li], idx[-1]))
    return segs


def finalize_segments(segs_c, s):
    """统一本轮口径：2024-02-05（本轮牛市起点）之后，各指数自**自身最高点**起算，
    回撤 ≥3% 即为本轮熊市（高点→今），中途反弹不再切回牛市；未回撤则视为牛市延续。"""
    CYCLE_START = "2024-02-05"
    i0 = s.index.searchsorted(pd.Timestamp(CYCLE_START))
    if i0 >= len(s) - 4:
        return segs_c
    pk_i = i0 + int(np.argmax(s.iloc[i0:].values))
    pk = s.index[pk_i]
    dd = float(s.iloc[-1] / s.iloc[pk_i] - 1)
    keep = [x for x in segs_c if pd.Timestamp(x[1]) < pd.Timestamp(CYCLE_START)]
    if dd <= -0.03:
        keep.append(("bull", CYCLE_START, str(pk.date())))
        keep.append(("bear", str(pk.date()), str(s.index[-1].date())))
    else:
        keep.append(("bull", CYCLE_START, str(s.index[-1].date())))
    return keep


def build_one(name, d, s, panel, common, pe_hist, segs_canon):
    ma52 = s.rolling(52).mean()
    m26 = s / s.shift(26) - 1
    m13 = s / s.shift(13) - 1
    dd52 = s / s.rolling(52).max() - 1
    vol52 = s.pct_change().rolling(52).std() * np.sqrt(52)

    # 大类锚定规范牛熊段（INDEX_CYCLES，研报口径）；规范段内价格贴近 52 周均线且动量弱时修正为震荡市；
    # 子状态仍由相位规则细分（牛市：趋势上行/高位震荡；熊市：趋势下行/底部修复）
    base_main = pd.Series(None, index=s.index, dtype=object)
    for ph, d0, d1 in segs_canon:
        m = (s.index >= pd.Timestamp(d0)) & (s.index <= pd.Timestamp(d1))
        base_main[m] = "牛市" if ph == "bull" else "熊市"
    raw = [None] * len(s)
    for i in range(len(s)):
        if pd.isna(ma52.iloc[i]) or pd.isna(m26.iloc[i]) or pd.isna(dd52.iloc[i]):
            continue
        bm = base_main.iloc[i]
        above = s.iloc[i] > ma52.iloc[i]
        if bm is None:
            raw[i] = phase_of(above, m26.iloc[i], m13.iloc[i], dd52.iloc[i])
            continue
        if abs(s.iloc[i] / ma52.iloc[i] - 1) < 0.05 and abs(m26.iloc[i]) < 0.03:
            raw[i] = ("震荡市", "趋势修复" if m13.iloc[i] > 0 else "弱势整理")
        elif bm == "牛市":
            raw[i] = ("牛市", "趋势上行" if (above and dd52.iloc[i] > -0.05) else "高位震荡")
        else:
            raw[i] = ("熊市", "底部修复" if m13.iloc[i] > 0 else "趋势下行")
    lab = pd.Series(confirm_labels(raw), index=s.index)
    valid = lab.dropna()
    cur_main, cur_sub = valid.iloc[-1]

    # 阈值敏感性：±2%/±3%/±5% 下最后一周的大类（原始规则，不带滞回）
    i_last = len(s) - 1

    def phase_thr(i, thr):
        a = s.iloc[i] > ma52.iloc[i]
        if a and m26.iloc[i] > thr:
            return "牛市"
        if (not a) and m26.iloc[i] < -thr:
            return "熊市"
        return "震荡市"
    sens = {"±2%": phase_thr(i_last, 0.02), "±3%": phase_thr(i_last, 0.03), "±5%": phase_thr(i_last, 0.05)}

    weeks = 1
    for i in range(len(valid) - 2, -1, -1):
        if valid.iloc[i] == valid.iloc[-1]:
            weeks += 1
        else:
            break

    segs, start_i, prev = [], 0, valid.iloc[0]
    vals, idxs = valid.values, valid.index
    for i in range(1, len(vals)):
        if vals[i] != prev:
            segs.append((prev, idxs[start_i], idxs[i - 1]))
            start_i, prev = i, vals[i]
    segs.append((prev, idxs[start_i], idxs[-1]))

    def seg_stats(key):
        sel = [sg for sg in segs if sg[0] == key]
        if not sel:
            return None
        durs, rets, fwds, dds = [], [], [], []
        for _, d0, d1 in sel:
            i0, i1 = s.index.get_loc(d0), s.index.get_loc(d1)
            seg = s.iloc[i0:i1 + 1]
            durs.append(i1 - i0 + 1)
            rets.append(float(seg.iloc[-1] / seg.iloc[0] - 1) * 100)
            dds.append(float((seg / seg.cummax() - 1).min()) * 100)
            if i1 + 26 < len(s):
                fwds.append(float(s.iloc[i1 + 26] / s.iloc[i1] - 1) * 100)
        return dict(n=len(sel), avg_w=round(float(np.mean(durs)), 1),
                    p25_w=round(float(np.quantile(durs, .25)), 0),
                    p75_w=round(float(np.quantile(durs, .75)), 0),
                    mean_ret=round(float(np.mean(rets)), 1),
                    med_dd=round(float(np.median(dds)), 1),
                    med_fwd=round(float(np.median(fwds)), 1) if fwds else None)

    # 日频大类标签（用截至当日的最近周五标签，无未来信息）；匹配池 = 同一大类区间（牛/熊/震荡）
    lab_main = lab.map(lambda v: v[0] if isinstance(v, tuple) else None)
    lab_d = lab_main.reindex(d.index, method="ffill")
    analog = {}
    for wk, L in WINDOWS.items():
        # 统一门槛：相似度（Pearson 相关）≥ 0.80；不足 12 段如实显示
        a = find_analog(d, lab_d, cur_main, L, min_corr=0.80)
        if a:
            analog[wk] = a

    # 后续收益统计（非重叠口径：每个同阶段段只取段首一个观测）
    def fwd_stats():
        starts = [d0 for k, d0, _ in segs if k == (cur_main, cur_sub)]
        out = {}
        for key, n in [("w1", 1), ("m1", 4), ("m3", 13)]:
            v = []
            for d0 in starts:
                i = s.index.get_loc(d0)
                if i + n < len(s):
                    v.append(float(s.iloc[i + n] / s.iloc[i] - 1) * 100)
            if len(v) >= 5:
                a = np.array(v)
                out[key] = dict(n=len(v), med=round(float(np.median(a)), 1),
                                mean=round(float(a.mean()), 1),
                                win=round(float((a > 0).mean()) * 100),
                                p25=round(float(np.quantile(a, .25)), 1),
                                p75=round(float(np.quantile(a, .75)), 1),
                                p10=round(float(np.quantile(a, .10)), 1),
                                p90=round(float(np.quantile(a, .90)), 1))
            else:
                out[key] = None
        return out

    # 相似段增量检验：相似段后续 63 日 vs 全部同大类段首的 63 日前瞻（日频）
    edge = None
    a3 = analog.get("m3")
    labm_d = lab_main.reindex(d.index, method="ffill")
    if a3 and a3["hist"]:
        sim_f = [h["fwd"][-1] for h in a3["hist"]]
        starts_d, pv = [], None
        for i in range(len(d)):
            v = labm_d.iloc[i]
            if isinstance(v, str) and v != pv and v == cur_main and i + 63 < len(d):
                starts_d.append(i)
            pv = v
        base_f = [float(d.iloc[i + 63] / d.iloc[i] - 1) * 100 for i in starts_d]
        if len(base_f) >= 5:
            edge = dict(
                sim_n=len(sim_f), sim_med=round(float(np.median(sim_f)), 1),
                sim_win=round(float((np.array(sim_f) > 0).mean()) * 100),
                base_n=len(base_f), base_med=round(float(np.median(base_f)), 1),
                base_win=round(float((np.array(base_f) > 0).mean()) * 100))

    # —— 指标：近 10 年分位 + 周度历史序列 ——
    cutoff = s.index[-1] - TEN_Y
    gdates = [x.strftime("%Y-%m-%d") for x in s.index[s.index >= cutoff]]

    def gauge(gname, series, note, invert=False):
        w = series.reindex(s.index).dropna()
        w10 = w[w.index >= cutoff]
        if len(w10) < 30:
            return None
        cur = float(w.iloc[-1])
        pct = round(float((w10 <= cur).mean()) * 100)
        return dict(name=gname, pct=pct, note=note,
                    cur=round(cur * 100, 1),
                    hist=[round(float(x) * 100, 2) for x in w10.values])

    gauges = []
    if pe_hist is not None and len(pe_hist):
        pe_w = pe_hist.resample("W-FRI").last().reindex(s.index).ffill().dropna()
        pe10 = pe_w[pe_w.index >= cutoff]
        if len(pe10) > 30:
            cur = float(pe_w.iloc[-1])
            gauges.append(dict(name="估值（PE）", pct=round(float((pe10 <= cur).mean()) * 100),
                               note="越高越贵", cur=round(cur, 1),
                               hist=[round(float(x), 1) for x in pe10.values]))
    for g in [gauge("动量（52 周涨幅）", s / s.shift(52) - 1, "越高趋势越强"),
              gauge("位置（距 52 周高点）", dd52, "越高离新高越近"),
              gauge("波动（52 周）", vol52, "越高波动越大")]:
        if g:
            gauges.append(g)
    gauges += common

    band = [dict(d=x.strftime("%Y-%m-%d"), m=v[0], s=v[1]) for x, v in valid[valid.index >= cutoff].items()]

    # 历轮走势：分指数规范牛熊段（INDEX_CYCLES）；熊市→历轮 bear 段、牛市→bull 段、震荡→全部
    def seg_path(d0, d1):
        i0 = s.index.searchsorted(pd.Timestamp(d0))
        i1 = s.index.searchsorted(pd.Timestamp(d1))
        if i1 <= i0 or i0 >= len(s):
            return None
        i1 = min(i1, len(s) - 1)
        if s.index[i0] < s.index[0] + pd.Timedelta(days=30):
            return None
        base = s.iloc[i0]
        path = [round(float(s.iloc[i0 + k] / base - 1) * 100, 1) for k in range(i1 - i0 + 1)]
        return dict(start=str(s.index[i0].date())[:7], weeks=int(i1 - i0 + 1),
                    min=round(min(path), 1), ret=path[-1], path=path)

    # 左图固定：05 年以来历轮熊市段 + 本轮当前段（不随大类切换全周期）
    cycles = []
    last_j = len(segs_canon) - 1
    for j, (ph, d0, d1) in enumerate(segs_canon):
        if ph != "bear" or j == last_j:
            continue
        seg = seg_path(d0, d1)
        if seg:
            seg.update(label="", current=False)
            cycles.append(seg)
    ph_l, d0_l, d1_l = segs_canon[-1]
    d1e = min(pd.Timestamp(d1_l), s.index[-1])
    seg = seg_path(d0_l, str(d1e.date()))
    if seg:
        seg.update(label="本轮", current=True)
        cycles.append(seg)

    return dict(key=name, name=name, main=cur_main, sub=cur_sub, weeks=weeks,
                hist_main=seg_stats(cur_main), hist_sub=seg_stats((cur_main, cur_sub)),
                analog=analog, fwd=fwd_stats(), edge=edge, sens=sens, cycles=cycles,
                gauges=gauges, gdates=gdates, band=band)


def main():
    from build_web_data import INDEX_CYCLES   # 分指数规范牛熊段（研报口径，含本轮；其他指数沿用上证段）
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    px = px[px > 0]
    panel = pd.read_parquet(os.path.join(CACHE_DIR, "factor_panel.parquet"))

    # 全历史 PE（2000 年起，cache/index_dailybasic.csv，name 列对齐指数名）
    pe_all = {}
    vp = os.path.join(CACHE_DIR, "index_dailybasic.csv")
    if os.path.exists(vp):
        vv = pd.read_csv(vp, parse_dates=["trade_date"])
        for nm, grp in vv.groupby("name"):
            pe_all[nm] = grp.sort_values("trade_date").set_index("trade_date")["pe"].astype(float)

    def pct_of(series, cur):
        v = series.dropna()
        v = v[v.index >= v.index[-1] - TEN_Y]
        return None if pd.isna(cur) or not len(v) else round(float((v <= cur).mean()) * 100)

    amt = panel["amt_mv4"]
    mg = panel["marg_bal_chg4"]
    amt_w = amt.dropna()
    mg_w = mg.dropna()
    common_proto = [
        ("成交热度（全A 成交额/市值）", amt_w * 100, "越高越拥挤"),
        ("杠杆资金（全A 融资 4 周变化）", mg_w * 100, "越高加杠杆越猛"),
    ]

    out = []
    for name in INDICES:
        if name not in px.columns:
            continue
        d = px[name].dropna()
        s = d.resample("W-FRI").last().dropna()
        # 全市场指标（周频序列随指数日历切片）
        cutoff = s.index[-1] - TEN_Y
        common = []
        for gname, ser, note in common_proto:
            w10 = ser[ser.index >= cutoff]
            if len(w10) < 30:
                continue
            cur = float(ser.iloc[-1])
            common.append(dict(name=gname, pct=round(float((w10 <= cur).mean()) * 100),
                               note=note, cur=round(cur, 2),
                               hist=[round(float(x), 2) for x in w10.values],
                               gdates=[x.strftime("%Y-%m-%d") for x in w10.index]))
        # 分段源：上证/沪深300/创业板用规范段（INDEX_CYCLES）；其余指数用自身价格 ZigZag 分段；
        # 本轮统一由 finalize_segments 强制为「2024-02-05 后自身最高点 → 今」
        if name in INDEX_CYCLES:
            segs_c = [list(x) for x in INDEX_CYCLES[name]]
        else:
            segs_c = zigzag_segments(d)
        segs_c = finalize_segments(segs_c, s)
        it = build_one(name, d, s, panel, [], pe_all.get(name), segs_c)
        # 全市场 gauges 用各自日期，追加在指数级之后
        it["gauges"] = it["gauges"] + common
        out.append(it)

    payload = dict(
        asof=px.index[-1].strftime("%Y-%m-%d"),
        indices=out,
        rule="收盘价 vs 52 周均线定多空，26 周动量 ±3% 定牛/熊/震荡，13 周动量与距 52 周高点分子状态。相似走势 = 同一大类区间（当前为熊市则只取历史熊市段）中、相似度（路径相关系数）≥80% 的至多 12 段；曲线均以「现在」为 0 点归一。",
    )

    def clean(o):
        if isinstance(o, dict):
            return {k: clean(v) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return [clean(v) for v in o]
        if isinstance(o, (np.floating,)):
            return float(o)
        if isinstance(o, (np.integer,)):
            return int(o)
        return o

    with open(OUT, "w", encoding="utf-8") as f:
        f.write("/* generated by src/build_phase.py */\n")
        f.write("window.WAW = window.WAW || {};\nwindow.WAW.phase=")
        json.dump(clean(payload), f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")
    for it in out:
        pe = next((g for g in it["gauges"] if g["name"].startswith("估值")), None)
        print("%-6s %s·%s %d 周 ｜ 相似段 m3:%d ｜ PE 分位 %s" % (
            it["key"], it["main"], it["sub"], it["weeks"],
            len((it["analog"].get("m3") or {}).get("hist", [])),
            pe["pct"] if pe else "—"))
    print("→ %s（%.0f KB）" % (OUT, os.path.getsize(OUT) / 1024))


if __name__ == "__main__":
    main()
