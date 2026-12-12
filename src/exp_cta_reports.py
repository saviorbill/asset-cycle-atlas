# -*- coding: utf-8 -*-
"""四份券商 CTA 研报思想迁移测试（在 C1+D1 底座上）

T1 国信《连续信号》：ΔTNR>0（ER20 噪音递减）+ 连续涨跌概率仓位（|E2P|>0.2）
T2 东吴《道氏理论CTA》：窗口法已确认高低点线性回归动态通道（无未来函数），替代静态 120/60 通道
T3 东吴《CPV3.0》：日频 DOV=|ΔOI|/vol，DOV>30日85%分位且>5日均值时视为机构兑现日，不开新仓
注：湘财 ATR 浮动止盈止损针对日内 DualThrust（止损0.5×ATR14），且原文对橡胶/铁矿为负优化，不在日线趋势框架复测。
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
from exp_turtle_cta import perf, COST  # noqa: E402

CMD_DIR = os.path.join(CMDTY_DIR, "fut_cmdty")


def load_dov():
    out = {}
    for mp_fp in sorted(glob.glob(os.path.join(CMD_DIR, "map_*.parquet"))):
        sym = os.path.basename(mp_fp)[4:-8]
        mp = pd.read_parquet(mp_fp)
        mp["dt"] = pd.to_datetime(mp.trade_date.astype(str))
        mp = mp.sort_values("dt").set_index("dt")["mapping_ts_code"]
        rows = []
        for c, grp in mp.groupby(mp):
            fp = os.path.join(CMD_DIR, "bar_%s.parquet" % c)
            if os.path.exists(fp):
                b = pd.read_parquet(fp, columns=["trade_date", "vol", "oi"])
                b["dt"] = pd.to_datetime(b.trade_date.astype(str))
                b = b.set_index("dt").sort_index().reindex(grp.index)
                rows.append(b[["vol", "oi"]])
        d = pd.concat(rows).sort_index()
        d["dov"] = (pd.to_numeric(d.oi, errors="coerce").diff().abs() /
                    pd.to_numeric(d.vol, errors="coerce").replace(0, np.nan)).clip(0, 1)
        out[sym] = d.dov
    return out


def dow_channel(df, m=60, x=3):
    """窗口法局部高低点（仅用 x 日前已确认点，无未来函数）+ 线性回归动态上下轨突破。"""
    hi, lo, cl = df.a_high.values, df.a_low.values, df.a_close.values
    n = len(df)
    state = np.zeros(n)
    p = 0
    for t in range(m + x, n):
        seg_h = hi[t - m - x:t - x + 1]
        seg_l = lo[t - m - x:t - x + 1]
        seg_t = np.arange(len(seg_h))
        peaks, troughs = [], []
        for j in range(x, len(seg_h) - x):
            if seg_h[j] == seg_h[j - x:j + x + 1].max():
                peaks.append(j)
            if seg_l[j] == seg_l[j - x:j + x + 1].min():
                troughs.append(j)
        if len(peaks) >= 2 and len(troughs) >= 2:
            up = np.polyval(np.polyfit(seg_t[peaks], seg_h[peaks], 1), len(seg_h) - 1)
            dn = np.polyval(np.polyfit(seg_t[troughs], seg_l[troughs], 1), len(seg_h) - 1)
            if cl[t] > up:
                p = 1
            elif cl[t] < dn:
                p = -1
        state[t] = p
    return pd.Series(state, index=df.index)


def prob_signal(df, ens):
    """国信连续信号：ER20 噪音递减过滤 + 涨跌概率递推（|E2P|>0.2，仓位=概率）。"""
    tnr20 = df.a_close.diff(20).abs() / df.a_close.diff().abs().rolling(20).sum()
    dt_ok = (tnr20 - tnr20.rolling(3).mean().shift(1)) > 0
    raw = np.sign(ens).values
    ok = dt_ok.values
    p_up = 0.5
    out = np.zeros(len(df))
    for i in range(len(df)):
        if raw[i] == 1 and ok[i]:
            p_up = p_up + 0.5 * (1 - p_up)
        elif raw[i] == -1 and ok[i]:
            p_up = p_up * 0.5
        else:
            p_up = 0.5 + 0.9 * (p_up - 0.5)
        e2p = 2 * p_up - 1
        out[i] = p_up if e2p > 0.2 else (-(1 - p_up) if e2p < -0.2 else 0.0)
    return pd.Series(out, index=df.index)


def run_test(data, carry, dov=None, use_tnr_prob=False, use_dow=False, use_dov_filter=False,
             target_vol=0.15):
    cal = pd.DatetimeIndex(sorted(set().union(*[set(d.index) for d in data.values()])))
    cal = cal[(cal >= "2011-06-01") & (cal <= "2026-11-30")]
    rets = pd.DataFrame(0.0, index=cal, columns=data.keys())
    units_df = pd.DataFrame(0.0, index=cal, columns=data.keys())
    traded = pd.DataFrame(False, index=cal, columns=data.keys())
    sec_risk = pd.DataFrame(0.0, index=cal, columns=["金属", "黑色", "能化", "农产", "新能源"])

    for k, df in data.items():
        sec, sym = k.split("_")[0], k.split("_", 1)[1]
        if use_tnr_prob:
            ens = sum((df.a_close > df.a_close.rolling(wi).mean()) .astype(int) -
                      (df.a_close < df.a_close.rolling(wi).mean()).astype(int) for wi, _ in WINDOWS)
            ps = prob_signal(df, ens)
            conv = ps.clip(-1, 1)
        else:
            ens = sum((lambda wi, wo: (lambda s: s)(__import__("exp_turtle_improved").donchian_state(df, wi, wo)))(wi, wo)
                      if not use_dow or (wi, wo) != (120, 60) else dow_channel(df, 60, 3)
                      for wi, wo in WINDOWS)
            conv = (ens / 3.0).where((ens / 3.0).abs() >= 0.5, 0.0)
        er120 = df.a_close.diff(120).abs() / df.a_close.diff().abs().rolling(120).sum()
        unit_frac = (0.01 / df.atr_pct.fillna(0.02)).clip(upper=0.25)
        u = (conv.abs() * unit_frac).clip(upper=1.0)
        ok = er120 >= 0.08
        prev_sign = np.sign(u.shift(1).fillna(0))
        u = u.where(ok | (np.sign(u) == prev_sign), 0.0)
        if use_dov_filter and dov is not None and sym in dov:
            dv = dov[sym].reindex(df.index)
            hot = (dv > dv.rolling(30).quantile(0.85).shift(1)) & (dv > dv.rolling(5).mean().shift(1))
            # 机构集中兑现日不开新仓（已有持仓不受影响）
            u = u.where(~hot | (np.sign(u) == prev_sign), prev_sign.abs() * unit_frac)
        if sym in carry:
            cy = carry[sym].reindex(df.index).ffill()
            same_dir = (np.sign(cy) == np.sign(conv)) | (cy.abs() < 0.01)
            u = u.where(same_dir, u * 0.5)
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


def main():
    data = load_continuous()
    carry = load_carry_panel()
    dov = load_dov()
    tests = [
        ("基线 C1+D1", dict()),
        ("T1 国信：ΔTNR噪音递减 + 连续概率仓位", dict(use_tnr_prob=True)),
        ("T2 东吴：道氏回归动态通道", dict(use_dow=True)),
        ("T3 东吴：DOV 机构兑现日过滤", dict(use_dov_filter=True)),
        ("T2+T3 叠加", dict(use_dow=True, use_dov_filter=True)),
    ]
    for name, kw in tests:
        r = run_test(data, carry, dov=dov, **kw).loc["2012-01-01":"2026-11-30"]
        p = perf(r)
        print("\n%-32s %s | 卡玛 %.2f | 2016起夏普 %.2f 回撤 %.1f%%"
              % (name, p, round(p["cagr"] / abs(p["mdd"]), 2),
                 perf(r.loc["2016-01-01":])["sharpe"], perf(r.loc["2016-01-01":])["mdd"]))


if __name__ == "__main__":
    main()
