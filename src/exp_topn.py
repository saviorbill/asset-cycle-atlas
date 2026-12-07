# -*- coding: utf-8 -*-
"""实验：Top2（现状）vs Top4 等权+正分过滤+空位现金（WAW_ALLOC_TOPN）
结束后恢复 web/alloc.js 基线。手动运行，不进 run.py。
"""
import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ALLOC = os.path.join(ROOT, "web", "alloc.js")
BAK = ALLOC + ".bak_exp"


def read_stats():
    s = open(ALLOC, encoding="utf-8").read()
    d = json.loads(re.search(r"window\.WAW\.alloc=(\{.*\});", s, re.S).group(1))
    return d["backtest"]["stats"], d.get("turnover"), [r["name"] for r in d["ranking"] if r["pick"]]


def main():
    shutil.copy2(ALLOC, BAK)
    res = {}
    try:
        for label, n in [("Top2（现状）", "2"), ("Top4+正分过滤+空位现金", "4")]:
            print("== 跑 %s ..." % label, flush=True)
            env = dict(os.environ, WAW_ALLOC_TOPN=n)
            r = subprocess.run(["/usr/bin/python3", os.path.join(ROOT, "src", "build_alloc.py")],
                               env=env, capture_output=True, text=True)
            if r.returncode != 0:
                print(r.stderr[-1500:])
                sys.exit(1)
            res[label] = read_stats()
    finally:
        shutil.copy2(BAK, ALLOC)
        os.remove(BAK)

    for scope, key in [("闸门后组合（本策略）", "gated"), ("无闸门 TopN", "strategy")]:
        print("\n=== %s ===" % scope)
        print("%-26s %8s %8s %8s %8s %8s %8s" % ("版本", "年化%", "夏普", "回撤%", "波动%", "Sortino", "换手"))
        for label, (st, to, picks) in res.items():
            g = st[key]
            print("%-26s %8s %8s %8s %8s %8s %8s" % (label, g["cagr"], g["sharpe"], g["mdd"], g["vol"], g.get("sortino"), to))
    print("\nTop4 版当前持仓：", res["Top4+正分过滤+空位现金"][2])


if __name__ == "__main__":
    main()
