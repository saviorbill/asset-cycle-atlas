# -*- coding: utf-8 -*-
"""两个方向的增强验证：
A. 期限曲线三点斜率 + 曲率信号（叠加在 C1+D1 上）
B. CTA（C1+D1） × A股大类资产轮动（Top2）多策略组合
"""
import glob
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR, CMDTY_DIR  # noqa: E402
from exp_cta_enhance import load_continuous, load_carry_panel, WINDOWS  # noqa: E402
from exp_turtle_improved import donchian_state  # noqa: E402
from exp_turtle_cta import perf, COST  # noqa: E402

CMD_DIR = os.path.join(CMDTY_DIR, "fut_cmdty")


def load_curve_panel():
    """三点期限曲线：OLS 斜率（年化）+ 前端曲率（front slope − back slope）。"""
    fp_cache = os.path.join(CMD_DIR, "curve_panel.parquet")
    if os.path.exists(fp_cache):
        return pd.read_parquet(fp_cache)
    fb = pd.read_parquet(os.path.join(CMD_DIR, "fut_basic_cmdty.parquet"))
    delist = pd.to_datetime(fb.set_index("ts_code")["delist_date"].astype(str), errors="coerce")
    slopes, curvs = {}, {}
    for mp_fp in sorted(glob.glob(os.path.join(CMD_DIR, "map_*.parquet"))):
        sym = os.path.basename(mp_fp)[4:-8]
        mp = pd.read_parquet(mp_fp)
        mp["dt"] = pd.to_datetime(mp.trade_date.astype(str))
        mp = mp.sort_values("dt").set_index("dt")["mapping_ts_code"]
        bars = {}
        for c in mp.unique():
            fp = os.path.join(CMD_DIR, "bar_%s.parquet" % c)
            if os.path.exists(fp):
                b = pd.read_parquet(fp, columns=["trade_date", "close"])
                b["dt"] = pd.to_datetime(b.trade_date.astype(str))
                b = b.set_index("dt").sort_index()
                bars[c] = pd.to_numeric(b.close, errors="coerce")
        s_sl, s_cv = pd.Series(np.nan, index=mp.index), pd.Series(np.nan, index=mp.index)
        for td, main_c in mp.items():
            if main_c not in bars or pd.isna(delist.get(main_c)):
                continue
            p1 = bars[main_c].asof(td)
            if not np.isfinite(p1):
                continue
            pts = [(0.0, np.log(p1), delist[main_c])]
            for c2, px in bars.items():
                if c2 == main_c or pd.isna(delist.get(c2)):
                    continue
                d2 = delist[c2]
                if d2 <= delist[main_c] + pd.Timedelta(days=15) or d2 > td + pd.Timedelta(days=300):
                    continue
                p2 = px.asof(td)
                if np.isfinite(p2) and p2 > 0:
                    pts.append(((d2 - delist[main_c]).days / 365.0, np.log(p2), d2))
            if len(pts) >= 2:
                pts = sorted(pts, key=lambda x: x[0])[:3]
                x = np.array([p[0] for p in pts])
                y = np.array([p[1] for p in pts])
                if len(pts) >= 3 and x[-1] - x[0] > 0.08:
                    coef = np.polyfit(x, y, 1)
                    sl = -coef[0]
                    s1 = (y[1] - y[0]) / (x[1] - x[0])
                    s2 = (y[2] - y[1]) / (x[2] - x[1])
                    s_sl.loc[td] = np.clip(sl, -0.5, 0.5)
                    s_cv.loc[td] = np.clip(s2 - s1, -0.8, 0.8)
                else:
                    s_sl.loc[td] = np.clip(-(y[1] - y[0]) / (x[1] - x[0]), -0.5, 0.5)
        slopes[sym] = s_sl
        curvs[sym] = s_cv
    res = pd.concat({"slope": pd.DataFrame(slopes), "curv": pd.DataFrame(curvs)}, axis=1)
    res.to_parquet(fp_cache)
    return res


def run_cta(data, carry, curve=None, curve_mode="none", target_vol=0.15):
    cal = pd.DatetimeIndex(sorted(set().union(*[set(d.index) for d in data.values()])))
    cal = cal[(cal >= "2011-06-01") & (cal <= "2026-11-30")]
    rets = pd.DataFrame(0.0, index=cal, columns=data.keys())
    units_df = pd.DataFrame(0.0, index=cal, columns=data.keys())
    traded = pd.DataFrame(False, index=cal, columns=data.keys())
    sec_risk = pd.DataFrame(0.0, index=cal, columns=["金属", "黑色", "能化", "农产", "新能源"])

    for k, df in data.items():
        sec, sym = k.split("_")[0], k.split("_", 1)[1]
        ens = sum(donchian_state(df, wi, wo) for wi, wo in WINDOWS)
        conv = (ens / 3.0).where((ens / 3.0).abs() >= 0.5, 0.0)
        er120 = df.a_close.diff(120).abs() / df.a_close.diff().abs().rolling(120).sum()
        unit_frac = (0.01 / df.atr_pct.fillna(0.02)).clip(upper=0.25)
        u = (conv.abs() * unit_frac).clip(upper=1.0)
        ok = er120 >= 0.08
        prev_sign = np.sign(u.shift(1).fillna(0))
        u = u.where(ok | (np.sign(u) == prev_sign), 0.0)
        if sym in carry:
            cy = carry[sym].reindex(df.index).ffill()
            u = u.where((np.sign(cy) == np.sign(conv)) | (cy.abs() < 0.01), u * 0.5)
        if curve_mode != "none" and curve is not None and sym in curve.columns.get_level_values(1):
            sl = curve["slope"][sym].reindex(df.index).ffill()
            cv = curve["curv"][sym].reindex(df.index).ffill()
            if curve_mode == "3pt_slope":
                u = u.where((np.sign(sl) == np.sign(conv)) | (sl.abs() < 0.01), u * 0.5)
            elif curve_mode == "curv":
                # 深度贴水且近月斜率更陡（curv<0 = 近端挤仓/紧缺）→ 同向加强，反向削弱
                tight = (sl > 0.02) & (cv < -0.03)
                loose = (sl < -0.02) & (cv > 0.03)
                boost = (tight & (conv > 0)) | (loose & (conv < 0))
                drag = (tight & (conv < 0)) | (loose & (conv > 0))
                u = u.where(~boost, u * 1.25)
                u = u.where(~drag, u * 0.5)
        pos_signed = (np.sign(conv) * u).shift(1).fillna(0.0)
        r_d = df.a_close.pct_change(fill_method=None).fillna(0.0)
        rets[k] = pos_signed.reindex(cal).fillna(0.0) * r_d.reindex(cal).fillna(0.0)
        u_cal = u.abs().reindex(cal).ffill().fillna(0.0)
        u_cal.loc[cal > df.index.max()] = 0.0
        units_df[k] = u_cal
        traded[k] = pd.Series(cal.isin(df.index), index=cal)
        sec_risk[sec] = sec_risk[sec] + u_cal

    total_u = sec_risk.sum(axis=1).replace(0, np.nan)
    sec_scale = sec_risk.copy()
    for sc in sec_risk.columns:
        excess = sec_risk[sc] > total_u / 3.0
        sec_scale.loc[excess, sc] = (total_u[excess] / 3.0 / sec_risk.loc[excess, sc]).values
    sec_scale = sec_scale.fillna(1.0)
    for k in data:
        units_df[k] = units_df[k] * sec_scale[k.split("_")[0]]
        rets[k] = rets[k] * sec_scale[k.split("_")[0]]
    gross = units_df.sum(axis=1)
    scale_cap = np.where(gross > 3.5, 3.5 / gross.replace(0, np.nan), 1.0)
    port_raw = (rets.mul(scale_cap, axis=0)).sum(axis=1)
    rv = port_raw.ewm(halflife=20).std().shift(1) * np.sqrt(244)
    vol_scale = (target_vol / rv.replace(0, np.nan)).clip(upper=2.5).fillna(1.0)
    port_ret = port_raw * vol_scale
    turnover = units_df.diff().abs().where(traded, 0.0).sum(axis=1) * COST * vol_scale
    return port_ret - turnover + 0.015 / 244.0


def perf_w(x):
    x = x.dropna()
    nav = (1 + x).cumprod()
    yrs = len(x) / 52.0
    cagr = nav.iloc[-1] ** (1 / yrs) - 1
    vol = x.std() * np.sqrt(52)
    dn = x[x < 0]
    dvol = dn.std() * np.sqrt(52)
    return dict(cagr=round(cagr * 100, 2), sharpe=round(x.mean() * 52 / vol, 2),
                sortino=round(x.mean() * 52 / dvol, 2) if dvol > 0 else np.nan,
                mdd=round((nav / nav.cummax() - 1).min() * 100, 2), vol=round(vol * 100, 2))


def main():
    data = load_continuous()
    carry = load_carry_panel()
    curve = load_curve_panel()
    print("=== A. 期限曲线斜率与曲率（目标波动 15%）===")
    for mode, label in [("none", "基线 C1+D1（两点基差）"),
                        ("3pt_slope", "三点曲线斜率替代两点基差"),
                        ("curv", "三点斜率 + 近端曲率（挤仓识别）")]:
        r = run_cta(data, carry, curve, curve_mode=mode).loc["2012-01-01":"2026-11-30"]
        p = perf(r)
        print("  %-32s %s | 卡玛 %.2f" % (label, p, round(p["cagr"] / abs(p["mdd"]), 2)))

    print("\n=== B. CTA × A股大类资产轮动 多策略组合 ===")
    import re, json
    alloc = json.loads(re.search(r"window.WAW.alloc=(\{.*\});",
                                 open(os.path.join(ROOT, "web", "alloc.js")).read(), re.S).group(1))
    wk_idx = pd.to_datetime(alloc["backtest"]["dates"])
    gated = (1 + pd.Series(alloc["backtest"]["gated"], index=wk_idx, dtype=float)).pct_change(fill_method=None).dropna()
    gated_w = (1 + gated).resample("W-FRI").prod() - 1
    r_cta_d = run_cta(data, carry).loc["2016-12-30":"2026-12-11"]
    r_cta_w = (1 + r_cta_d).resample("W-FRI").prod() - 1
    bench_w = (1 + (1 + pd.Series(alloc["backtest"]["benchmark"], index=wk_idx, dtype=float)).pct_change(fill_method=None).fillna(0)).resample("W-FRI").prod() - 1
    df_w = pd.concat({"alloc": gated_w, "cta": r_cta_w, "bench_eq": bench_w}, axis=1).dropna()
    corr = df_w["alloc"].corr(df_w["cta"])
    print("  周收益相关性：A股轮动 vs CTA = %.3f（窗口 %s ~ %s，%d 周）" % (
        corr, df_w.index[0].date(), df_w.index[-1].date(), len(df_w)))
    combos = [
        ("A股大类资产轮动（单策略）", df_w["alloc"]),
        ("CTA 多周期+基差+板块平价（单策略）", df_w["cta"]),
        ("组合：50% A股轮动 + 50% CTA", 0.5 * df_w["alloc"] + 0.5 * df_w["cta"]),
        ("组合：70% A股轮动 + 30% CTA", 0.7 * df_w["alloc"] + 0.3 * df_w["cta"]),
        ("7 股指等权（对照）", df_w["bench_eq"]),
    ]
    for lbl, ser in combos:
        p = perf_w(ser)
        print("  %-34s %s | 卡玛 %.2f" % (lbl, p, round(p["cagr"] / abs(p["mdd"]), 2)))


if __name__ == "__main__":
    main()
