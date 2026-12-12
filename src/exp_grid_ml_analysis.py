# -*- coding: utf-8 -*-
"""网格搜索结果分析：参数高原（中位数赔率）、LightGBM 参数重要性、Top 组合逐年稳健性"""
import os
import sys

import lightgbm as lgb
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV = os.path.join(ROOT, "src", "option_grid_results.csv")


def main():
    df = pd.read_csv(CSV)
    df["类别"] = np.where(df.信号.str.startswith("B"), "底部埋伏", "超跌反弹")
    print(f"共 {len(df):,} 条有效组合记录")

    for code in ("MO", "IO"):
        sub = df[(df.标的 == code) & (df.笔数 >= 5)].copy()
        print(f"\n================ {code}（笔数≥5，共 {len(sub):,} 组）================")
        print("【参数高原：各维度中位数赔率 PF（全部信号混合，观察稳健区间而非孤立极值）】")
        for cat in ("底部埋伏", "超跌反弹"):
            s2 = sub[sub.类别 == cat]
            print(f"\n-- {cat} --")
            for col in ("信号", "期限", "虚值", "持有", "仓位"):
                g = s2.groupby(col).agg(组合数=("赔率PF", "count"), 中位PF=("赔率PF", "median"),
                                        中位剔后盈亏=("剔24_08_09", "median"), 中位最大倍数=("最大单笔倍数", "median"),
                                        正收益占比=("剔24_08_09", lambda x: round((x > 0).mean() * 100, 1)))
                print(f"按{col}：")
                print(g.sort_values("中位PF", ascending=False).round(2).to_string())

        X = pd.get_dummies(sub[["类别", "信号", "期限", "虚值", "持有", "仓位"]])
        y = np.clip(sub.赔率PF, 0, 15)
        model = lgb.LGBMRegressor(n_estimators=300, max_depth=4, num_leaves=15, learning_rate=0.03,
                                  min_child_samples=40, reg_lambda=5.0, verbose=-1)
        model.fit(X, y)
        imp = pd.Series(model.booster_.feature_importance("gain"), index=X.columns).sort_values(ascending=False)
        print("\n【LightGBM 赔率 PF 驱动因素（gain 占比 %）】")
        print((imp.head(12) / imp.sum() * 100).round(1).to_string())

        print("\n【综合 Top 10（剔 24-08/09 净盈亏 > 0 且赔率 PF 最高，要求 PF≥1.8）】")
        top = sub[(sub.剔24_08_09 > 0) & (sub.赔率PF >= 1.8)].sort_values("赔率PF", ascending=False).head(10)
        print(top.to_string(index=False))


if __name__ == "__main__":
    main()
