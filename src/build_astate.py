# -*- coding: utf-8 -*-
"""A股「当前观察」→ web/astate.js

1. 状态：沿用温度计的四个维度（技术/基本/资金/情绪），输出当前状态与历史序列
2. 条件历史模拟：找历史上状态最相似的交易日（按 60 日做非重叠抽稀），
   统计各指数 20/60/120 日前向收益的经验分布（加权分位数）
3. 性价比：60 日中位收益 ÷ |P10|（收益回撤比）
"""
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, CACHE_DIR  # noqa: E402

OUT = os.path.join(ROOT, "web", "astate.js")
WIN = 1250
INDICES = ["沪深300", "中证500", "中证1000", "中证2000", "创业板指", "科创50"]
HORIZONS = [20, 60, 120]
SIGMA = 25.0          # 状态距离的高斯核带宽（分位点单位）；过小会让最近的单日主导分布
THIN = 60             # 邻居最小间隔（交易日），避免前向窗口重叠
EXCLUDE = 120         # 最近 120 个交易日不参与匹配（避开当前这一轮）
MAXN = 90             # 最多保留的邻居数
FAN_DAYS = 120


def _pct(df):
    return df.rolling(WIN, min_periods=250).rank(pct=True) * 100


def load_dims():
    m = pd.read_parquet(os.path.join(CACHE_DIR, "market_daily.parquet"))
    m["date"] = pd.to_datetime(m["date"])
    pre = os.path.join(CACHE_DIR, "market_daily_pre2016.parquet")
    if os.path.exists(pre):
        p = pd.read_parquet(pre)
        p["date"] = pd.to_datetime(p["date"])
        p["total_mv"] = pd.to_numeric(p["total_mv"], errors="coerce") / 1e4
        keep = [c for c in m.columns if c in p.columns]
        m = pd.concat([p[keep], m], ignore_index=True).drop_duplicates("date")
    m = m.sort_values("date").set_index("date")

    tech = _pct(m["above200_ratio"] * 100)
    fund = _pct(m["pe_median"])
    flow_amt = _pct(m["amount"] / (m["total_mv"] * 1e4) * 100)
    fp = os.path.join(CACHE_DIR, "margin_full.csv")
    if os.path.exists(fp):
        mg = pd.read_csv(fp, parse_dates=["trade_date"])
        rz = mg.groupby("trade_date")["rzye"].sum()
        flow_m = _pct((rz / (m["total_mv"] * 1e4) * 100).reindex(m.index))
        flow = pd.concat([flow_amt, flow_m], axis=1).mean(axis=1)
    else:
        flow = flow_amt

    sent = None
    sp = os.path.join(ROOT, "web", "sentiment.js")
    if os.path.exists(sp):
        raw = open(sp, encoding="utf-8").read()
        k = raw.find("window.WAW.sentiment=")
        sd = json.loads(raw[k + len("window.WAW.sentiment="):].rstrip().rstrip(";"))
        sent = pd.Series(sd["score"], index=pd.to_datetime(sd["dates"])).reindex(m.index).ffill()

    parts = {"技术面": tech, "基本面": fund, "资金面": flow}
    if sent is not None:
        parts["情绪面"] = sent
    df = pd.DataFrame(parts)
    return df


def wq(vals, ws, q):
    v = np.asarray(vals, dtype=float)
    w = np.asarray(ws, dtype=float)
    o = np.argsort(v)
    v, w = v[o], w[o]
    cw = np.cumsum(w) / np.sum(w)
    return float(np.interp(q, cw, v))


def main():
    dims = load_dims()
    score = dims.mean(axis=1, skipna=True).dropna()
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")

    ok = dims.dropna().index.intersection(px.index)
    ok = ok[score.reindex(ok).notna()]
    cur = ok[-1]
    cur_state = dims.loc[cur].values.astype(float)

    # 候选日：全部维度齐全，且不在最近 EXCLUDE 个交易日内
    cand = ok[:-EXCLUDE] if len(ok) > EXCLUDE else ok[:0]
    dist = np.sqrt(((dims.loc[cand].values.astype(float) - cur_state) ** 2).sum(axis=1))
    order = np.argsort(dist)
    pos = {d: i for i, d in enumerate(ok)}
    picked = []
    for k in order:
        d = cand[k]
        if any(abs(pos[d] - pos[p]) < THIN for p in picked):
            continue
        picked.append(d)
        if len(picked) >= MAXN:
            break
    picked = sorted(picked)
    w = np.exp(-0.5 * (dist[[cand.get_loc(d) for d in picked]] / SIGMA) ** 2)
    w = w / w.sum()
    n_eff = float(1.0 / np.sum(w ** 2))   # 有效样本数（权重平方和倒数）

    def stats(idx, h):
        vals, ws, dds = [], [], []
        s = px[idx].astype(float)
        for d, wt in zip(picked, w):
            i = s.index.get_loc(d)
            if i + h >= len(s):
                continue
            p0 = s.iloc[i]
            if not (p0 > 0):
                continue
            vals.append(float(s.iloc[i + h] / p0 - 1))
            ws.append(float(wt))
            dds.append(float((s.iloc[i + 1:i + h + 1] / p0 - 1).min()))
        if not vals:
            return None
        ww = np.array(ws) / np.sum(ws)
        win = float(np.sum(ww[np.array(vals) > 0]))
        return dict(
            n=len(vals),
            med=round(wq(vals, ws, .5) * 100, 1),
            mean=round(float(np.average(vals, weights=ws)) * 100, 1),
            p10=round(wq(vals, ws, .1) * 100, 1),
            p25=round(wq(vals, ws, .25) * 100, 1),
            p75=round(wq(vals, ws, .75) * 100, 1),
            p90=round(wq(vals, ws, .9) * 100, 1),
            win=round(win * 100, 1),
            dd=round(wq(dds, ws, .5) * 100, 1),
        )

    indices = []
    for name in INDICES:
        if name not in px.columns:
            continue
        s = px[name].astype(float)
        # 扇形：以邻居路径的加权分位数展开
        fan = {str(q): [] for q in (10, 25, 50, 75, 90)}
        for j in range(1, FAN_DAYS + 1):
            vals, ws = [], []
            for d, wt in zip(picked, w):
                i = s.index.get_loc(d)
                if i + j >= len(s):
                    continue
                p0 = s.iloc[i]
                if not (p0 > 0):
                    continue
                vals.append(float(s.iloc[i + j] / p0 - 1))
                ws.append(float(wt))
            if not vals:
                for q in fan:
                    fan[q].append(None)
                continue
            for q in (10, 25, 50, 75, 90):
                fan[str(q)].append(round(wq(vals, ws, q / 100) * 100, 2))
        indices.append(dict(
            key=name, name=name,
            dist={str(h): stats(name, h) for h in HORIZONS},
            fan=fan,
        ))

    rank = []
    for it in indices:
        d60 = it["dist"]["60"]
        if not d60:
            continue
        ratio = d60["med"] / max(abs(d60["p10"]), 1.0)
        rank.append(dict(key=it["key"], name=it["name"], ratio=round(ratio, 2),
                         med=d60["med"], win=d60["win"], p10=d60["p10"]))
    rank.sort(key=lambda x: -x["ratio"])

    top = np.argsort(-w)[:5]
    similar = []
    for k in top:
        d = picked[int(k)]
        s = px["沪深300"].astype(float)
        i = s.index.get_loc(d)
        f60 = (s.iloc[i + 60] / s.iloc[i] - 1) * 100 if i + 60 < len(s) else None
        similar.append(dict(date=d.strftime("%Y-%m-%d"),
                            dist=round(float(dist[cand.get_loc(d)]), 1),
                            fwd60=None if f60 is None else round(float(f60), 1)))

    sc = score.reindex(ok)
    pct = float((sc < sc.iloc[-1]).mean() * 100)
    hist = sc[sc.index >= sc.index[-1] - pd.Timedelta(days=365 * 3)]

    payload = dict(
        asof=cur.strftime("%Y-%m-%d"),
        state=dict(
            score=round(float(sc.iloc[-1]), 1),
            pct=round(pct),
            dims={k: (None if pd.isna(dims.loc[cur, k]) else round(float(dims.loc[cur, k]), 1))
                  for k in dims.columns},
            hist=[round(float(x), 1) for x in hist.values],
            hist_dates=[d.strftime("%Y-%m-%d") for d in hist.index],
        ),
        similar=similar,
        indices=indices,
        rank=rank,
        method=dict(sigma=SIGMA, thin=THIN, exclude=EXCLUDE, n=len(picked),
                    n_eff=round(n_eff, 1), horizons=HORIZONS),
    )
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("/* generated by src/build_astate.py */\n")
        f.write("window.WAW.astate=")
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")
    print("状态 %.1f（历史 %.0f%% 分位）· 邻居 %d 个 → %s（%.0f KB）" %
          (payload["state"]["score"], payload["state"]["pct"], len(picked), OUT,
           os.path.getsize(OUT) / 1024))
    for it in indices:
        d = it["dist"]["60"]
        if d:
            print("  %-6s 60日 中位 %+.1f%% 胜率 %.0f%% P10 %+.1f%% n=%d" %
                  (it["name"], d["med"], d["win"], d["p10"], d["n"]))
    print("性价比：" + " > ".join("%s %.2f" % (r["name"], r["ratio"]) for r in rank))


if __name__ == "__main__":
    main()
