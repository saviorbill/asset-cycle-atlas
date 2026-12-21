# -*- coding: utf-8 -*-
"""L2 加回 PE 因子的测试（离线，只读；不改 web/）。

数据来源：
  红利低波 H30269 —— Tushare index_dailybasic（style_pe_extra.parquet）
  创成长 399296 —— 韭圈儿 funddb（style_pe_funddb.parquet，2019-01 起）
  创业板指 399006 / 中证1000 000852 —— 本地 cache/index_dailybasic.csv（pe_ttm）
PE 因子口径沿用旧版：156 周滚动分位（zrank），方向为「越便宜越加分」。
"""
import os
import sys
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import build_alloc as BA  # noqa: E402
import exp_gate_variants as E  # noqa: E402
import exp_style_factor_eval as S  # noqa: E402

EQ = BA.EQ
UNIVERSE = EQ + list(BA.ALT) + ["白银"]
APP = "/Users/kunrongcai/Desktop/资产数据/A股数据/应用数据/"
CACHE = APP + "cache/"


def zrank(s, win=156):
    return (s.rolling(win, min_periods=max(26, win // 4)).rank(pct=True) - 0.5) * 2


def load_pe(wd):
    """返回 周频 PE 面板（列=4 个 A 股腿），日频→周五末值。"""
    out = pd.DataFrame(index=wd)
    # 红利低波（Tushare style_pe_extra）
    h = pd.read_parquet(CACHE + "style_pe_extra.parquet")
    h = h[h.ts_code == "H30269.CSI"].copy()
    h["dt"] = pd.to_datetime(h.trade_date.astype(str))
    out["红利低波"] = h.set_index("dt")["pe_ttm"].sort_index().resample("W-FRI").last().reindex(wd).ffill()
    # 创成长（funddb）
    f = pd.read_parquet(CACHE + "style_pe_funddb.parquet")
    f = f[f.ts_code == "399296.SZ"].copy()
    f["dt"] = pd.to_datetime(f.trade_date.astype(str))
    out["创成长"] = f.set_index("dt")["pe"].sort_index().resample("W-FRI").last().reindex(wd).ffill()
    # 创业板指 / 中证1000（本地 cache）
    b = pd.read_csv(CACHE + "index_dailybasic.csv")
    b["dt"] = pd.to_datetime(b.trade_date.astype(str))
    for leg, code in [("创业板指", "399006.SZ"), ("中证1000", "000852.SH")]:
        s = b[b.ts_code == code].set_index("dt")["pe_ttm"].sort_index()
        out[leg] = s.resample("W-FRI").last().reindex(wd).ffill()
    return out


def main():
    wd, pw, prem20, cash_r = E.build_universe()
    E.CASH_R = cash_r
    ret = pw.pct_change()
    qb = (prem20.shift(1) > BA.QDII_PREM_TH).reindex(wd).fillna(False)

    pe = load_pe(wd)
    print("=== PE 覆盖（周频，非空周数 / 起始） ===")
    for c in EQ:
        s = pe[c].dropna()
        print("  %-8s %4d 周 ｜ %s ~ %s ｜ 最新 %.2f" %
              (c, len(s), str(s.index[0].date()) if len(s) else "-",
               str(s.index[-1].date()) if len(s) else "-", s.iloc[-1] if len(s) else float("nan")))

    pe_pct = pe.apply(zrank)
    peF = pd.DataFrame(np.nan, index=wd, columns=UNIVERSE)
    peF[EQ] = BA.cs_z(pe_pct[EQ]) * -1

    F, _ = S.factors(pw)
    fwd1 = ret.shift(-1).reindex(wd)
    fwd4 = ret.shift(-4).reindex(wd)

    print("\n=== PE 因子 IC（4 个 A 股腿，未来 4 周） ===")
    ic = S.rank_ic(peF[EQ], fwd4[EQ])
    print("  ", S.ic_summary(ic))

    def comp_ext(F, keys, min_cnt):
        parts = [F[k] for k in keys]
        tot = cnt = None
        for p in parts:
            tot = p.fillna(0) if tot is None else tot + p.fillna(0)
            cnt = p.notna().astype(int) if cnt is None else cnt + p.notna().astype(int)
        sc = tot / cnt.replace(0, np.nan)
        sc[cnt < min_cnt] = np.nan
        return sc.where(sc.notna().sum(axis=1) >= 5)

    ALLF = dict(F)
    ALLF["pe"] = peF

    g_fast = pd.read_parquet(os.path.join(BA.CACHE_DIR, "fast_hs300.parquet"))["fast"].reindex(wd)
    gate0 = (g_fast >= 0).astype(float).shift(1)

    combos = [
        ("f3 现状 RPS+VOL+DD", ["rps", "vol", "dd"], 3),
        ("f4 +PE", ["rps", "vol", "dd", "pe"], 3),
        ("f4b +PE(min2)", ["rps", "vol", "dd", "pe"], 2),
        ("rps+vol+pe", ["rps", "vol", "pe"], 2),
        ("rps+pe", ["rps", "pe"], 2),
        ("pe 单独", ["pe"], 1),
    ]
    windows = [("10 年", wd[-1] - pd.Timedelta(days=365 * 10)),
               ("2020-01 起", pd.Timestamp("2020-01-01")),
               ("2020-01 起(只算有 PE 的)", pd.Timestamp("2020-01-01"))]
    print("\n=== 组合对比（无闸门 / 有闸门） ===")
    for wname, start in windows[:2]:
        print("\n[%s]" % wname)
        print("%-24s | %8s %7s %7s | %8s %7s %7s | %6s" %
              ("配置", "年化", "夏普", "回撤", "年化", "夏普", "回撤", "换手"))
        for label, keys, mc in combos:
            sc = comp_ext(ALLF, keys, mc)
            w = S.weights(sc, qdii_blocked=qb)
            pn, tn = S.port_stats(pw, w, start=start)
            pg, tg = S.port_stats(pw, w, gate=gate0, eq_cols=EQ, start=start)
            a = BA.perf(pn); b = BA.perf(pg)
            print("%-24s | %+7.1f%% %7.2f %6.1f%% | %+7.1f%% %7.2f %6.1f%% | %6.1f" %
                  (label, a["cagr"], a["sharpe"] or 0, a["mdd"], b["cagr"], b["sharpe"] or 0, b["mdd"],
                   tg.mean() * 52))
    print("\n  （2020-01 起窗口中有 PE 的资产：4 个 A 股腿；2019-10 后创成长才有 39 周 PE 分位）")


if __name__ == "__main__":
    main()
