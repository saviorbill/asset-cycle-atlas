# -*- coding: utf-8 -*-
"""CTA 收益找回实验：在 V3（多周期+目标波动+ER过滤）基础上测试四个增强方向

A. 目标波动率上探：12% → 15% / 18%（原版 V3 回撤 −19.3%，风险预算有富余）
B. 突破确认 + ER 加权：突破需超出通道 0.25×ATR 才入场；仓位按趋势效率加权而非 0/1 硬过滤
C. 趋势 + 基差（Carry）复合：近远月年化基差率与趋势同向满仓、反向半仓（de Groot et al. 2014）
D. 板块风险平价：5 大板块（金属/黑色/能化/农产/新能源）等风险预算，黑色系内部高相关去拥挤
"""
import glob
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR, CMDTY_DIR  # noqa: E402
from exp_turtle_cta import load_continuous, run_turtle, perf, COST  # noqa: E402
from exp_turtle_improved import donchian_state, WINDOWS  # noqa: E402

CMD_DIR = os.path.join(CMDTY_DIR, "fut_cmdty")


def load_carry_panel():
    """计算每个品种主力相对次近活跃合约的年化基差率（贴水为正），带缓存。"""
    cache_fp = os.path.join(CMD_DIR, "carry_panel.parquet")
    if os.path.exists(cache_fp):
        return pd.read_parquet(cache_fp).to_dict("series")
    fb = pd.read_parquet(os.path.join(CMD_DIR, "fut_basic_cmdty.parquet"))
    delist = pd.to_datetime(fb.set_index("ts_code")["delist_date"].astype(str), errors="coerce")
    carry = {}
    for mp_fp in sorted(glob.glob(os.path.join(CMD_DIR, "map_*.parquet"))):
        sym = os.path.basename(mp_fp)[4:-8]
        prefix = sym.split(".")[0]
        mp = pd.read_parquet(mp_fp)
        mp["dt"] = pd.to_datetime(mp.trade_date.astype(str))
        mp = mp.sort_values("dt").set_index("dt")["mapping_ts_code"]
        # 该品种所有合约的日期序列
        bars = {}
        for c in mp.unique():
            fp = os.path.join(CMD_DIR, "bar_%s.parquet" % c)
            if os.path.exists(fp):
                b = pd.read_parquet(fp, columns=["trade_date", "close", "oi"])
                b["dt"] = pd.to_datetime(b.trade_date.astype(str))
                b = b.set_index("dt").sort_index()
                bars[c] = (pd.to_numeric(b.close, errors="coerce"),
                           pd.to_numeric(b.oi, errors="coerce"))
        s_carry = pd.Series(np.nan, index=mp.index)
        for td, main_c in mp.items():
            if main_c not in bars or main_c not in delist or pd.isna(delist[main_c]):
                continue
            p_main = bars[main_c][0].asof(td)
            d_main = delist[main_c]
            if not np.isfinite(p_main):
                continue
            best = None
            for c2, (px, oi) in bars.items():
                if c2 == main_c or c2 not in delist or pd.isna(delist[c2]):
                    continue
                d2 = delist[c2]
                if d2 <= d_main + pd.Timedelta(days=15) or d2 > td + pd.Timedelta(days=210):
                    continue
                p2 = px.asof(td)
                if not np.isfinite(p2) or p2 <= 0:
                    continue
                days = (d2 - d_main).days
                rate = np.log(p_main / p2) * 365.0 / days
                o2 = oi.asof(td)
                key = (0 if np.isfinite(o2) else 1, -float(o2 or 0), days)
                if best is None or key < best[0]:
                    best = (key, rate)
            if best is not None:
                s_carry.loc[td] = best[1]
        carry[prefix + "." + sym.split(".")[1]] = s_carry.clip(-0.5, 0.5)
    pd.DataFrame(carry).to_parquet(os.path.join(CMD_DIR, "carry_panel.parquet"))
    return carry


def run_enhanced(data, carry=None, target_vol=0.15, er_mode="filter", buf_atr=0.0,
                 use_carry=False, sector_parity=False):
    cal = pd.DatetimeIndex(sorted(set().union(*[set(d.index) for d in data.values()])))
    cal = cal[(cal >= "2011-06-01") & (cal <= "2026-11-30")]
    rets = pd.DataFrame(0.0, index=cal, columns=data.keys())
    units_df = pd.DataFrame(0.0, index=cal, columns=data.keys())
    traded = pd.DataFrame(False, index=cal, columns=data.keys())
    sec_risk = pd.DataFrame(0.0, index=cal, columns=["金属", "黑色", "能化", "农产", "新能源"])

    for k, df in data.items():
        sec = k.split("_")[0]
        sym = k.split("_", 1)[1]
        atr = df.atr
        # 突破确认：收盘需超出通道 buf_atr × ATR 才入场
        ens = 0
        for wi, wo in WINDOWS:
            if buf_atr > 0:
                # 用带缓冲的通道近似：临时平移 high/low 边界
                df_b = df.copy()
                hi_in = df.a_high.shift(1).rolling(wi).max()
                lo_in = df.a_low.shift(1).rolling(wi).min()
                st = np.zeros(len(df))
                p = 0
                hi_out = df.a_high.shift(1).rolling(wo).max().values
                lo_out = df.a_low.shift(1).rolling(wo).min().values
                cv = df.a_close.values
                hv = (hi_in + buf_atr * atr).values
                lv = (lo_in - buf_atr * atr).values
                for i in range(len(df)):
                    if np.isfinite(hv[i]) and np.isfinite(lo_out[i]):
                        if p == 1 and cv[i] < lo_out[i]:
                            p = 0
                        elif p == -1 and cv[i] > hi_out[i]:
                            p = 0
                        if p == 0:
                            if cv[i] > hv[i]:
                                p = 1
                            elif cv[i] < lv[i]:
                                p = -1
                    st[i] = p
                ens = ens + pd.Series(st, index=df.index)
            else:
                ens = ens + donchian_state(df, wi, wo)
        conv = (ens / 3.0).where((ens / 3.0).abs() >= 0.5, 0.0)
        er120 = df.a_close.diff(120).abs() / df.a_close.diff().abs().rolling(120).sum()
        unit_frac = (0.01 / df.atr_pct.fillna(0.02)).clip(upper=0.25)
        u = (conv.abs() * unit_frac).clip(upper=1.0)
        if er_mode == "filter":
            ok = er120 >= 0.08
            prev_sign = np.sign(u.shift(1).fillna(0))
            u = u.where(ok | (np.sign(u) == prev_sign), 0.0)
        elif er_mode == "weight":
            # ER 加权：ER 0.08→1.0×，ER 0.16→2.0×，封顶 2.0×，低于 0.08 不开新仓
            er_w = (1.0 + 12.5 * (er120.fillna(0) - 0.08)).clip(0.0, 2.0)
            ok = er120 >= 0.08
            prev_sign = np.sign(u.shift(1).fillna(0))
            u = u * er_w
            u = u.where(ok | (np.sign(u) == prev_sign), 0.0)
        if use_carry and carry is not None and sym in carry:
            cy = carry[sym].reindex(df.index).ffill()
            # 基差与趋势同向满仓，反向半仓（展期损耗惩罚）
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

    if sector_parity:
        # 板块等风险预算：每板块风险敞口不超过组合总单位的 1/3（避免黑色 4 品种拥挤）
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
    r0, _, _ = run_turtle(data, pyramid=True, long_short=True)
    tests = [
        ("V0 原版海龟", r0.loc["2012-01-01":"2026-11-30"]),
        ("V3 基线（目标波动12%）", run_enhanced(data, target_vol=0.12)),
        ("A1 目标波动 15%", run_enhanced(data, target_vol=0.15)),
        ("A2 目标波动 18%", run_enhanced(data, target_vol=0.18)),
        ("B1 15% + 0.25ATR突破确认 + ER加权", run_enhanced(data, target_vol=0.15, er_mode="weight", buf_atr=0.25)),
        ("C1 15% + 趋势×基差(Carry)复合", run_enhanced(data, carry=carry, target_vol=0.15, use_carry=True)),
        ("D1 15% + 板块风险平价", run_enhanced(data, target_vol=0.15, sector_parity=True)),
    ]
    for name, r in tests:
        r = r.loc["2012-01-01":"2026-11-30"]
        p = perf(r)
        calmar = round(p["cagr"] / abs(p["mdd"]), 2)
        print("\n%-34s %s | 卡玛 %.2f | 2016起夏普 %.2f 回撤 %.1f%%"
              % (name, p, calmar, perf(r.loc["2016-01-01":])["sharpe"], perf(r.loc["2016-01-01":])["mdd"]))


if __name__ == "__main__":
    main()
