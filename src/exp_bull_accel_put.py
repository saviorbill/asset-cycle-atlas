# -*- coding: utf-8 -*-
"""牛市短期快速加速段买 Put 专项检验（2006–2026 三大指数，合成期权含真实 Put 偏度成本）

牛市定义（满足其一）：
  B1: 收盘价 > 250日线 且 60日线 > 250日线（标准多头排列）
  B2: 250日价格分位 ≥ 70% 且 60日收益 > 0（宽口径强势区）
加速段定义（近 10 日内曾出现）：
  A_r10_12 : 10日涨幅 ≥ 12%
  A_r10_18 : 10日涨幅 ≥ 18%（极端抛物线）
  A_bias10 : 收盘价偏离20日线 ≥ 10%（乖离率加速）
入场方式：
  left    加速出现当日直接买 3% 虚值 Put（15–45天期），持 5 天
  crack   加速后首次失速（单日跌≤−2% 或 收盘跌破5日线且3日跌≤−3%）买 2% 虚值 Put（15–45天期），持 5 天
  crack10 同 crack，但持有 10 天
统一约束：50 万本金，每次 2.5 万，10 个交易日冷却，同一时刻最多 1 笔。
"""
import os
import sys
from math import sqrt

import lightgbm as lgb
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, APP_DATA  # noqa: E402
from exp_synthetic_options import build_iv_training, IV_FEATURES  # noqa: E402
from exp_long_put_check import EQ0, PUT_SKEW_5PCT, run_synth, make_swan_cd_fire  # noqa: E402


def cooldown_mask(cond, n=10):
    raw = cond.fillna(False).values
    out = pd.Series(False, index=cond.index)
    last_i = -9999
    for i, val in enumerate(raw):
        if val and i - last_i > n:
            out.iloc[i] = True
            last_i = i
    return out


def make_features(s):
    r = s.pct_change(fill_method=None)
    f = pd.DataFrame(index=s.index)
    for w in (5, 20, 60):
        f[f"rv{w}"] = r.rolling(w).std() * sqrt(252)
    f["dd250"] = s / s.rolling(250, min_periods=120).max() - 1.0
    f["pct250"] = s.rolling(250, min_periods=120).rank(pct=True)
    for w in (5, 20, 60, 120, 250):
        f[f"ma{w}"] = s.rolling(w).mean()
    f["lo120"] = s.rolling(120).min()
    f["lo120_prev"] = f["lo120"].shift(1)
    f["d1"] = r
    for n in (3, 5, 10, 20, 60):
        f[f"r{n}"] = s / s.shift(n) - 1.0
    f["bias20"] = s / f["ma20"] - 1.0
    f["accel_r10_12"] = (f["r10"] >= 0.12).rolling(10).max().astype(bool)
    f["accel_r10_18"] = (f["r10"] >= 0.18).rolling(10).max().astype(bool)
    f["accel_bias10"] = (f["bias20"] >= 0.10).rolling(10).max().astype(bool)
    f["down_streak"] = (s < s.shift(1)).astype(int).groupby((s >= s.shift(1)).cumsum()).cumsum()
    return f


def build_candidates(f, s):
    bulls = {
        "B1多头": (s > f.ma250) & (f.ma60 > f.ma250),
        "B2强势": (f.pct250 >= 0.70) & (f.r60 > 0),
    }
    accels = {"10日≥12%": f.accel_r10_12, "10日≥18%": f.accel_r10_18, "乖离≥10%": f.accel_bias10}
    crack = (f.d1 <= -0.02) | ((s < f.ma5) & (f.r3 <= -0.03))
    cands = {}
    for bn, bm in bulls.items():
        for an, am in accels.items():
            base = bm & am
            cands[f"{bn}|{an}|左侧直买"] = cooldown_mask(base)
            cands[f"{bn}|{an}|失速买持5天"] = cooldown_mask(base & crack)
    return cands


def run_custom(s, f, iv_hat, rf, fire_mask, side, otm, dte, hold, budget, skew5, q_div):
    import exp_long_put_check as E
    orig = E.rule_specs
    E.rule_specs = lambda rn, sc=None: [dict(name=rn, side=side, fire=lambda ff, ss: bool(fire_mask.loc[ff.name]),
                                             dte=dte, otm=otm, hold=hold, budget=budget)]
    try:
        return E.run_synth(s, f, iv_hat, rf, "custom", skew5, q_div)
    finally:
        E.rule_specs = orig


def stats(eq, tr):
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    cagr = ((eq.iloc[-1] / EQ0) ** (1 / yrs) - 1) * 100
    mdd = (eq / eq.cummax() - 1).min() * 100
    win = (tr.pnl > 0).mean() * 100
    pf = tr.loc[tr.pnl > 0, "pnl"].sum() / max(1.0, abs(tr.loc[tr.pnl <= 0, "pnl"].sum()))
    return len(tr), win, cagr, pf, mdd, tr.pnl.sum()


def main():
    iv_df = build_iv_training()
    iv_model = lgb.LGBMRegressor(n_estimators=200, max_depth=3, num_leaves=7, learning_rate=0.03,
                                 min_child_samples=40, subsample=0.8, colsample_bytree=0.8, reg_lambda=5.0, verbose=-1)
    iv_model.fit(iv_df[IV_FEATURES], iv_df.iv)
    rf = pd.read_csv(os.path.join(APP_DATA, "cgb_1y_daily.csv"), parse_dates=["date"]).set_index("date")["y1"]
    idx = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")

    for col in ("沪深300", "上证50", "中证1000"):
        s = idx[col].dropna()
        s = s[s > 0]
        f = make_features(s)
        v = f.dropna(subset=IV_FEATURES).index
        iv_hat = pd.Series(np.clip(iv_model.predict(f.loc[v, IV_FEATURES]), 0.08, 0.80), index=v)
        skew5 = PUT_SKEW_5PCT[col]
        q_div = 0.010 if col == "中证1000" else 0.020
        print(f"\n================ {col}：牛市加速段买 Put（2006–2026）================", flush=True)
        cands = build_candidates(f, s)
        rows = []
        best_combo = None
        for name, mask in cands.items():
            otm = 0.03 if "左侧" in name else 0.02
            eq, tr = run_custom(s, f, iv_hat, rf, mask, "P", otm, (15, 45), 5, 25_000.0, skew5, q_div)
            if tr.empty:
                continue
            n, win, cagr, pf, mdd, pnl = stats(eq, tr)
            rows.append((name, n, win, cagr, pf, mdd, pnl))
            # 与 C_orig + P_swan_cd + P_high 叠加测试
            swan_cd = make_swan_cd_fire(f, s)
            c_fire = cooldown_mask(f.r5 <= -0.06, 3)
            # 直接复用 E 的多腿：C_orig + P_high + P_swan_cd + 当前Put
            import exp_long_put_check as E
            orig = E.rule_specs
            swan_leg = orig("P_swan_cd", make_swan_cd_fire(f, s))[0]
            high_leg = orig("P_high")[0]
            def multi(rn, sc=None, mf=mask, of=otm):
                base = [orig("C_orig")[0], swan_leg, high_leg]
                base.append(dict(name="P_bull", side="P", fire=lambda ff, ss: bool(mf.loc[ff.name]),
                                 dte=(15, 45), otm=of, hold=5, budget=25_000.0))
                return base
            E.rule_specs = multi
            eq2, tr2 = E.run_synth(s, f, iv_hat, rf, "C+SwanCD+High+P_bull", skew5, q_div)
            E.rule_specs = orig
            n2, win2, cagr2, pf2, mdd2, pnl2 = stats(eq2, tr2)
            if best_combo is None or pf2 > best_combo[0]:
                best_combo = (pf2, name, n2, win2, cagr2, pf2, mdd2, pnl2)
        df = pd.DataFrame(rows, columns=["规则", "笔数", "胜率%", "年化%", "PF", "回撤%", "净盈亏"])
        print(df.round(2).to_string(index=False), flush=True)
        if best_combo:
            _, bn, n2, w2, c2, pf2, m2, p2 = best_combo
            print(f"  >> 叠加到三腿组合后最优 [{bn}]：{n2}笔 胜率{w2:.0f}% 年化{c2:+.1f}% PF {pf2:.2f} 回撤{m2:.1f}% 净盈亏{p2:+,.0f}", flush=True)


if __name__ == "__main__":
    main()
