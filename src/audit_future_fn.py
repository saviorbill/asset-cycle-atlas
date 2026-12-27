# -*- coding: utf-8 -*-
"""未来函数审计实验（只读不改线上）：截断/未来价格扰动测试 + 六维标签重叠 purge 前后对比"""
import os, sys
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import build_indexsix as B

# 复刻 build_indexsix.py 中 state_weights 与 F 的计算，支持 purge 与截断
def state_weights_re(zdf, fwd, state, purge=0):
    W = pd.DataFrame(np.nan, index=zdf.index, columns=zdf.columns)
    last = None
    n = len(zdf.index)
    for k in range(n):
        if k >= 156 and (k - 156) % 4 == 0:
            st = state.iloc[k]
            row = {}
            # 关键：只用索引 < k - purge 的样本（fwd[i] 在 i+4 <= k 时于时点 k 已完全实现）
            hi = k - purge
            for c in zdf.columns:
                z = zdf[c].iloc[0:hi]
                f = fwd.iloc[0:hi]
                m = (state.iloc[0:hi] == st)
                df = pd.concat([z[m], f[m]], axis=1).dropna()
                if len(df) >= 30:
                    ic = df.iloc[:, 0].corr(df.iloc[:, 1], method="spearman")
                    row[c] = 0.0 if (np.isnan(ic) or ic <= 0.02) else float(ic - 0.02)
                else:
                    row[c] = np.nan
            last = row
        if last is not None:
            W.iloc[k] = [last.get(c, np.nan) for c in zdf.columns]
    for k in range(n):
        row = W.iloc[k]
        if row.isna().all() or row.sum(skipna=True) <= 0:
            W.iloc[k] = [1.0 if pd.notna(zdf[c].iloc[k]) else 0.0 for c in zdf.columns]
    return W


def build_F_for_hs300(px_close, extra_df):
    """用与线上一致的指标结构计算沪深300 快频 F（聚焦测试 state_weights 标签窗口）"""
    s = px_close.astype(float)
    ret = s.pct_change()
    vol = ret.rolling(13).std() * np.sqrt(52)
    wd = s.index
    fast = [
        ("mom13", "TEC", +1, s / s.shift(13) - 1),
        ("ma52", "TEC", +1, s / s.rolling(52).mean() - 1),
        ("vol13", "TEC", -1, vol),
        ("dd156", "TEC", +1, s / s.rolling(156).max() - 1),
        ("rev5", "SEN", -1, s / s.shift(5) - 1),
    ]
    for col, dim, sgn in [("m1m2_gap_chg", "CAP", +1), ("m1_yoy_chg", "CAP", +1), ("sf_gov12_chg", "POL", +1),
                          ("if_basis4", "CAP", -1), ("limit_net4", "SEN", -1), ("pcr_oi", "SEN", +1),
                          ("marg_bal_chg4", "CAP", -1), ("mf_main", "CAP", +1)]:
        if col in extra_df.columns:
            fast.append((col, dim, sgn, extra_df[col].reindex(wd)))
    zz = {iid: B.zscore_pct(ser, 156) * sign for iid, dim, sign, ser in fast}
    zdf = pd.DataFrame(zz)
    f4 = s.shift(-4) / s - 1
    r13 = s / s.shift(13) - 1
    volp = vol.rolling(156, min_periods=52).rank(pct=True)
    regime = pd.Series("震荡", index=wd)
    regime[volp > 0.8] = "高波动"
    regime[(volp <= 0.8) & (r13 > 0.03)] = "上涨"
    regime[(volp <= 0.8) & (r13 < -0.03)] = "下跌"

    def calc(purge):
        ww = state_weights_re(zdf, f4, regime, purge=purge)
        for iid in ww.columns:
            if iid in B.CHALLENGERS:
                ww[iid] = ww[iid] * 0.5
        dims = {}
        for dim in B.DIMS:
            ids = [i for i, d, _, _ in fast if d == dim]
            if not ids: continue
            zs = zdf[ids]; ws = ww[ids]
            dims[dim] = (zs * ws).sum(axis=1) / ws.where(zs.notna()).sum(axis=1)
        return pd.concat(dims.values(), axis=1).mean(axis=1)
    return calc


def main():
    px = pd.read_csv(B.INDEX_CSV, parse_dates=["date"]).set_index("date")["沪深300"].dropna()
    m = pd.read_parquet(os.path.join(B.CACHE_DIR, "market_daily.parquet"), columns=["date"])
    m["date"] = pd.to_datetime(m["date"])
    wd = pd.Series(1, index=m["date"]).resample("W-FRI").last().index
    wd = wd[wd >= "2005-01-01"]
    s_w = px.resample("W-FRI").last().reindex(wd).ffill()
    fp = pd.read_parquet(os.path.join(B.CACHE_DIR, "factor_panel.parquet"))

    calc_full = build_F_for_hs300(s_w, fp)
    F_online_like = calc_full(0)     # 线上口径（purge=0）
    F_fixed = calc_full(4)           # 修复口径（purge=4，只用已实现标签）

    # 1. 截断测试：取 T = 2022-06-24，只保留 <= T 的数据重算 F_online_like，对比 T 当周与之前的分数差异
    T = pd.Timestamp("2022-06-24")
    s_trunc = s_w.loc[:T]
    fp_trunc = fp.loc[:T]
    F_trunc = build_F_for_hs300(s_trunc, fp_trunc)(0)
    diff_pre = (F_online_like.loc[:T] - F_trunc.reindex(F_online_like.loc[:T].index)).abs()
    diff_pre_valid = diff_pre.loc["2015-01-01":].dropna()
    print("=== 1. 截断测试（时点 T = 2022-06-24，全量 vs 截断数据计算线上 F）===")
    print(f"T 及以前有效周数 {len(diff_pre_valid)}，分数差异 > 1e-9 的周数 = {(diff_pre_valid > 1e-9).sum()}")
    print(f"T 当周某线 F（全量数据）= {F_online_like.loc[T]:+.4f} ｜ T 当周 F（只用当时可见数据）= {F_trunc.loc[T]:+.4f} ｜ 差异 = {F_online_like.loc[T]-F_trunc.loc[T]:+.4f}")
    max_d = diff_pre_valid.max()
    last_touched = diff_pre_valid[diff_pre_valid > 1e-9].index.max() if (diff_pre_valid > 1e-9).any() else None
    print(f"T 之前分数差异最大值 = {max_d:.4f}，最晚受影响日期 = {last_touched}（即 T 之前的历史权重也被改写）")

    # 2. 未来价格扰动测试：把 T 之后 1~3 周价格整体 +50%，看 T 及之前的 F 是否改变
    s_pert = s_w.copy()
    pos_T = s_w.index.get_loc(T)
    s_pert.iloc[pos_T + 1:] *= 1.5
    F_pert = build_F_for_hs300(s_pert, fp)(0)
    d_pert = (F_pert.loc[:T] - F_online_like.loc[:T]).abs().dropna()
    print(f"\n=== 2. 未来价格扰动测试（将 T 之后价格全部 +50%，观察 T 及以前 F）===")
    print(f"T 及以前分数发生变化的周数 = {(d_pert > 1e-9).sum()}，受影响区间为 {d_pert[d_pert>1e-9].index.min()} ~ {d_pert[d_pert>1e-9].index.max()}")

    # 3. 修复 purge 前后的样本表现与指数策略闸门影响
    f13 = s_w.shift(-13) / s_w - 1
    for label, f_ser in [("线上 F（purge=0，含重叠未来标签）", F_online_like), ("修复 F（purge=4）", F_fixed)]:
        sub = pd.concat([f_ser, f13], axis=1).dropna()
        sub = sub[sub.index >= sub.index[-1] - pd.Timedelta(days=365*10)]
        ic13 = sub.iloc[:, 0].corr(sub.iloc[:, 1], method="spearman")
        pos = (f_ser >= 0).astype(float).shift(1)
        rule = (s_w.pct_change() * pos).dropna()
        rule = rule[rule.index >= rule.index[-1] - pd.Timedelta(days=365*10)]
        nav = (1 + rule).cumprod()
        cagr = (nav.iloc[-1] ** (52/len(rule)) - 1) * 100
        mdd = (nav / nav.cummax() - 1).min() * 100
        print(f"{label}: 近10年 IC13={ic13:.3f} 单指数规则年化={cagr:.1f}% 回撤={mdd:.1f}% 最新F={f_ser.iloc[-1]:+.3f}")
    f_diff = (F_online_like - F_fixed).abs()
    print(f"purge=0 vs purge=4 周度分数平均绝对差 = {f_diff.loc['2015-01-01':].mean():.4f}，闸门正负号(>=0)不一致周数 = {((F_online_like>=0) != (F_fixed>=0)).loc['2015-01-01':].sum()} 周")


if __name__ == "__main__":
    main()
