# -*- coding: utf-8 -*-
"""板块轮动：CSCV/PBO + walk-forward + 参数族统计。依赖 exp_sector_overfit 的复刻回测。"""
import sys
import itertools
import numpy as np
import pandas as pd
from scipy.stats import norm

sys.path.insert(0, "src")
import exp_sector_overfit as E  # noqa: E402

BUF = [0, 1, 2, 3, 4, 5, 6]
GF = [-0.3, -0.2, -0.15, -0.1, 0.0]
GH = [-0.8, -0.65, -0.5]


def sr_ann(x):
    s = x.std()
    return float(x.mean() / s * np.sqrt(52)) if s > 0 else np.nan


def main():
    P = E.prepare()
    combos = list(itertools.product(BUF, GF, GH))
    rows = []
    R = {}
    for b, gf, gh in combos:
        r = E.run(P, main_buf=b, gate_full=gf, gate_half=gh)
        wk = (1 + r).resample("W-FRI").prod() - 1
        R[(b, gf, gh)] = wk.values
        rows.append(dict(buf=b, gf=gf, gh=gh, sharpe=sr_ann(wk), cagr=E.stats(r)["cagr"]))
    df = pd.DataFrame(rows)
    print("参数族 %d 个：sharpe 中位 %.2f ｜ p90 %.2f ｜ max %.2f，最大为 %s" % (
        len(df), df.sharpe.median(), df.sharpe.quantile(.9), df.sharpe.max(),
        df.loc[df.sharpe.idxmax(), ["buf", "gf", "gh", "sharpe"]].to_dict()))
    print("基准 (3,-0.15,-0.65) sharpe %.2f，分位 %.0f%%" % (
        df.loc[(df.buf == 3) & (df.gf == -0.15) & (df.gh == -0.65), "sharpe"].iloc[0],
        100 * (df.sharpe <= df.loc[(df.buf == 3) & (df.gf == -0.15) & (df.gh == -0.65), "sharpe"].iloc[0]).mean()))

    M = np.column_stack([R[c] for c in combos])   # T x N
    T, N = M.shape
    S = 8
    bnd = np.linspace(0, T, S + 1).astype(int)
    blocks = [np.arange(bnd[i], bnd[i + 1]) for i in range(S)]
    picks = list(itertools.combinations(range(S), S // 2))
    logits = []
    below = 0
    for sel in picks:
        is_idx = np.concatenate([blocks[i] for i in sel])
        oos_idx = np.concatenate([blocks[i] for i in range(S) if i not in sel])
        mu_is, sd_is = M[is_idx].mean(0), M[is_idx].std(0)
        sr_is = np.where(sd_is > 0, mu_is / sd_is, -np.inf)
        best = int(np.argmax(sr_is))
        oos = M[oos_idx]
        sr_oos = np.where(oos.std(0) > 0, oos.mean(0) / oos.std(0), -np.inf)
        rank = (sr_oos < sr_oos[best]).sum() / N
        below += rank < 0.5
        logits.append(np.log(max(rank, 1e-4) / (1 - min(rank, 1 - 1e-4))))
    pbo = below / len(picks)
    print("CSCV S=%d, %d 组合：PBO = %.1f%%，logit 中位 %.2f" % (S, len(picks), pbo * 100, np.median(logits)))

    # ---- walk-forward：每年用此前全部数据选参数，下一年用选出参数 ----
    years = list(range(2018, 2027))
    idx = pd.date_range("2017-01-06", periods=T, freq="W-FRI")
    wf = pd.Series(0.0, index=pd.Series(range(len(years)), dtype=int))
    rec = []
    for i, y in enumerate(years):
        train = idx.year < y
        test = idx.year == y
        mu_is, sd_is = M[train].mean(0), M[train].std(0)
        sr_is = np.where(sd_is > 0, mu_is / sd_is, -np.inf)
        best = int(np.argmax(sr_is))
        oos = (1 + M[test][:, best]).prod() - 1
        wf.iloc[i] = oos
        rec.append(dict(year=y, picked=combos[best], sharpe_is=round(float(sr_is[best]), 2), oos=round(float(oos) * 100, 1)))
    for rr in rec:
        print("  WF", rr)
    print("walk-forward 复合年化≈ %.1f%%（拼接测试年收益）" % (
        (((1 + wf).prod()) ** (1 / 9) - 1) * 100))


if __name__ == "__main__":
    main()
