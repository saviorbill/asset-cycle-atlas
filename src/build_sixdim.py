# -*- coding: utf-8 -*-
"""A股六维快慢频评分 V1 → web/sixdim.js

- 六维：POL 政策 / CAP 资金 / BAS 基本面 / TEC 技术 / SEN 情绪 / GLB 海外
- 快频（周，约 4 周）与慢频（月/季，约 13 周）分开，输出战略/战术两套配置建议
- 每个指数：市场维度 + 自身技术面 → 独立得分、状态与收益分布
- 雷达：当前 / 上一期 / 过去 12 个月平均
- 政策面：政策事件库按类型赋方向、按周衰减
- 诊断：综合分对 12 周前向收益的滚动样本外 IC
"""
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, CACHE_DIR, DATA_DIR, EVENTS_CSV  # noqa: E402
import fred  # noqa: E402

OUT = os.path.join(ROOT, "web", "sixdim.js")
INDICES = ["沪深300", "中证500", "中证1000", "中证2000", "创业板指", "科创50"]
HZ = {"20": 4, "60": 12, "120": 24}
DIMS = ["POL", "CAP", "BAS", "TEC", "SEN", "GLB"]
DIM_CN = {"POL": "政策面", "CAP": "资金面", "BAS": "基本面", "TEC": "技术面", "SEN": "情绪面", "GLB": "海外面"}
LABELS = {
    "POL_f": "政策事件（8 周衰减）", "POL_s": "政策事件（26 周衰减）",
    "cap_amt": "成交额 / 52 周均值", "cap_margin": "两融余额 4 周变化", "cap_shibor": "SHIBOR 3M 4 周变化",
    "cap_m2": "M2 同比", "cap_m1": "M1 同比",
    "bas_pe": "全A PE 中位数", "bas_pb": "全A PB 中位数", "bas_pe_s": "全A PE 中位数（慢）", "bas_pb_s": "全A PB 中位数（慢）",
    "sen_turn": "换手率", "sen_up": "上涨家数占比", "sen_sent": "情绪综合分",
    "tec_mom": "13 周动量", "tec_ma": "价格 / 52 周均线", "tec_vol": "已实现波动", "tec_dd": "距 3 年高点",
    "glb_dgs10": "美债 10Y 4 周变化", "glb_real": "美债实际利率 4 周变化", "glb_dxy": "美元指数 4 周变化",
    "glb_vix": "VIX 水平", "glb_hy": "高收益债利差 4 周变化",
    "glb_ff": "联邦基金利率", "glb_ind": "美国工业生产同比", "glb_cu": "铜价同比",
}
EVENT_DIR = {"资金面": 1.0, "国家队": 1.0, "高层定调": 1.0, "里程碑": 1.0,
             "制度": 0.6, "监管表态": 0.3, "执法": -1.0}


def load_market():
    m = pd.read_parquet(os.path.join(CACHE_DIR, "market_daily.parquet"))
    m["date"] = pd.to_datetime(m["date"])
    pre = os.path.join(CACHE_DIR, "market_daily_pre2016.parquet")
    if os.path.exists(pre):
        p = pd.read_parquet(pre)
        p["date"] = pd.to_datetime(p["date"])
        p["total_mv"] = pd.to_numeric(p["total_mv"], errors="coerce") / 1e4
        keep = [c for c in m.columns if c in p.columns]
        m = pd.concat([p[keep], m], ignore_index=True).drop_duplicates("date")
    return m.sort_values("date").set_index("date")


def zscore_pct(s, win):
    s = s.astype(float)
    r = s.rolling(win, min_periods=max(26, win // 4)).rank(pct=True)
    return (r - 0.5) * 2


def to_weekly(x, wdates):
    s = x[~x.index.duplicated()].sort_index()
    return s.reindex(s.index.union(wdates)).ffill().reindex(wdates)


def main():
    m = load_market()
    w = m.resample("W-FRI").last()
    w = w[w.index >= "2005-01-01"]
    wdates = w.index
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    px = px[px > 0]
    pw = {c: px[c].resample("W-FRI").last().reindex(wdates).ffill() for c in INDICES if c in px.columns}

    extra = {}
    fp = os.path.join(CACHE_DIR, "margin_full.csv")
    if os.path.exists(fp):
        mg = pd.read_csv(fp, parse_dates=["trade_date"])
        extra["margin"] = mg.groupby("trade_date")["rzye"].sum()
    fp = os.path.join(DATA_DIR, "alt_shibor.csv")
    if os.path.exists(fp):
        extra["shibor3m"] = pd.to_numeric(pd.read_csv(fp, parse_dates=["date"]).set_index("date")["3m"], errors="coerce")
    fp = os.path.join(DATA_DIR, "alt_macro_m2.csv")
    if os.path.exists(fp):
        s = pd.read_csv(fp)
        s["date"] = pd.to_datetime(s["month"].astype(str), format="%Y%m") + pd.offsets.MonthEnd(0)
        extra["m2_yoy"] = pd.to_numeric(s.set_index("date")["m2_yoy"], errors="coerce")
        extra["m1_yoy"] = pd.to_numeric(s.set_index("date")["m1_yoy"], errors="coerce")
    fp = os.path.join(ROOT, "web", "sentiment.js")
    if os.path.exists(fp):
        raw = open(fp, encoding="utf-8").read()
        k = raw.find("window.WAW.sentiment=")
        sd = json.loads(raw[k + len("window.WAW.sentiment="):].rstrip().rstrip(";"))
        extra["sent"] = pd.Series(sd["score"], index=pd.to_datetime(sd["dates"]))

    fr = {}
    for sid in ["DGS10", "DFII10", "DTWEXBGS", "VIXCLS", "BAMLH0A0HYM2", "FEDFUNDS", "INDPRO", "PCOPPUSDM"]:
        rows = fred.series(sid)
        if rows:
            s = pd.Series({pd.Timestamp(d): (np.nan if v == "." else float(v)) for d, v in rows.items()}).sort_index()
            fr[sid] = to_weekly(s, wdates)

    # 政策事件：方向 × 指数衰减
    ev = pd.read_csv(EVENTS_CSV, parse_dates=["date"])
    ev["dir"] = ev["type"].map(EVENT_DIR).fillna(0.0)
    daily = ev.groupby("date")["dir"].sum()
    daily = daily.reindex(daily.index.union(wdates)).fillna(0.0).reindex(wdates).fillna(0.0)
    pol_f = daily.ewm(halflife=8).mean()
    pol_s = daily.ewm(halflife=26).mean()

    market = [
        ("POL_f", "POL", "fast", pol_f, +1),
        ("POL_s", "POL", "slow", pol_s, +1),
        ("cap_amt", "CAP", "fast", w["amount"].rolling(4).mean() / w["amount"].rolling(52).mean() - 1, +1),
        ("bas_pe", "BAS", "fast", w["pe_median"], -1),
        ("bas_pb", "BAS", "fast", w["pb_median"], -1),
        ("sen_turn", "SEN", "fast", w["turnover_median"], -1),
        ("sen_up", "SEN", "fast", w["up_ratio"].rolling(4).mean(), +1),
        ("bas_pe_s", "BAS", "slow", w["pe_median"], -1),
        ("bas_pb_s", "BAS", "slow", w["pb_median"], -1),
    ]
    if "margin" in extra:
        mg = to_weekly(extra["margin"], wdates)
        market.append(("cap_margin", "CAP", "fast", mg / mg.shift(4) - 1, +1))
    if "shibor3m" in extra:
        sh = to_weekly(extra["shibor3m"], wdates)
        market.append(("cap_shibor", "CAP", "fast", sh - sh.shift(4), -1))
    if "sent" in extra:
        market.append(("sen_sent", "SEN", "fast", to_weekly(extra["sent"], wdates), +1))
    if "m2_yoy" in extra:
        market.append(("cap_m2", "CAP", "slow", to_weekly(extra["m2_yoy"], wdates), +1))
    if "m1_yoy" in extra:
        market.append(("cap_m1", "CAP", "slow", to_weekly(extra["m1_yoy"], wdates), +1))
    if "DGS10" in fr:
        market.append(("glb_dgs10", "GLB", "fast", fr["DGS10"] - fr["DGS10"].shift(4), -1))
    if "DFII10" in fr:
        market.append(("glb_real", "GLB", "fast", fr["DFII10"] - fr["DFII10"].shift(4), -1))
    if "DTWEXBGS" in fr:
        market.append(("glb_dxy", "GLB", "fast", fr["DTWEXBGS"] - fr["DTWEXBGS"].shift(4), -1))
    if "VIXCLS" in fr:
        market.append(("glb_vix", "GLB", "fast", fr["VIXCLS"], -1))
    if "BAMLH0A0HYM2" in fr:
        market.append(("glb_hy", "GLB", "fast", fr["BAMLH0A0HYM2"] - fr["BAMLH0A0HYM2"].shift(4), -1))
    if "FEDFUNDS" in fr:
        market.append(("glb_ff", "GLB", "slow", fr["FEDFUNDS"], -1))
    if "INDPRO" in fr:
        market.append(("glb_ind", "GLB", "slow", fr["INDPRO"] / fr["INDPRO"].shift(52) - 1, +1))
    if "PCOPPUSDM" in fr:
        market.append(("glb_cu", "GLB", "slow", fr["PCOPPUSDM"] / fr["PCOPPUSDM"].shift(52) - 1, +1))

    nm = {}
    for iid, dim, freq, s, d in market:
        nm[iid] = (dim, freq, zscore_pct(s, 156 if freq == "fast" else 260) * d)

    def dim_series(norm, dim, freq):
        cols = [v for (dd, ff, v) in norm.values() if dd == dim and ff == freq]
        if not cols:
            return None
        return pd.concat(cols, axis=1).mean(axis=1, skipna=True)

    mkt = {(dim, freq): dim_series(nm, dim, freq) for dim in DIMS for freq in ("fast", "slow")}
    val_pct = w["pe_median"].rolling(520, min_periods=156).rank(pct=True)

    def build_index(name, s):
        ret = s.pct_change()
        vol = ret.rolling(13).std() * np.sqrt(52)
        tec = {}
        for iid, ser, d in [
            ("tec_mom", s / s.shift(13) - 1, +1),
            ("tec_ma", s / s.rolling(52).mean() - 1, +1),
            ("tec_vol", vol, -1),
            ("tec_dd", s / s.rolling(156).max() - 1, +1),
        ]:
            tec[iid] = ("TEC", "fast", zscore_pct(ser, 156) * d)
        fast = {}
        for dim in DIMS:
            fast[dim] = dim_series(tec, "TEC", "fast") if dim == "TEC" else mkt[(dim, "fast")]
        slow = {dim: mkt[(dim, "slow")] for dim in DIMS}
        fser = pd.concat([v for v in fast.values() if v is not None], axis=1).mean(axis=1, skipna=True)
        sser = pd.concat([v for v in slow.values() if v is not None], axis=1).mean(axis=1, skipna=True)
        cser = pd.concat([fser, sser], axis=1).mean(axis=1, skipna=True)
        conflict = (fser - sser).abs()
        _fwd60 = s.shift(-12) / s - 1
        _df = pd.concat([cser, _fwd60], axis=1).dropna()
        ic60 = None if len(_df) <= 52 else round(float(_df.iloc[:, 0].corr(_df.iloc[:, 1], method="spearman")), 3)
        cov_cols = [v.notna() for v in list(fast.values()) + list(slow.values()) if v is not None]
        cov = pd.concat(cov_cols, axis=1).sum(axis=1) / (len(DIMS) * 2)

        mom = s / s.shift(13) - 1
        vpct = vol.rolling(156, min_periods=52).rank(pct=True)

        def state_at(i):
            v, mo = val_pct.iloc[i], mom.iloc[i]
            if np.isnan(v) or np.isnan(mo):
                return None
            if v < 0.4:
                return "修复" if mo > 0 else "收缩"
            return "扩张" if mo > 0 else "回落"

        states = pd.Series([state_at(i) for i in range(len(wdates))], index=wdates)
        cur_state = states.dropna().iloc[-1]
        idx_dates = states[states == cur_state].index

        dist, fan = {}, {q: [] for q in ("10", "25", "50", "75", "90")}
        daily = px[name].astype(float)
        didx = daily.index
        for hk, hw in HZ.items():
            vals, dds = [], []
            for d in idx_dates:
                i = s.index.get_loc(d)
                if i + hw >= len(s) or not (s.iloc[i] > 0):
                    continue
                vals.append(float(s.iloc[i + hw] / s.iloc[i] - 1))
                dds.append(float((s.iloc[i + 1:i + hw + 1] / s.iloc[i] - 1).min()))
            vals = [x for x in vals if not np.isnan(x)]
            dds = [x for x in dds if not np.isnan(x)]
            if vals:
                v = np.array(vals)
                q = lambda p: round(float(np.quantile(v, p)) * 100, 1)
                dist[hk] = dict(n=len(v), med=q(.5), mean=round(float(v.mean()) * 100, 1),
                                p10=q(.1), p25=q(.25), p75=q(.75), p90=q(.9),
                                win=round(float((v > 0).mean()) * 100, 1),
                                dd=round(float(np.median(dds)) * 100, 1) if dds else None)
            else:
                dist[hk] = None
        for j in range(1, 121):
            vals = []
            for d in idx_dates:
                pos = didx.searchsorted(d)
                if pos + j >= len(didx) or not (daily.iloc[pos] > 0):
                    continue
                vals.append(float(daily.iloc[pos + j] / daily.iloc[pos] - 1))
            for q in fan:
                fan[q].append(round(float(np.quantile(vals, int(q) / 100)) * 100, 2) if vals else None)

        def dims_at(i):
            return ({k: (None if v is None or pd.isna(v.iloc[i]) else round(float(v.iloc[i]), 2)) for k, v in fast.items()},
                    {k: (None if v is None or pd.isna(v.iloc[i]) else round(float(v.iloc[i]), 2)) for k, v in slow.items()})

        cur_fast, cur_slow = dims_at(-1)
        prev_fast, _ = dims_at(-2)
        avg_fast = {}
        for k, v in fast.items():
            if v is None:
                avg_fast[k] = None
            else:
                tail = v.iloc[max(0, len(v) - 52):].dropna()
                avg_fast[k] = None if not len(tail) else round(float(tail.mean()), 2)

        def score_at(i):
            F, S, C = fser.iloc[i], sser.iloc[i], cser.iloc[i]
            return dict(fast=None if pd.isna(F) else round(float(F), 2),
                        slow=None if pd.isna(S) else round(float(S), 2),
                        combined=None if pd.isna(C) else round(float(C), 2),
                        conflict=None if pd.isna(conflict.iloc[i]) else round(float(conflict.iloc[i]), 2),
                        coverage=round(float(cov.iloc[i]), 2))

        def dim_items(norm, dim, freq):
            items = [(iid, v) for (iid, (dd, ff, v)) in norm.items() if dd == dim and ff == freq]
            if not items:
                return []
            n = len(items)
            out = []
            for iid, v in items:
                val = v.iloc[-1]
                if pd.isna(val):
                    continue
                out.append(dict(id=iid, name=LABELS.get(iid, iid), z=round(float(val), 2),
                                w=round(1.0 / n, 3), contrib=round(float(val) / n, 3)))
            return out

        detail = {dim: dict(fast=dim_items(tec if dim == "TEC" else nm, dim, "fast"),
                            slow=dim_items(nm, dim, "slow")) for dim in DIMS}

        return dict(key=name, name=name, detail=detail, ic60=ic60, state=dict(
            key=cur_state,
            val_pct=None if pd.isna(val_pct.iloc[-1]) else round(float(val_pct.iloc[-1]) * 100),
            mom13=None if pd.isna(mom.iloc[-1]) else round(float(mom.iloc[-1]) * 100, 1),
            vol_pct=None if pd.isna(vpct.iloc[-1]) else round(float(vpct.iloc[-1]) * 100)),
            scores=score_at(-1), dims=dict(fast=cur_fast, slow=cur_slow),
            radar=dict(cur=cur_fast, prev=prev_fast, avg=avg_fast),
            dist=dist, fan=fan, n_state=int(len(idx_dates)),
            series=dict(fast=fser, slow=sser, combined=cser))

    built = [build_index(name, pw[name]) for name in INDICES if name in pw]

    def rank_actions(score_key):
        n = len(built)
        order = sorted(built, key=lambda x: (x["scores"][score_key] is None, -(x["scores"][score_key] or -9)))
        out = []
        for i, it in enumerate(order):
            v = it["scores"][score_key] or 0
            act = "超配" if v > 0.2 else ("低配" if v < -0.2 else "中性")
            d60 = it["dist"].get("60") or {}
            out.append(dict(key=it["key"], name=it["name"], score=it["scores"][score_key],
                            rank=i + 1, action=act, med60=d60.get("med"), win60=d60.get("win"),
                            ratio=None if not d60 or d60.get("med") is None or not d60.get("p10")
                            else round(d60["med"] / max(abs(d60["p10"]), 1.0), 2)))
        return out

    strat = rank_actions("slow")
    tact = rank_actions("fast")
    strat_by = {r["key"]: r for r in strat}
    tact_by = {r["key"]: r for r in tact}

    indices = []
    for it in built:
        st, ta = strat_by[it["key"]], tact_by[it["key"]]
        indices.append(dict(
            key=it["key"], name=it["name"], state=it["state"], scores=it["scores"], detail=it["detail"], ic60=it["ic60"],
            dims=it["dims"], radar=it["radar"], dist=it["dist"], fan=it["fan"], n_state=it["n_state"],
            strategy=dict(score=st["score"], rank=st["rank"], action=st["action"]),
            tactic=dict(score=ta["score"], rank=ta["rank"], action=ta["action"]),
        ))

    base = next(x for x in built if x["key"] == "沪深300")
    combo = base["series"]["combined"]
    hsi = pw["沪深300"]
    ret = hsi.pct_change()
    bands = [("极弱", -9, -0.4), ("偏弱", -0.4, -0.15), ("中性", -0.15, 0.15), ("偏强", 0.15, 0.4), ("极强", 0.4, 9)]
    ev_bands = []
    fwd_by_h = {hk: hsi.shift(-hw) / hsi - 1 for hk, hw in HZ.items()}
    for label, lo, hi in bands:
        row = dict(label=label, lo=lo, hi=hi, h={})
        for hk, fwd in fwd_by_h.items():
            df = pd.concat([combo, fwd], axis=1).dropna()
            df.columns = ["s", "f"]
            sel = df[(df["s"] >= lo) & (df["s"] < hi)]["f"]
            row["h"][hk] = None if len(sel) < 10 else dict(
                n=int(len(sel)), mean=round(float(sel.mean()) * 100, 1),
                med=round(float(sel.median()) * 100, 1),
                win=round(float((sel > 0).mean()) * 100, 1))
        ev_bands.append(row)
    cur_band = next((b["label"] for b in ev_bands if b["lo"] <= (base["scores"]["combined"] or 0) < b["hi"]), None)

    # 规则净值：综合分 >=0 持有沪深300，否则空仓（用上周末信号）
    pos = (combo >= 0).shift(1)
    rule_ret = (ret * pos).dropna()
    bench = ret.reindex(rule_ret.index).dropna()
    def perf(x):
        if not len(x):
            return None
        nav = (1 + x).cumprod()
        years = len(x) / 52.0
        cagr = nav.iloc[-1] ** (1 / years) - 1 if years > 0 else None
        vol = x.std() * np.sqrt(52)
        sharpe = (x.mean() * 52) / vol if vol > 0 else None
        dd = (nav / nav.cummax() - 1).min()
        return dict(cagr=round(float(cagr) * 100, 1), sharpe=round(float(sharpe), 2),
                    mdd=round(float(dd) * 100, 1), n=int(len(x)))
    rule = dict(stats=dict(strategy=perf(rule_ret), benchmark=perf(bench)))
    tail = rule_ret.index[-260:]
    rule["dates"] = [d.strftime("%Y-%m-%d") for d in tail]
    rule["strategy"] = [round(float(x), 3) for x in ((1 + rule_ret).cumprod().reindex(tail) /
                                                      (1 + rule_ret).cumprod().reindex(tail).iloc[0] - 1)]
    rule["benchmark"] = [round(float(x), 3) for x in ((1 + bench).cumprod().reindex(tail) /
                                                       (1 + bench).cumprod().reindex(tail).iloc[0] - 1)]
    ic_by_h = {}
    for hk, fwd in fwd_by_h.items():
        df = pd.concat([combo, fwd], axis=1).dropna()
        ic_by_h[hk] = None if len(df) < 52 else round(float(df.iloc[:, 0].corr(df.iloc[:, 1], method="spearman")), 3)
    evidence = dict(bands=ev_bands, current_band=cur_band, rule=rule, ic_by_h=ic_by_h,
                    weights=dict(within="维度内指标等权", across="快频六维等权、慢频四维等权", combo="快频与慢频各 50%"))
    fwd = pw["沪深300"].shift(-12) / pw["沪深300"] - 1
    pairs = pd.concat([combo, fwd], axis=1).dropna()
    pairs.columns = ["s", "f"]
    ic = pairs["s"].corr(pairs["f"], method="spearman") if len(pairs) > 52 else None
    oos = []
    start = 260
    while start + 52 <= len(pairs):
        te = pairs.iloc[start:start + 52]
        if len(te) > 12:
            oos.append(float(te["s"].corr(te["f"], method="spearman")))
        start += 52
    hist = combo[combo.index >= combo.index[-1] - pd.Timedelta(days=365 * 3)]

    cur = next(x for x in indices if x["key"] == "沪深300")
    slow_score = built[0]["scores"]["slow"]
    strat_action = "超配" if (slow_score or 0) > 0.2 else ("低配" if (slow_score or 0) < -0.2 else "中性")
    d60 = cur["dist"].get("60") or {}
    strategy = dict(score=slow_score, action=strat_action,
                    med60=d60.get("med"), win60=d60.get("win"))
    payload = dict(
        asof=m.index[-1].strftime("%Y-%m-%d"),
        indices=indices, strategy=strategy, evidence=evidence,
        rank_strategy=strat, rank_tactic=tact,
        history=dict(dates=[d.strftime("%Y-%m-%d") for d in hist.index],
                     combined=[None if pd.isna(x) else round(float(x), 2) for x in hist.values]),
        diagnostics=dict(ic=None if ic is None or np.isnan(ic) else round(float(ic), 3),
                         ic_oos_mean=None if not oos else round(float(np.nanmean(oos)), 3),
                         ic_oos_std=None if not oos else round(float(np.nanstd(oos)), 3),
                         n_oos=len(oos), n=len(pairs)),
        method=dict(horizons=list(HZ.keys()), dims=DIM_CN),
    )
    def clean(o):
        if isinstance(o, dict):
            return {k: clean(v) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return [clean(v) for v in o]
        if isinstance(o, pd.Series):
            return [clean(v) for v in o.tolist()]
        if isinstance(o, (np.floating,)):
            return float(o)
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.bool_,)):
            return bool(o)
        return o

    with open(OUT, "w", encoding="utf-8") as f:
        f.write("/* generated by src/build_sixdim.py */\n")
        f.write("window.WAW.sixdim=")
        json.dump(clean(payload), f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")
    print("六维 %s：沪深300 状态 %s，综合 %.2f（快 %.2f / 慢 %.2f），冲突 %.2f，覆盖 %.0f%%" % (
        payload["asof"], cur["state"]["key"], cur["scores"]["combined"] or 0,
        cur["scores"]["fast"] or 0, cur["scores"]["slow"] or 0,
        cur["scores"]["conflict"] or 0, cur["scores"]["coverage"] * 100))
    print("战略:", " > ".join("%s %s(%.2f)" % (r["name"], r["action"], r["score"] or 0) for r in strat))
    print("战术:", " > ".join("%s %s(%.2f)" % (r["name"], r["action"], r["score"] or 0) for r in tact))
    d = payload["diagnostics"]
    print("诊断 IC: all=%s oos=%s±%s" % (d["ic"], d["ic_oos_mean"], d["ic_oos_std"]))
    print("→ %s（%.0f KB）" % (OUT, os.path.getsize(OUT) / 1024))


if __name__ == "__main__":
    main()
