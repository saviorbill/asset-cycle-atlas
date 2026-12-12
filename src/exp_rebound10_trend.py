# -*- coding: utf-8 -*-
"""研究：①3~5 日反弹 ≥10% 的机会能否提前识别；②180~270 天中长期趋势策略在股指上的表现

Part 1：22 年各指数 3~5 日反弹 ≥10% 的频率、事前特征、LightGBM 时间序列样本外检验（2005–2018 → 2019–2026）
Part 2：MA180/MA250、120/250 动量、120/60 唐奇安通道等中长期趋势择时回测（扣单边万 2 成本）
"""
import os
import sys
from collections import Counter

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV  # noqa: E402

FEATURES = ["pct250", "dd250", "r3", "r5", "r10", "r20", "r60", "bias20", "down_streak", "vol20"]


def load_idx(col):
    idx = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    s = idx[col].dropna()
    return s[s > 0].loc["2005-01-01":]


def make_feat(s):
    f = pd.DataFrame(index=s.index)
    f["close"] = s
    f["pct250"] = s.rolling(250, min_periods=120).rank(pct=True)
    f["dd250"] = s / s.rolling(250, min_periods=120).max() - 1.0
    for n in (3, 5, 10, 20, 60):
        f[f"r{n}"] = s / s.shift(n) - 1.0
    f["bias20"] = s / s.rolling(20).mean() - 1.0
    f["down_streak"] = (s < s.shift(1)).astype(int).groupby((s >= s.shift(1)).cumsum()).cumsum()
    f["vol20"] = s.pct_change(fill_method=None).rolling(20).std() * np.sqrt(252)
    f["up5"] = pd.concat([(s.shift(-k) / s - 1.0) for k in range(1, 6)], axis=1).max(axis=1)
    f["y10"] = (f.up5 >= 0.10).astype(int)
    return f.dropna(subset=FEATURES + ["up5"])


def perf(ret):
    ret = ret.dropna()
    if len(ret) < 100:
        return None
    nav = (1 + ret).cumprod()
    yrs = len(ret) / 244.0
    cagr = (nav.iloc[-1] ** (1 / yrs) - 1) * 100
    vol = ret.std() * np.sqrt(244) * 100
    sh = ret.mean() * 244 / (ret.std() * np.sqrt(244)) if ret.std() > 0 else 0
    mdd = (nav / nav.cummax() - 1).min() * 100
    return dict(cagr=round(cagr, 1), vol=round(vol, 1), sharpe=round(sh, 2), mdd=round(mdd, 1), nav=round(nav.iloc[-1], 2))


def part1_rebound10():
    print("================ Part 1：3~5 日反弹 ≥10% 的机会 ================")
    for col in ("中证1000", "沪深300", "上证50"):
        s = load_idx(col)
        f = make_feat(s)
        pos = {d: i for i, d in enumerate(f.index)}
        ev, last = [], -10_000
        for d in f[f.y10 == 1].index:
            if pos[d] - last > 10:
                ev.append(d)
                last = pos[d]
        yrs = len(s) / 244.0
        by_5y = Counter((d.year // 5) * 5 for d in ev)
        print(f"\n--- {col}：{yrs:.1f} 年共 {len(ev)} 次（年均 {len(ev)/yrs:.1f} 次）｜5年段分布：{dict(sorted(by_5y.items()))} ---")
        e_df = f.loc[ev]
        no_df = f.drop(index=ev)
        cmp = pd.DataFrame({
            "反弹≥10%前中位": e_df[["pct250", "dd250", "r5", "r10", "r20", "bias20", "vol20", "down_streak"]].median(),
            "其余交易日中位": no_df[["pct250", "dd250", "r5", "r10", "r20", "bias20", "vol20", "down_streak"]].median(),
        })
        print(cmp.round(3).to_string())

        tr = f[f.index < "2019-01-01"]
        te = f[f.index >= "2019-01-01"]
        clf = lgb.LGBMClassifier(n_estimators=200, max_depth=3, num_leaves=7, learning_rate=0.03,
                                 min_child_samples=80, subsample=0.8, colsample_bytree=0.8, reg_lambda=5.0, verbose=-1)
        clf.fit(tr[FEATURES], tr.y10)
        p = clf.predict_proba(te[FEATURES])[:, 1]
        base = te.y10.mean()
        top10 = te[p >= np.quantile(p, 0.90)]
        print("ML 样本外（2019–2026）：AUC %.3f｜PR-AUC %.3f（基准 %.3f）｜评分前 10%% 交易日命中率 %.1f%%（提升 %.1f 倍）"
              % (roc_auc_score(te.y10, p), average_precision_score(te.y10, p), base, top10.y10.mean() * 100, top10.y10.mean() / base))
        imp = pd.Series(clf.booster_.feature_importance("gain"), index=FEATURES).sort_values(ascending=False)
        print("特征重要性：", (imp / imp.sum() * 100).round(1).to_dict())

        cands = [
            ("r10≤-8%", f.r10 <= -0.08),
            ("r5≤-6%", f.r5 <= -0.06),
            ("bias20≤-7%", f.bias20 <= -0.07),
            ("r10≤-6% 且 bias20≤-5%", (f.r10 <= -0.06) & (f.bias20 <= -0.05)),
            ("r20≤-10% 且 vol20≥30%", (f.r20 <= -0.10) & (f.vol20 >= 0.30)),
        ]
        rows = []
        for name, m in cands:
            ev2, last = [], -10_000
            for d in f[m].index:
                if pos[d] - last > 10:
                    ev2.append(d)
                    last = pos[d]
            sub = f.loc[ev2]
            if len(sub) >= 5:
                rows.append(dict(规则=name, 事件=len(sub), 命中率=f"{sub.y10.mean()*100:.0f}%",
                                 提升=f"{sub.y10.mean()/f.y10.mean():.1f}x", 最大涨幅中位=f"{sub.up5.median()*100:+.1f}%"))
        print(pd.DataFrame(rows).to_string(index=False))


def part2_trend():
    print("\n================ Part 2：180~270 天中长期趋势策略（2006 起，扣单边万2）================")
    for col in ("中证1000", "沪深300", "上证50"):
        s = load_idx(col)
        r = s.pct_change(fill_method=None).fillna(0.0)
        ma120, ma180, ma250 = s.rolling(120).mean(), s.rolling(180).mean(), s.rolling(250).mean()
        mom180 = s / s.shift(180) - 1.0
        mom250 = s / s.shift(250) - 1.0
        hi120 = s.rolling(120).max().shift(1)
        lo60 = s.rolling(60).min().shift(1)
        # 状态机：唐奇安 120/60
        don = pd.Series(0.0, index=s.index)
        st = 0.0
        for i in range(250, len(s)):
            if st == 0 and s.iloc[i] > hi120.iloc[i]:
                st = 1.0
            elif st == 1 and s.iloc[i] < lo60.iloc[i]:
                st = 0.0
            don.iloc[i] = st
        sigs = {
            "买入持有": pd.Series(1.0, index=s.index),
            "收盘>MA180": (s > ma180).astype(float),
            "收盘>MA250": (s > ma250).astype(float),
            "MA120>MA250": (ma120 > ma250).astype(float),
            "180日动量>0": (mom180 > 0).astype(float),
            "250日动量>0": (mom250 > 0).astype(float),
            "唐奇安120/60": don,
        }
        rows = []
        for name, pos in sigs.items():
            pos = pos.shift(1).fillna(0.0)
            turnover = pos.diff().abs().fillna(0.0)
            strat_r = pos * r - turnover * 0.0002
            st = perf(strat_r.loc["2006-01-01":])
            bh = perf(r.loc["2006-01-01":])
            rows.append(dict(规则=name, 年化=f"{st['cagr']:+.1f}%", 波动=f"{st['vol']:.1f}%",
                             夏普=f"{st['sharpe']:.2f}", 最大回撤=f"{st['mdd']:.1f}%",
                             持仓占比=f"{pos.loc['2006-01-01':].mean()*100:.0f}%", 年换手=f"{turnover.loc['2006-01-01':].sum()/20:.1f}次"))
        print(f"\n--- {col} ---")
        print(pd.DataFrame(rows).to_string(index=False))


if __name__ == "__main__":
    part1_rebound10()
    part2_trend()
