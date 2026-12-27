# -*- coding: utf-8 -*-
"""离线复现：东吴换手率因子演化链干净几何超额口径核验（净值比口径，月度/双月调仓，单边千1.5）。
不改线上策略与任何缓存。口径：月末收盘信号 → 次月首日开盘买入持有；Top10% 等权；基准为可投资全 A 等权。
"""
import os
import sys
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import PANEL_PARQUET, STOCK_BASIC_CSV  # noqa: E402
from eval_dw_tech_factors import cs_z, neut_size  # noqa: E402

COST_SIDE = 0.0015


def main():
    sb = pd.read_csv(STOCK_BASIC_CSV)
    bad = set(sb[sb["name"].astype(str).str.contains("ST|退", regex=True)]["ts_code"])
    tbl = pq.read_table(PANEL_PARQUET, columns=["date", "ticker", "open", "high", "low", "close", "total_mv", "turnover_rate"])
    df = tbl.to_pandas()
    del tbl
    df = df[~df["ticker"].str.endswith(".BJ")]
    df["date"] = pd.to_datetime(df["date"])
    dates = pd.DatetimeIndex(sorted(df["date"].unique()))
    mats = {c: df.pivot(index="date", columns="ticker", values=c).reindex(dates).astype(np.float64)
            for c in ["open", "high", "low", "close", "total_mv", "turnover_rate"]}
    del df
    O, H, L, C, MV, T = (mats[k] for k in ["open", "high", "low", "close", "total_mv", "turnover_rate"])
    keep = [c for c in C.columns if c not in bad]
    O, H, L, C, MV, T = (m[keep] for m in (O, H, L, C, MV, T))
    lmv = np.log(MV.where(MV > 0))
    me = pd.DatetimeIndex(sorted(set(pd.Timestamp(v) for v in pd.Series(dates, index=dates).resample("ME").last().dropna().values)))
    valid_me = me[dates.get_indexer(me) + 1 < len(dates)]
    sig_all = valid_me[:-1]
    entry_all = dates[dates.get_indexer(valid_me) + 1]
    U_me = ((C.notna().cumsum() >= 60) & T.gt(0) & C.notna()).loc[sig_all]

    Turn20_d = T.rolling(20, min_periods=20).mean()
    STR_d = T.rolling(20, min_periods=20).std()
    SCR_d = STR_d / T.rolling(40, min_periods=40).std() - 1.0
    Turn20_me = neut_size(Turn20_d, lmv).loc[sig_all]
    STR_me = neut_size(STR_d, lmv).loc[sig_all]
    SCR_me = neut_size(SCR_d, lmv).loc[sig_all]
    s_me, t_me = cs_z(STR_me), cs_z(Turn20_me)
    UTR2 = s_me + (s_me / (1 + s_me.abs())) * t_me

    utr1 = []
    for dt in sig_all:
        sv = STR_me.loc[dt].dropna()
        tv = Turn20_me.loc[dt].dropna()
        v = sv.index.intersection(tv.index)
        sv, tv = sv.loc[v], tv.loc[v]
        n = len(v)
        rk = sv.rank(ascending=True, method="first")
        low = rk <= n // 2
        out = pd.Series(np.nan, index=v)
        out.loc[low] = rk.loc[low] + tv.loc[low].rank(ascending=False, method="first")
        out.loc[~low] = rk.loc[~low] + tv.loc[~low].rank(ascending=True, method="first")
        utr1.append(out.reindex(C.columns))
    UTR1 = pd.DataFrame(utr1, index=sig_all, columns=C.columns)

    PLUS = (2 * C - H - L) / C.shift(1)
    Tz, Pz = cs_z(T), cs_z(PLUS)
    tdp = Tz.sub(Pz.mul((Tz * Pz).mean(axis=1) / Pz.pow(2).mean(axis=1).replace(0, np.nan), axis=0))
    pdt = Pz.sub(Tz.mul((Tz * Pz).mean(axis=1) / Tz.pow(2).mean(axis=1).replace(0, np.nan), axis=0))
    a = cs_z(tdp.rolling(20, min_periods=20).mean().loc[sig_all])
    b = cs_z(pdt.rolling(20, min_periods=20).mean().loc[sig_all])
    ap = a.sub(a.min(axis=1), axis=0)
    bp = b.sub(b.min(axis=1), axis=0)
    TPS = neut_size(ap.div(ap.sum(axis=1).replace(0, np.nan), axis=0).mul(bp.div(bp.sum(axis=1).replace(0, np.nan), axis=0)), lmv).loc[sig_all]
    COMBO = cs_z(TPS) + cs_z(UTR1)
    O_val = O.ffill(limit=15)

    def bt_clean(f_me, step):
        rows, prev_w = [], None
        for dt in sig_all[::step]:
            j = sig_all.get_loc(dt)
            if j + step >= len(entry_all):
                break
            e0, e1 = entry_all[j], entry_all[j + step]
            r_fwd = O_val.loc[e1] / O_val.loc[e0] - 1.0
            row = f_me.loc[dt].dropna()
            u = U_me.loc[dt]
            rv = row.loc[u.reindex(row.index).fillna(False)].dropna()
            common = rv.index.intersection(r_fwd.dropna().index)
            if len(common) < 100:
                continue
            rv, fv = rv.loc[common], r_fwd.loc[common]
            k10 = max(1, int(len(rv) * 0.10))
            g1 = rv.sort_values().index[:k10]
            w_top = pd.Series(1.0 / k10, index=g1)
            if prev_w is not None:
                un = prev_w.index.union(w_top.index)
                turn = float((w_top.reindex(un).fillna(0.0) - prev_w.reindex(un).fillna(0.0)).abs().sum() / 2.0)
            else:
                turn = 1.0
            prev_w = w_top
            rows.append(dict(dt=dt, r_port=float((w_top * fv.loc[g1]).sum()), r_bench=float(fv.mean()), turn=turn))
        d = pd.DataFrame(rows).set_index("dt")
        d["r_net"] = d["r_port"] - d["turn"] * COST_SIDE * 2.0
        out = []
        for tag, s in [("全段16+", d), ("近段24+", d[d.index >= "2024-01-01"])]:
            ppy = 12.0 / step
            nav_g, nav_b = (1 + s["r_net"]).cumprod(), (1 + s["r_bench"]).cumprod()
            ex_nav = nav_g / nav_b
            cagr = (nav_g.iloc[-1] ** (ppy / len(s)) - 1) * 100
            ex_ann = (ex_nav.iloc[-1] ** (ppy / len(s)) - 1) * 100
            ex_mdd = ((ex_nav / ex_nav.cummax() - 1).min()) * 100
            diff = s["r_net"] - s["r_bench"]
            ir = diff.mean() / diff.std() * np.sqrt(ppy) if diff.std() > 0 else 0
            win = (s["r_port"] > s["r_bench"]).mean() * 100
            out.append("%s: 组合绝对年化 %+.1f%% | 扣费后几何超额 %+.2f%%(IR %.2f,超额最大回撤 %.1f%%,胜率 %.0f%%) 年单边换手 %.2f" % (
                tag, cagr, ex_ann, ir, ex_mdd, win, s["turn"].mean() * ppy))
        return out

    for name, fm in [("STR", STR_me), ("UTR2.0", UTR2), ("UTR1.0", UTR1), ("TPS", TPS), ("TPS+UTR1.0等权", COMBO)]:
        for step in (1, 2):
            print("%s [%s]:" % (name, "月度" if step == 1 else "双月"))
            for r in bt_clean(fm, step):
                print("  ", r, flush=True)


if __name__ == "__main__":
    main()
