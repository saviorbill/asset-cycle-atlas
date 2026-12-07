# -*- coding: utf-8 -*-
"""实验：白银（伦敦银现货）进组合资产池的对比回测（WAW_ALLOC_SILVER off/on 各跑一遍 build_alloc.py）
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
    st = d["backtest"]["stats"]
    picks = [r["name"] for r in d["ranking"] if r["pick"]]
    return st, picks, d.get("asof")


def main():
    shutil.copy2(ALLOC, BAK)
    res = {}
    try:
        for label, env_v in [("10 资产（现状）", "0"), ("11 资产（+白银）", "1")]:
            print("== 跑 %s ..." % label, flush=True)
            env = dict(os.environ, WAW_ALLOC_SILVER=env_v)
            r = subprocess.run(["/usr/bin/python3", os.path.join(ROOT, "src", "build_alloc.py")],
                               env=env, capture_output=True, text=True)
            if r.returncode != 0:
                print(r.stderr[-1500:])
                sys.exit(1)
            res[label] = read_stats()
    finally:
        shutil.copy2(BAK, ALLOC)
        os.remove(BAK)

    print("\n=== 组合对比（闸门后组合 gated）===")
    print("%-18s %8s %8s %8s %8s %8s" % ("版本", "年化%", "夏普", "回撤%", "波动%", "Sortino"))
    for label, (st, picks, _) in res.items():
        g = st["gated"]
        print("%-18s %8s %8s %8s %8s %8s" % (label, g["cagr"], g["sharpe"], g["mdd"], g["vol"], g.get("sortino")))
    print("\n（参照）无闸门 Top2：")
    for label, (st, picks, _) in res.items():
        g = st["strategy"]
        print("%-18s %8s %8s %8s %8s %8s" % (label, g["cagr"], g["sharpe"], g["mdd"], g["vol"], g.get("sortino")))
    print("\n加白银版当前持仓：", res["11 资产（+白银）"][1])


if __name__ == "__main__":
    main()
