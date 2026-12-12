# -*- coding: utf-8 -*-
"""指数端研究：什么位置算底部、底部起涨与超跌反弹的赔率，以及 ML 样本外检验

纪律：
  特征全部为 t 日收盘可见；标签为未来 20 日最大涨幅 ≥15%（底部起涨）/ 未来 3 日最大涨幅 ≥4%（超跌反抽）
  机器学习只做时间序列样本外检验（2005–2018 训练，2019–2026 测试），浅层决策树提取可解释规则
"""
import os
import sys

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.tree import DecisionTreeClassifier, export_text

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV  # noqa: E402

FEATURES = ["pct250", "dd250", "pct500", "r3", "r5", "r10", "r20", "r60", "bias20", "down_streak", "vol20", "vol_chg"]


def load_data(col):
    idx = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    s = idx[col].dropna()
    s = s[s > 0]
    f = pd.DataFrame(index=s.index)
    f["close"] = s
    f["pct250"] = s.rolling(250, min_periods=120).rank(pct=True)
    f["pct500"] = s.rolling(500, min_periods=240).rank(pct=True)
    f["dd250"] = s / s.rolling(250, min_periods=120).max() - 1.0
    for n in (3, 5, 10, 20, 60):
        f[f"r{n}"] = s / s.shift(n) - 1.0
    f["bias20"] = s / s.rolling(20).mean() - 1.0
    f["down_streak"] = (s < s.shift(1)).astype(int).groupby((s >= s.shift(1)).cumsum()).cumsum()
    f["vol20"] = s.pct_change(fill_method=None).rolling(20).std() * np.sqrt(252)
    f["vol_chg"] = f.vol20 / (s.pct_change(fill_method=None).rolling(60).std() * np.sqrt(252))
    f["up3"] = pd.concat([(s.shift(-k) / s - 1.0) for k in range(1, 4)], axis=1).max(axis=1)
    f["up20"] = pd.concat([(s.shift(-k) / s - 1.0) for k in range(1, 21)], axis=1).max(axis=1)
    f["dn20"] = pd.concat([(s.shift(-k) / s - 1.0) for k in range(1, 21)], axis=1).min(axis=1)
    f["y_bottom"] = (f.up20 >= 0.15).astype(int)
    f["y_rebound"] = (f.up3 >= 0.04).astype(int)
    return f.dropna(subset=FEATURES + ["up20", "dn20"])


def independent_events(df, mask, cooldown=20):
    pos = {d: i for i, d in enumerate(df.index)}
    ev, last = [], -10_000
    for d in df[mask].index:
        i = pos[d]
        if i - last > cooldown:
            ev.append(d)
            last = i
    return df.loc[ev]


def main():
    for col in ("中证1000", "沪深300"):
        df = load_data(col)
        print(f"\n================ {col}（{df.index.min().date()} ~ {df.index.max().date()}，{len(df)} 日）================")
        print(f"基准：20日内涨≥15% 占 {df.y_bottom.mean()*100:.1f}%｜3日内涨≥4% 占 {df.y_rebound.mean()*100:.1f}%")

        print("\n【1】位置 × 跌幅：底部起涨（20日内≥15%）独立事件赔率")
        pos_bins = [(-0.01, 0.05), (0.05, 0.15), (0.15, 0.30), (0.30, 0.60), (0.60, 1.01)]
        drop_bins = [(-1, -0.10), (-0.10, -0.05), (-0.05, -0.02), (-0.02, 0.02), (0.02, 1)]
        rows = []
        for p_lo, p_hi in pos_bins:
            for r_lo, r_hi in drop_bins:
                m = (df.pct250 >= p_lo) & (df.pct250 < p_hi) & (df.r20 >= r_lo) & (df.r20 < r_hi)
                ev = independent_events(df, m)
                if len(ev) < 8:
                    continue
                rows.append(dict(
                    分位=f"{int(p_lo*100)}~{int(min(p_hi,1)*100)}%",
                    近20日=f"{int(r_lo*100) if r_lo>-1 else '-99'}~{int(r_hi*100)}%",
                    事件=len(ev), 起涨率=f"{ev.y_bottom.mean()*100:.0f}%",
                    最大涨幅中位=f"{ev.up20.median()*100:+.1f}%",
                    后续最大跌幅中位=f"{ev.dn20.median()*100:+.1f}%",
                    赔率=f"{ev.up20.mean()/abs(ev.dn20.mean()):.2f}",
                ))
        print(pd.DataFrame(rows).to_string(index=False))

        print("\n【2】浅层决策树提取高起涨规则（max_depth=3, min_samples_leaf=50）")
        tr = df[df.index < "2019-01-01"]
        te = df[df.index >= "2019-01-01"]
        dt = DecisionTreeClassifier(max_depth=3, min_samples_leaf=50, class_weight="balanced", random_state=42)
        dt.fit(tr[FEATURES], tr.y_bottom)
        proba_te = dt.predict_proba(te[FEATURES])[:, 1]
        print("样本外（2019–2026）AUC：%.3f｜PR-AUC：%.3f（基准 %.3f）" % (
            roc_auc_score(te.y_bottom, proba_te), average_precision_score(te.y_bottom, proba_te), te.y_bottom.mean()))
        print(export_text(dt, feature_names=FEATURES, decimals=3))

        print("【3】LightGBM 样本外检验（2005–2018 → 2019–2026）")
        clf = lgb.LGBMClassifier(n_estimators=200, max_depth=3, num_leaves=7, learning_rate=0.03,
                                 min_child_samples=80, subsample=0.8, colsample_bytree=0.8, reg_lambda=5.0, verbose=-1)
        clf.fit(tr[FEATURES], tr.y_bottom)
        p_te = clf.predict_proba(te[FEATURES])[:, 1]
        print("底部起涨 样本外 AUC：%.3f｜PR-AUC：%.3f" % (roc_auc_score(te.y_bottom, p_te), average_precision_score(te.y_bottom, p_te)))
        clf_r = lgb.LGBMClassifier(n_estimators=200, max_depth=3, num_leaves=7, learning_rate=0.03,
                                   min_child_samples=80, subsample=0.8, colsample_bytree=0.8, reg_lambda=5.0, verbose=-1)
        clf_r.fit(tr[FEATURES], tr.y_rebound)
        pr_te = clf_r.predict_proba(te[FEATURES])[:, 1]
        print("超跌反抽 样本外 AUC：%.3f｜PR-AUC：%.3f（基准 %.3f）" % (
            roc_auc_score(te.y_rebound, pr_te), average_precision_score(te.y_rebound, pr_te), te.y_rebound.mean()))
        imp = pd.Series(clf.booster_.feature_importance("gain"), index=FEATURES).sort_values(ascending=False)
        print("特征重要性（gain）：", (imp / imp.sum() * 100).round(1).to_dict())

        print("【4】高赔率组合条件筛选（独立事件）")
        cands = [
            ("pct250≤5% & r20≤-5%", (df.pct250 <= 0.05) & (df.r20 <= -0.05)),
            ("pct250≤10% & r20≤-8%", (df.pct250 <= 0.10) & (df.r20 <= -0.08)),
            ("dd250≤-25% & r20≤-8%", (df.dd250 <= -0.25) & (df.r20 <= -0.08)),
            ("dd250≤-30% & pct250≤5%", (df.dd250 <= -0.30) & (df.pct250 <= 0.05)),
            ("pct250≤15% & r5≤-6%", (df.pct250 <= 0.15) & (df.r5 <= -0.06)),
            ("pct250≤10% & r10≤-8%", (df.pct250 <= 0.10) & (df.r10 <= -0.08)),
            ("dd250≤-25% & r5≤-5%", (df.dd250 <= -0.25) & (df.r5 <= -0.05)),
            ("r5≤-6%（纯超跌）", df.r5 <= -0.06),
            ("r3≤-4%（纯超跌）", df.r3 <= -0.04),
            ("bias20≤-8%（乖离超跌）", df.bias20 <= -0.08),
        ]
        out = []
        for name, m in cands:
            ev = independent_events(df, m)
            if len(ev) >= 5:
                out.append(dict(条件=name, 事件=len(ev), 起涨率15=f"{ev.y_bottom.mean()*100:.0f}%",
                                反抽率3日4=f"{ev.y_rebound.mean()*100:.0f}%", 涨幅中位=f"{ev.up20.median()*100:+.1f}%",
                                赔率=f"{ev.up20.mean()/abs(ev.dn20.mean()):.2f}"))
        print(pd.DataFrame(out).to_string(index=False))


if __name__ == "__main__":
    main()
