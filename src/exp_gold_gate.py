# -*- coding: utf-8 -*-
"""实验：黄金六维闸门接入组合的回测对比（WAW_GOLD_GATE off/on 各跑一遍 build_alloc.py）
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
    return {k: st[k] for k in ("strategy", "gated", "equal_weight")}, d.get("asof")


def main():
    shutil.copy2(ALLOC, BAK)
    res = {}
    try:
        for label, env_v in [("无黄金闸门（现状）", "0"), ("加黄金六维闸门", "1")]:
            print("== 跑 %s ..." % label, flush=True)
            env = dict(os.environ, WAW_GOLD_GATE=env_v)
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
    hdr = "%-22s %8s %8s %8s %8s %8s" % ("版本", "年化%", "夏普", "回撤%", "波动%", "Sortino")
    print(hdr)
    for label, (st, _) in res.items():
        g = st["gated"]
        print("%-22s %8s %8s %8s %8s %8s" % (label, g["cagr"], g["sharpe"], g["mdd"], g["vol"], g.get("sortino")))
    print("\n（参照）Top2 轮动无闸门 / 7 股指等权：")
    st0 = res["无黄金闸门（现状）"][0]
    for k in ("strategy", "equal_weight"):
        s = st0[k]
        print("%-22s %8s %8s %8s %8s %8s" % (k, s["cagr"], s["sharpe"], s["mdd"], s["vol"], s.get("sortino")))


if __name__ == "__main__":
    main()
