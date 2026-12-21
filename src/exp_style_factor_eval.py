# -*- coding: utf-8 -*-
"""L2 风格因子的文献式评估（离线，只读，不改 web/）。

内容：
  A. 因子 IC：RPS(52) / 低波(13) / 距3年高点，及组合、对 RPS 的增量
  B. 信号组合：RPS → RPS+VOL → RPS+VOL+DD → +TSMOM → +波动率目标
  C. 参数网格稳健性（RPS 26/39/52、VOL 13/26、DD 104/156/208、缓冲 3/4/5）
  D. 子样本（2016-19 / 2020-22 / 2023-26）
  E. 统计检验：Deflated Sharpe Ratio、CSCV PBO
"""
import os
import sys
import json
import itertools
import numpy as np
import pandas as pd
from scipy.stats import norm

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import build_alloc as BA  # noqa: E402
import exp_gate_variants as E  # noqa: E402

EQ = BA.EQ
UNIVERSE = EQ + list(BA.ALT) + ["白银"]
CASH = "短融"


def load_all():
    wd, pw, prem20, cash_r = E.build_universe()
    E.CASH_R = cash_r
    return wd, pw, prem20, cash_r


def factors(pw, rps_n=52, vol_n=13, dd_n=156):
    u = UNIVERSE
    ret = pw[u].pct_change()
    rps = pw[u].pct_change(rps_n).rank(axis=1, pct=True) - 0.5
    dd = pw[u] / pw[u].rolling(dd_n, min_periods=52).max() - 1
    vol = ret.rolling(vol_n).std() * np.sqrt(52)
    return {
        "rps": BA.cs_z(rps),
        "vol": BA.cs_z(vol) * -1,
        "dd": BA.cs_z(dd),
    }, {"rps": rps, "vol": vol, "dd": dd}


def comp(F, keys):
    parts = [F[k] for k in keys]
    tot = cnt = None
    for p in parts:
        tot = p.fillna(0) if tot is None else tot + p.fillna(0)
        cnt = p.notna().astype(int) if cnt is None else cnt + p.notna().astype(int)
    score = tot / cnt.replace(0, np.nan)
    score[cnt < len(keys)] = np.nan
    score = score.where(score.notna().sum(axis=1) >= 5)
    return score


def weights(score, top_n=2, buf=4, tsmom_ok=None, qdii_blocked=None):
    s = score.copy()
    if qdii_blocked is not None:
        s.loc[qdii_blocked, "纳指ETF"] = np.nan
    if tsmom_ok is not None:
        s = s.where(tsmom_ok)
    rank = s.rank(axis=1, ascending=False)
    cur, holds = [], []
    for d in s.index:
        avail = rank.loc[d].dropna()
        if len(avail) >= 1:
            cur = [c for c in cur if c in avail.index and avail[c] <= buf]
            for c in avail.sort_values().index:
                if len(cur) >= top_n:
                    break
                if c not in cur:
                    cur.append(c)
        holds.append(list(cur))
    hold = pd.DataFrame(0.0, index=s.index, columns=UNIVERSE)
    for d, hs in zip(s.index, holds):
        for c in hs:
            hold.loc[d, c] = 1.0
    return hold.div(hold.sum(axis=1).replace(0, np.nan), axis=0).shift(1)


def effective_weights(w, gate=None, eq_cols=None, vt=None):
    """返回 (资产权重 DataFrame, 现金权重)。gate: 0/1 闸门；vt: 0~1 权益缩放。"""
    wa = w.fillna(0).copy()
    blocked = pd.Series(0.0, index=w.index)
    if eq_cols:
        g = pd.Series(1.0, index=w.index) if gate is None else gate.reindex(w.index).fillna(0.0)
        if vt is not None:
            g = g * vt.reindex(w.index).fillna(1.0)
        for c in eq_cols:
            blocked = blocked + w[c].fillna(0) * (1 - g)
            wa[c] = w[c].fillna(0) * g
    cash = (1 - wa.sum(axis=1)).clip(lower=0).fillna(0)
    return wa, cash


def port_stats(pw, w, gate=None, eq_cols=None, vt=None, start=None):
    ret = pw.pct_change()
    wa, cash = effective_weights(w, gate, eq_cols, vt)
    allw = wa.copy()
    allw[CASH] = cash
    turn = allw.diff().abs().sum(axis=1) / 2
    cash_r = E.CASH_R.reindex(allw.index).fillna(0)
    port = (wa * ret.reindex(allw.index)).sum(axis=1) + cash * cash_r - turn * BA.COST * 2
    port = port.dropna()
    if start is not None:
        port = port[port.index >= start]
    return port, turn.reindex(port.index)


# ---------- A. 因子 IC ----------
def rank_ic(f, fwd):
    out = {}
    for d in f.index:
        a = f.loc[d]
        b = fwd.loc[d]
        m = a.notna() & b.notna()
        if m.sum() >= 4:
            out[d] = a[m].rank().corr(b[m].rank())
    return pd.Series(out)


def ic_summary(ic):
    ic = ic.dropna()
    n = len(ic)
    if n < 5:
        return None
    m = ic.mean()
    s = ic.std()
    return dict(n=n, ic=round(m, 4), icir=round(m / s, 2) if s else None,
                t=round(m / s * np.sqrt(n), 2) if s else None,
                pos=round((ic > 0).mean() * 100, 1))


# ---------- DSR ----------
def deflated_sharpe(returns, n_trials, ann=52):
    r = returns.dropna().values
    T = len(r)
    if T < 20 or r.std() == 0:
        return None
    sr = r.mean() / r.std(ddof=1)          # 周度 SR
    s = pd.Series(r)
    sk = s.skew()
    ku = s.kurtosis() + 3.0
    V = (1 - sk * sr + (ku - 1) / 4.0 * sr ** 2) / (T - 1)
    sr0 = np.sqrt(V) * ((1 - 0.5772156649) * norm.ppf(1 - 1.0 / n_trials)
                        + 0.5772156649 * norm.ppf(1 - 1.0 / (n_trials * np.e)))
    z = (sr - sr0) / np.sqrt(V)
    return dict(sr_ann=round(sr * np.sqrt(ann), 2), dsr=round(float(norm.cdf(z)), 3),
                z=round(float(z), 2), skew=round(float(sk), 2), kurt=round(float(ku), 2))


# ---------- E. CSCV PBO ----------
def cscv_pbo(R, S=10):
    """R: T×N 收益矩阵（numpy）。返回 PBO。"""
    T, N = R.shape
    blocks = np.array_split(np.arange(T), S)
    combos = list(itertools.combinations(range(S), S // 2))
    below = 0
    cnt = 0
    for is_idx in combos:
        oos_idx = [i for i in range(S) if i not in is_idx]
        r_is = np.concatenate([R[b] for b in [blocks[i] for i in is_idx]])
        r_oos = np.concatenate([R[b] for b in [blocks[i] for i in oos_idx]])
        mu = r_is.mean(0); sd = r_is.std(0)
        sr_is = np.where(sd > 0, mu / sd, -np.inf)
        best = int(np.argmax(sr_is))
        mu2 = r_oos.mean(0); sd2 = r_oos.std(0)
        sr_oos = np.where(sd2 > 0, mu2 / sd2, -np.inf)
        rank = pd.Series(sr_oos).rank(pct=True).values
        if rank[best] <= 0.5:
            below += 1
        cnt += 1
    return below / max(cnt, 1)


def main():
    wd, pw, prem20, cash_r = load_all()
    ret = pw.pct_change()
    F, raw = factors(pw)
    fwd1 = ret.shift(-1).reindex(wd)
    fwd4 = ret.shift(-4).reindex(wd)
    qb = (prem20.shift(1) > BA.QDII_PREM_TH).reindex(wd).fillna(False)

    print("=== A. 因子 IC（8 资产截面，rank IC） ===")
    out_ic = {}
    for nm, f in [("RPS(52周)", F["rps"]), ("低波(13周，取负)", F["vol"]), ("距3年高点", F["dd"]),
                  ("三因子等权", comp(F, ["rps", "vol", "dd"]))]:
        for h, fwd in [(1, fwd1), (4, fwd4)]:
            ic = rank_ic(f, fwd)
            s = ic_summary(ic)
            out_ic[f"{nm}/h{h}"] = s
            print("  %-16s 未来%d周: IC %s  ICIR %s  t %s  正IC占比 %s%% (n=%s)" %
                  (nm, h, s["ic"], s["icir"], s["t"], s["pos"], s["n"]))

    # 因子间截面相关
    print("\n=== 因子横截面相关（各周平均） ===")
    for a, b in [("rps", "vol"), ("rps", "dd"), ("vol", "dd")]:
        cs = []
        for d in F[a].index:
            x = F[a].loc[d]; y = F[b].loc[d]
            m = x.notna() & y.notna()
            if m.sum() >= 4:
                cs.append(x[m].rank().corr(y[m].rank()))
        print("  %-4s ~ %-4s : %+.2f" % (a, b, np.nanmean(cs)))

    # 增量 IC：对 RPS 正交化后
    print("\n=== 控制 RPS 后的增量 IC ===")
    for nm in ("vol", "dd"):
        resid = F[nm].copy()
        for d in F["rps"].index:
            x = F["rps"].loc[d]; y = F[nm].loc[d]
            m = x.notna() & y.notna()
            if m.sum() >= 4:
                xx = np.vstack([np.ones(m.sum()), x[m].values]).T
                beta, *_ = np.linalg.lstsq(xx, y[m].values, rcond=None)
                resid.loc[d, m] = y[m].values - xx @ beta
        s = ic_summary(rank_ic(resid, fwd4))
        print("  %s | 控制 RPS 后 IC(未来4周): %s" % (nm, s if s else "样本不足"))

    # ---------- B. 信号组合 ----------
    tsmom26 = (pw.pct_change(26) > 0).reindex(wd)
    tsmom39 = (pw.pct_change(39) > 0).reindex(wd)
    vol300 = ret["沪深300"].rolling(13).std() * np.sqrt(52)
    vt = (12.0 / (vol300 * 100)).clip(0.3, 1.0).reindex(wd).fillna(1.0)

    g_fast = pd.read_parquet(os.path.join(BA.CACHE_DIR, "fast_hs300.parquet"))["fast"].reindex(wd)
    gate0 = (g_fast >= 0).astype(float).shift(1)
    START10 = wd[-1] - pd.Timedelta(days=365 * 10)
    print("  评估窗口：近10年（%s ~ %s）；全样本 %s ~" % (str(START10.date()), str(wd[-1].date()), str(wd[0].date())))

    print("\n=== B. 信号组合（L2 无闸门 / 加沪深300闸门） ===")
    print("%-28s | %8s %7s %7s | %8s %7s %7s | %7s" %
          ("配置", "年化", "夏普", "回撤", "年化", "夏普", "回撤", "换手/年"))
    combos = [
        ("f1 RPS", ["rps"], None, None),
        ("f2 RPS+VOL", ["rps", "vol"], None, None),
        ("f2b RPS+DD", ["rps", "dd"], None, None),
        ("f3 RPS+VOL+DD（现状）", ["rps", "vol", "dd"], None, None),
        ("f1+TSMOM", ["rps"], tsmom26, None),
        ("f3+TSMOM(26周)", ["rps", "vol", "dd"], tsmom26, None),
        ("f3+TSMOM(39周)", ["rps", "vol", "dd"], tsmom39, None),
        ("f3+VT(12%目标)", ["rps", "vol", "dd"], None, vt),
        ("f3+TSMOM+VT", ["rps", "vol", "dd"], tsmom26, vt),
    ]
    results = {}
    Rmat = []
    labels = []
    for label, keys, tsok, vtuse in combos:
        sc = comp(F, keys)
        w = weights(sc, tsmom_ok=tsok, qdii_blocked=qb)
        p_no, t_no = port_stats(pw, w, eq_cols=(EQ if vtuse is not None else None),
                                vt=vtuse, start=START10)
        p_g, t_g = port_stats(pw, w, gate=gate0, eq_cols=EQ, vt=vtuse, start=START10)
        a = BA.perf(p_no); b = BA.perf(p_g)
        results[label] = {"ungated": a, "gated": b,
                          "turn_no": round(float(t_no.mean() * 52), 1),
                          "turn_g": round(float(t_g.mean() * 52), 1)}
        print("%-28s | %+7.1f%% %7.2f %6.1f%% | %+7.1f%% %7.2f %6.1f%% | %6.1f" %
              (label, a["cagr"], a["sharpe"] or 0, a["mdd"], b["cagr"], b["sharpe"] or 0, b["mdd"],
               results[label]["turn_g"]))
        Rmat.append(p_g.reindex(wd))
        labels.append(label)

    # ---------- C. 参数网格稳健性 ----------
    print("\n=== C. 参数网格（三因子，无闸门） ===")
    rows = []
    grid_series = []
    grid = list(itertools.product([26, 39, 52], [13, 26], [104, 156, 208], [3, 4, 5]))
    for rn, vn, dn, bf in grid:
        Fg, _ = factors(pw, rps_n=rn, vol_n=vn, dd_n=dn)
        sc = comp(Fg, ["rps", "vol", "dd"])
        w = weights(sc, buf=bf, qdii_blocked=qb)
        p, _ = port_stats(pw, w, start=START10)
        st = BA.perf(p)
        rows.append((rn, vn, dn, bf, st["cagr"], st["sharpe"] or 0, st["mdd"]))
        grid_series.append(p.rename((rn, vn, dn, bf)))
    gdf = pd.DataFrame(rows, columns=["rps_n", "vol_n", "dd_n", "buf", "cagr", "sharpe", "mdd"])
    print("  N=%d ｜ 年化 中位 %.1f%% (p10 %.1f%%, p90 %.1f%%)" %
          (len(gdf), gdf.cagr.median(), gdf.cagr.quantile(.1), gdf.cagr.quantile(.9)))
    print("         ｜ 夏普 中位 %.2f (p10 %.2f, p90 %.2f)" %
          (gdf.sharpe.median(), gdf.sharpe.quantile(.1), gdf.sharpe.quantile(.9)))
    print("         ｜ 回撤 中位 %.1f%% (p10 %.1f%%, p90 %.1f%%)" %
          (gdf.mdd.median(), gdf.mdd.quantile(.1), gdf.mdd.quantile(.9)))
    cur = gdf[(gdf.rps_n == 52) & (gdf.vol_n == 13) & (gdf.dd_n == 156) & (gdf.buf == 4)]
    print("  现状参数(52/13/156/4): ", cur.to_dict("records"))

    # ---------- D. 子样本 ----------
    print("\n=== D. 子样本（当前配置 无闸门 / 有闸门） ===")
    for nm, s0, s1 in [("2016-12~2019-12", "2016-12-20", "2019-12-31"),
                       ("2020-01~2022-12", "2020-01-01", "2022-12-31"),
                       ("2023-01~2026-12", "2023-01-01", "2026-12-31")]:
        row = []
        for label, keys, tsok, vtuse in combos:
            sc = comp(F, keys)
            w = weights(sc, tsmom_ok=tsok, qdii_blocked=qb)
            pn, _ = port_stats(pw, w, eq_cols=(EQ if vtuse is not None else None), vt=vtuse)
            pg, _ = port_stats(pw, w, gate=gate0, eq_cols=EQ, vt=vtuse)
            a = BA.perf(pn[(pn.index >= s0) & (pn.index <= s1)])
            b = BA.perf(pg[(pg.index >= s0) & (pg.index <= s1)])
            row.append((label, a["cagr"], a["sharpe"] or 0, b["cagr"], b["sharpe"] or 0))
        print("  [%s]" % nm)
        for r in row:
            print("    %-26s 无闸门 %+6.1f%%/%4.2f ｜ 有闸门 %+6.1f%%/%4.2f" %
                  (r[0], r[1], r[2], r[3], r[4]))

    # ---------- E. DSR / PBO ----------
    print("\n=== E. 统计检验 ===")
    n_trials = len(grid) + len(combos)
    for label, keys, tsok, vtuse in combos:
        sc = comp(F, keys)
        w = weights(sc, tsmom_ok=tsok, qdii_blocked=qb)
        pg, _ = port_stats(pw, w, gate=gate0, eq_cols=EQ, vt=vtuse, start=START10)
        d = deflated_sharpe(pg, n_trials)
        print("  DSR(有闸门) %-24s SR %.2f → DSR %.3f (z %.2f)" % (label, d["sr_ann"], d["dsr"], d["z"]))
    G = pd.concat(grid_series, axis=1).dropna()
    try:
        pbo = cscv_pbo(G.values, S=10)
        print("  CSCV PBO（网格 %d 配置，S=10）: %.3f" % (G.shape[1], pbo))
    except Exception as e:
        print("  PBO 计算失败:", str(e)[:100])

    json.dump({"ic": out_ic, "variants": results,
               "grid_summary": gdf.describe().to_dict(),
               "grid_rows": gdf.to_dict("records")},
              open(os.path.join(ROOT, "src", "_exp_style_factor_eval.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, default=str)
    print("\n结果写入 src/_exp_style_factor_eval.json（未动 web/）")


if __name__ == "__main__":
    main()
