# -*- coding: utf-8 -*-
"""GP 挑战者发生器（2026-12-06）：有边界的表达式搜索 → src/gp_factors.json

纪律（AGENTS.md 约定）：
- 机器负责提出假设，统计负责否决假设：GP 只做"候选生成"，入选必须过与人工因子
  相同的因子工厂三重检验（build_factor_factory.py 每周重检，gp_* 候选自动参与）
- 边界：算子集 {+,−,×,÷(保护)} ∪ {ts_mean, ts_std, ts_delta, ts_rank}(窗口 4/13/26/52)，
  表达式深度 ≤ 3，叶子只用因子面板与沪深300 价格原语（全部为 trailing，无未来函数）
- 训练/验证切分：≤2019 训练、2020+ 验证；多重检验控制：搜索 2000 个表达式，
  入围门槛提高到 |IC_train|≥0.04 且验证期同号 |IC_val|≥0.03（普通候选为 0.03）
- 相关性惩罚：与现有因子池 |corr|>0.7 丢弃；入选者之间 |corr|>0.7 去重
输出：src/gp_factors.json（表达式树 + 训练/验证 IC），供 build_factor_factory.py 加载。
手动运行（每季度或因子池大改后重跑），不进 run.py。
"""
import json
import os
import random
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, CACHE_DIR  # noqa: E402

OUT = os.path.join(ROOT, "src", "gp_factors.json")
TRAIN_END = "2019-12-31"
N_ROUND1, N_ROUND2, TOP_MUT = 1500, 500, 50
MIN_IC_TRAIN, MIN_IC_VAL = 0.04, 0.03
CORR_CAP = 0.7
WINS = [4, 13, 26, 52]
random.seed(20261206)

BIN_OPS = ["add", "sub", "mul", "div"]
UN_OPS = ["ts_mean", "ts_std", "ts_delta", "ts_rank"]


def ev(node, L):
    """求值表达式树。node: ("leaf",name) | ("bin",op,a,b) | ("un",op,child,win)"""
    if node[0] == "leaf":
        return L[node[1]]
    if node[0] == "bin":
        a, b = ev(node[2], L), ev(node[3], L)
        if node[1] == "add":
            return a + b
        if node[1] == "sub":
            return a - b
        if node[1] == "mul":
            return a * b
        return a / b.where(b.abs() > 1e-12)
    c = ev(node[2], L)
    w = node[3]
    if node[1] == "ts_mean":
        return c.rolling(w, min_periods=max(2, w // 2)).mean()
    if node[1] == "ts_std":
        return c.rolling(w, min_periods=max(2, w // 2)).std()
    if node[1] == "ts_delta":
        return c - c.shift(w)
    return c.rolling(w, min_periods=max(2, w // 2)).rank(pct=True)


def depth(node):
    if node[0] == "leaf":
        return 0
    if node[0] == "bin":
        return 1 + max(depth(node[2]), depth(node[3]))
    return 1 + depth(node[2])


def rand_node(leaves, d):
    if d <= 0 or random.random() < 0.3:
        return ("leaf", random.choice(leaves))
    if random.random() < 0.55:
        return ("bin", random.choice(BIN_OPS), rand_node(leaves, d - 1), rand_node(leaves, d - 1))
    return ("un", random.choice(UN_OPS), rand_node(leaves, d - 1), random.choice(WINS))


def mutate(node, leaves):
    """单点变异：替换一个随机子树。"""
    if node[0] == "leaf" or random.random() < 0.35:
        return rand_node(leaves, 2)
    if node[0] == "bin":
        if random.random() < 0.5:
            return ("bin", mutate_op(node[1], BIN_OPS), mutate(node[2], leaves), node[3])
        return ("bin", node[1], node[2], mutate(node[3], leaves))
    return ("un", mutate_op(node[1], UN_OPS), mutate(node[2], leaves),
            random.choice(WINS) if random.random() < 0.3 else node[3])


def mutate_op(cur, ops):
    return random.choice([o for o in ops if o != cur])


def fmt(node):
    if node[0] == "leaf":
        return node[1]
    if node[0] == "bin":
        sym = {"add": "+", "sub": "-", "mul": "*", "div": "/"}[node[1]]
        return "(%s %s %s)" % (fmt(node[2]), sym, fmt(node[3]))
    return "%s(%s,%d)" % (node[1], fmt(node[2]), node[3])


def main():
    # ---------- 叶子池 ----------
    fp = pd.read_parquet(os.path.join(CACHE_DIR, "factor_panel.parquet"))
    wd = fp.index
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    s = px["沪深300"].replace(0, np.nan).resample("W-FRI").last().reindex(wd).ffill()
    ret = s.pct_change()
    L = {}
    for c in fp.columns:
        v = pd.to_numeric(fp[c], errors="coerce")
        if v.notna().sum() > 300:
            L["fp_" + c] = v
    L.update({
        "mom4": s / s.shift(4) - 1, "mom13": s / s.shift(13) - 1,
        "mom26": s / s.shift(26) - 1, "mom52": s / s.shift(52) - 1,
        "dd52": s / s.rolling(52).max() - 1, "dd156": s / s.rolling(156, min_periods=52).max() - 1,
        "vol13": ret.rolling(13).std(), "ma52dev": s / s.rolling(52).mean() - 1,
        "up20": (ret > 0).rolling(20).mean() - 0.5, "rev5": -(s / s.shift(5) - 1),
        "range_pos13": (s - s.rolling(13).min()) / (s.rolling(13).max() - s.rolling(13).min()).replace(0, np.nan) - 0.5,
    })
    leaves = sorted(L)
    fwd4 = s.shift(-4) / s - 1
    fwd13 = s.shift(-13) / s - 1
    tr = slice(None, TRAIN_END)
    va = slice("2020-01-01", None)

    # 现有因子池（相关性惩罚基准）：叶子本身 + 沪深300 常用 z 因子
    base_pool = {k: v for k, v in L.items()}

    def ic_of(x, fwd, sl):
        df = pd.concat([x[sl], fwd[sl]], axis=1).dropna()
        if len(df) < 104:
            return None
        return float(df.iloc[:, 0].corr(df.iloc[:, 1], method="spearman"))

    def screen(node):
        try:
            x = ev(node, L)
        except Exception:  # noqa: BLE001
            return None
        if not isinstance(x, pd.Series) or x.notna().sum() < 300 or x.std() < 1e-10:
            return None
        ic_tr = ic_of(x, fwd4, tr)
        if ic_tr is None or abs(ic_tr) < MIN_IC_TRAIN:
            return None
        ic_va = ic_of(x, fwd4, va)
        if ic_va is None or np.sign(ic_va) != np.sign(ic_tr) or abs(ic_va) < MIN_IC_VAL:
            return None
        xr = x.rank()
        for b in base_pool.values():
            df = pd.concat([xr, b.rank()], axis=1).dropna()
            if len(df) > 104 and abs(df.iloc[:, 0].corr(df.iloc[:, 1])) > CORR_CAP:
                return None
        return dict(ic_train=round(ic_tr, 3), ic_val=round(ic_va, 3), x=x)

    # ---------- 第一轮：随机搜索 ----------
    tested, hits = 0, []
    for _ in range(N_ROUND1):
        node = rand_node(leaves, 3)
        if depth(node) > 3:
            continue
        tested += 1
        r = screen(node)
        if r:
            hits.append(dict(node=node, expr=fmt(node), ic_train=r["ic_train"], ic_val=r["ic_val"], x=r["x"]))
    print("第一轮：测试 %d，入围 %d" % (tested, len(hits)))

    # ---------- 第二轮：对 top 变异 ----------
    hits.sort(key=lambda h: -abs(h["ic_train"]))
    seeds = hits[:TOP_MUT]
    for _ in range(N_ROUND2):
        if not seeds:
            break
        node = mutate(random.choice(seeds)["node"], leaves)
        if depth(node) > 3:
            continue
        tested += 1
        r = screen(node)
        if r:
            hits.append(dict(node=node, expr=fmt(node), ic_train=r["ic_train"], ic_val=r["ic_val"], x=r["x"]))
    print("第二轮后：累计测试 %d，入围 %d" % (tested, len(hits)))

    # ---------- 去重（入选者之间相关性）+ 排序 ----------
    hits.sort(key=lambda h: -(abs(h["ic_train"]) + abs(h["ic_val"])))
    kept = []
    for h in hits:
        dup = False
        for k in kept:
            df = pd.concat([h["x"].rank(), k["x"].rank()], axis=1).dropna()
            if len(df) > 104 and abs(df.iloc[:, 0].corr(df.iloc[:, 1])) > CORR_CAP:
                dup = True
                break
        if not dup:
            kept.append(h)
        if len(kept) >= 8:
            break

    out = []
    print("\n=== 入选表达式（%d 个，测试总数 %d，门槛 train|IC|≥%.2f & val 同号≥%.2f，相关性<%.1f）==="
          % (len(kept), tested, MIN_IC_TRAIN, MIN_IC_VAL, CORR_CAP))
    for i, h in enumerate(kept):
        gid = "gp_%d" % (i + 1)
        sign = 1 if h["ic_train"] > 0 else -1
        x = h["x"] * sign      # 方向统一：使 IC 为正
        # 增量 IC（对 13 周动量基线正交化，4 周前向）
        base = L["mom13"]
        df = pd.concat([x, base, fwd4], axis=1).dropna()
        df.columns = ["x", "b", "f"]
        beta = df["x"].cov(df["b"]) / df["b"].var()
        inc = float((df["x"] - beta * df["b"]).corr(df["f"], method="spearman"))
        rec = dict(id=gid, expr=h["expr"], sign=sign,
                   ic_train=h["ic_train"], ic_val=h["ic_val"], inc4=round(inc, 3),
                   tree=h["node"])
        out.append(rec)
        print("  %s  train %+.3f  val %+.3f  增量 %+.3f  %s" % (gid, h["ic_train"], h["ic_val"], inc, h["expr"]))

    json.dump(dict(asof=str(wd[-1].date()), tested=tested, factors=out),
              open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    print("\n→ %s（%d 个入选，供 build_factor_factory.py 每周复检）" % (OUT, len(out)))


if __name__ == "__main__":
    main()
