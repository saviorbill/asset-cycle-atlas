# -*- coding: utf-8 -*-
"""实验：状态自适应权重的估计窗口对比（expanding vs rolling 3y/2y/1y）
对每档窗口重跑 build_indexsix.py（WAW_ROLL_WIN 环境变量），比较六维评分的
样本外预测力（diag IC）与 10 年规则回测（cagr/sharpe/mdd）。
结束后恢复 web/sixdim.js 基线，不影响线上。手动运行，不进 run.py。
"""
import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
SIXDIM = os.path.join(ROOT, "web", "sixdim.js")
BAK = SIXDIM + ".bak_exp"

WINDOWS = [("expanding（现状）", "0"), ("rolling 3 年（156 周）", "156"),
           ("rolling 2 年（104 周）", "104"), ("rolling 1 年（52 周）", "52")]


def read_metrics():
    s = open(SIXDIM, encoding="utf-8").read()
    d = json.loads(re.search(r"window\.WAW\.sixdim=(\{.*\});", s, re.S).group(1))
    rows = {}
    for it in d["indices"]:
        bf = (it.get("backtest") or {}).get("fast") or {}
        st = (bf.get("stats") or {}).get("strategy") or {}
        dg = it.get("diag") or {}
        rows[it["key"]] = dict(
            ic=(dg.get("combo") or {}).get("ic"),
            ic_f=(dg.get("fast") or {}).get("ic"),
            bt_ic=bf.get("ic"),
            cagr=st.get("cagr"), sharpe=st.get("sharpe"), mdd=st.get("mdd"))
    return rows


def main():
    shutil.copy2(SIXDIM, BAK)
    all_res = {}
    try:
        for label, win in WINDOWS:
            print("== 跑 %s ..." % label, flush=True)
            env = dict(os.environ, WAW_ROLL_WIN=win)
            r = subprocess.run(["/usr/bin/python3", os.path.join(SRC, "build_indexsix.py")],
                               env=env, capture_output=True, text=True)
            if r.returncode != 0:
                print(r.stderr[-2000:])
                sys.exit(1)
            all_res[label] = read_metrics()
    finally:
        shutil.copy2(BAK, SIXDIM)
        os.remove(BAK)

    idxs = list(all_res[WINDOWS[0][0]].keys())
    print("\n=== 沪深300（主基准）===")
    hdr = "%-24s %8s %8s %8s %8s %8s" % ("窗口", "综合IC", "回测IC", "年化%", "夏普", "回撤%")
    print(hdr)
    for label, _ in WINDOWS:
        m = all_res[label]["沪深300"]
        print("%-24s %8s %8s %8s %8s %8s" % (label, m["ic"], m["bt_ic"], m["cagr"], m["sharpe"], m["mdd"]))

    print("\n=== 6 指数平均 ===")
    print(hdr)
    for label, _ in WINDOWS:
        ms = [all_res[label][i] for i in idxs]
        avg = lambda k: round(sum(x[k] for x in ms if x[k] is not None) /
                              max(1, sum(1 for x in ms if x[k] is not None)), 2)
        print("%-24s %8s %8s %8s %8s %8s" % (label, avg("ic"), avg("bt_ic"), avg("cagr"), avg("sharpe"), avg("mdd")))

    print("\n=== 分指数明细（综合IC / 夏普）===")
    for i in idxs:
        line = "%-10s" % i
        for label, _ in WINDOWS:
            m = all_res[label][i]
            line += "  %s: %s/%s" % (label.split("（")[0], m["ic"], m["sharpe"])
        print(line)
    json.dump(all_res, open(os.path.join(SRC, "_exp_rolling_result.json"), "w"), ensure_ascii=False, indent=1)
    print("\n明细已存 src/_exp_rolling_result.json；web/sixdim.js 已恢复基线。")


if __name__ == "__main__":
    main()
