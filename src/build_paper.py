# -*- coding: utf-8 -*-
"""实盘模拟盘（paper trading）→ web/paper.js

规则（与策略页口径一致、可审计）：
- 每周五收盘后评分（复用 alloc.js 的 Top2 持仓信号 + 沪深300 六维闸门）
- 下周一以**开盘价**成交（信号到执行间隔 1 个交易日，模拟真实操作）
- 双边万五成本；ETF 按整数份额记账（不允许碎股），买入余款留在现金并按短融ETF日收益计息（逆回购/货基近似）；虚拟本金 100 万
- 状态持久化：应用数据/paper_state.json（持仓/现金/挂起订单/净值/成交记录）
- 每次运行为幂等：先结算已到执行日且开盘价入库的挂起订单 → 逐日估值 → 再按最新信号挂单
- 估值用收盘价；净值曲线与同窗口"回测口径"（周五收盘调仓）对照，展示执行时点差异
"""
import json
import os
import re
import sys
from datetime import timedelta

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR, APP_DATA, CACHE_DIR  # noqa: E402

WEB = os.path.join(ROOT, "web")
STATE = os.path.join(APP_DATA, "paper_state.json")
OUT = os.path.join(WEB, "paper.js")
INIT_CAP = 1_000_000.0
COST = 0.0005
DEFAULT_NAME2CODE = {
    "红利低波": "512890.SH", "创成长": "159967.SZ", "创业板指": "159915.SZ", "中证1000": "512100.SH",
    "黄金ETF": "518880.SH", "国债ETF": "511260.SH", "纳指ETF": "513100.SH", "白银": "161226.SZ",
    "短融ETF": "511360.SH",
}
EQ_NAMES = {"红利低波", "创成长", "创业板指", "中证1000"}


def load_js(name, var):
    s = open(os.path.join(WEB, name), encoding="utf-8").read()
    return json.loads(re.search(r"window\.WAW\.%s=(\{.*\});" % var, s, re.S).group(1))


def resolve_codes():
    m = dict(DEFAULT_NAME2CODE)
    try:
        m.update(load_js("alloc.js", "alloc").get("etf_codes") or {})
    except Exception:
        pass
    return m


def load_px(codes):
    d = pd.read_csv(os.path.join(DATA_DIR, "alt_etf_daily.csv"),
                    usecols=["ts_code", "trade_date", "open", "close"])
    extra_pq = os.path.join(CACHE_DIR, "selected_etf_daily.parquet")
    if os.path.exists(extra_pq):
        ex = pd.read_parquet(extra_pq, columns=["ts_code", "trade_date", "open", "close"])
        d = pd.concat([d, ex], ignore_index=True)
    d["trade_date"] = pd.to_datetime(d["trade_date"].astype(str))
    px = {}
    for c, g in d.groupby("ts_code"):
        px[c] = g.drop_duplicates("trade_date", keep="last").set_index("trade_date").sort_index()
    return px


def next_monday(d):
    d = pd.Timestamp(d)
    return d + timedelta(days=(7 - d.weekday()) % 7 or 7)


def target_weights(codes):
    """从 alloc.js 的 signal（最近已完成的周五正式信号）读取目标权重，与回测信号严格一致。"""
    A = load_js("alloc.js", "alloc")
    cash_code = codes["短融ETF"]
    sig = A.get("signal")
    if sig:
        f300 = float(sig["f_score"] or 0.0)
        gm = float(sig["gate_mult"])
        picks = list(sig["picks"])
        asof = sig["date"]
    else:
        S = load_js("sixdim.js", "sixdim")
        i300 = next(x for x in S["indices"] if x["key"] == "沪深300")
        f300 = i300["scores"]["fast"] or 0
        gm = 1.0 if f300 >= 0 else (0.5 if f300 >= -0.4 else 0.0)
        picks = [r["name"] for r in A["ranking"] if r["pick"]]
        asof = A["asof"]
    tw = {}
    for p in picks:
        if p in EQ_NAMES:
            tw[codes[p]] = tw.get(codes[p], 0) + 0.5 * gm
            if gm < 1:
                tw[cash_code] = tw.get(cash_code, 0) + 0.5 * (1 - gm)
        else:
            tw[codes[p]] = tw.get(codes[p], 0) + 0.5
    tw = {k: v for k, v in tw.items() if v > 1e-6}
    return tw, asof, bool(gm >= 1), picks


def main():
    codes = resolve_codes()
    code2name = {v: k for k, v in codes.items()}
    cash_code = codes["短融ETF"]
    px = load_px(codes)
    data_max = max(df.index.max() for df in px.values())

    if os.path.exists(STATE):
        st = json.load(open(STATE, encoding="utf-8"))
    else:
        st = dict(inception=None, cash=INIT_CAP, positions={}, pending=None,
                  nav=[], trades=[], last_signal_asof=None)

    # ---------- 1. 结算挂起订单（执行日开盘价已入库） ----------
    pdg = st.get("pending")
    if pdg:
        ed_req = pd.Timestamp(pdg["exec_date"])
        need_c = sorted(set(list(pdg["target"].keys()) + list(st["positions"].keys())))
        ok = all(c in px for c in need_c)
        ed = None
        if ok:
            avail_days = None
            for c in need_c:
                ds = px[c].index[(px[c].index >= ed_req) & (px[c].index <= data_max)]
                if len(ds) == 0:
                    ok = False
                    break
                avail_days = ds[0] if avail_days is None else max(avail_days, ds[0])
            if ok and avail_days is not None and avail_days <= data_max:
                ed = avail_days
        if ed is not None:
            nav_now = st["cash"] + sum(sh * float(px[c].loc[ed, "open"]) for c, sh in st["positions"].items() if c in px and ed in px[c].index)
            # 先卖超配与调出部分（使各资产权重向目标靠拢）
            for c in list(st["positions"].keys()):
                if c not in px or ed not in px[c].index:
                    continue
                p = float(px[c].loc[ed, "open"])
                sh_now = st["positions"][c]
                cur_val = sh_now * p
                tgt_val = pdg["target"].get(c, 0.0) * nav_now
                if pdg["target"].get(c, 0.0) == 0 or cur_val - tgt_val > max(500.0, 0.002 * nav_now):
                    sh_sell = sh_now if pdg["target"].get(c, 0.0) == 0 else min(sh_now, int((cur_val - tgt_val) / (p * (1 - COST))))
                    if sh_sell > 0:
                        st["cash"] += sh_sell * p * (1 - COST)
                        left = sh_now - sh_sell
                        if left > 0:
                            st["positions"][c] = left
                        else:
                            st["positions"].pop(c, None)
                        st["trades"].append(dict(d=str(ed.date()), side="卖出", code=c,
                                                 name=code2name.get(c, c), px=round(p, 3), shares=int(sh_sell)))
            nav_now = st["cash"] + sum(sh * float(px[c].loc[ed, "open"]) for c, sh in st["positions"].items() if c in px and ed in px[c].index)
            # 后买缺口部分（整手份额，余款留现金按短融计息）
            for code, wgt in sorted(pdg["target"].items(), key=lambda kv: -kv[1]):
                if code not in px or ed not in px[code].index:
                    continue
                p = float(px[code].loc[ed, "open"])
                cur_val = st["positions"].get(code, 0) * p
                buy_val = wgt * nav_now - cur_val
                if buy_val > 1:
                    sh = int(min(buy_val / (p * (1 + COST)), st["cash"] / (p * (1 + COST))))
                    if sh > 0:
                        st["cash"] -= sh * p * (1 + COST)
                        st["positions"][code] = st["positions"].get(code, 0) + sh
                        st["trades"].append(dict(d=str(ed.date()), side="买入", code=code,
                                                 name=code2name.get(code, code), px=round(p, 3), shares=int(sh)))
            if st["inception"] is None:
                st["inception"] = str(ed.date())
            st["pending"] = None

    # ---------- 2. 逐日估值 ----------
    # 现金利息：余款按短融 ETF 日收益计息（逆回购/货币基金近似）
    cash_ser = px[cash_code]["close"] if cash_code in px else None
    cash_ret = cash_ser.pct_change() if cash_ser is not None else None

    if st["positions"] or st["inception"]:
        start = pd.Timestamp(st["inception"]) if st["inception"] else data_max
        held = list(st["positions"].keys())
        if held:
            idx = px[held[0]].index
            for c in held[1:]:
                idx = idx.union(px[c].index)
            idx = idx[(idx >= start) & (idx <= data_max)]
            done = {r["d"] for r in st["nav"]}
            for d in idx:
                ds = str(d.date())
                if ds in done:
                    continue
                if cash_ret is not None:
                    st["cash"] *= (1 + float(cash_ret.get(d, 0.0) or 0.0))
                v = st["cash"]
                for c, sh in st["positions"].items():
                    s = px[c]["close"]
                    v += sh * float(s.asof(d))
                st["nav"].append(dict(d=ds, nav=round(v / INIT_CAP, 4)))

    # ---------- 3. 最新已完成周五信号 → 挂下一交易日（周一）开盘单；非新信号周不周中自动调仓 ----------
    tw, asof, gate_on, picks = target_weights(codes)
    old_pdg = st.get("pending")
    if asof > (st.get("last_signal_asof") or "") or (old_pdg is not None and st.get("last_signal_asof") != asof):
        last_d = pd.Timestamp(st["nav"][-1]["d"]) if st["nav"] else data_max
        cur_vals = {c: sh * float(px[c]["close"].asof(last_d)) for c, sh in st["positions"].items() if c in px}
        tot_now = st["cash"] + sum(cur_vals.values())
        need = True
        if tot_now > 0:
            need = any(abs(cur_vals.get(c, 0.0) / tot_now - tw.get(c, 0.0)) > 0.02 for c in set(list(cur_vals.keys()) + list(tw.keys())))
        if need:
            exec_date = str(next_monday(asof).date())
            tgt_txt = " + ".join("%s %.0f%%" % (code2name.get(c, c), w * 100) for c, w in tw.items() if w > 1e-6)
            st["pending"] = dict(signal_date=asof, exec_date=exec_date, target=tw, sell=[],
                                 note="调仓至 " + (tgt_txt or "现金"))
        else:
            st["pending"] = None
        st["last_signal_asof"] = asof
    elif not st.get("last_signal_asof"):
        st["last_signal_asof"] = asof

    json.dump(st, open(STATE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    # ---------- 4. 输出 ----------
    nav = st["nav"]
    cur_nav = nav[-1]["nav"] if nav else 1.0
    pos_view = []
    if nav and st["positions"]:
        last_d = pd.Timestamp(nav[-1]["d"])
        tot = cur_nav * INIT_CAP
        for c, sh in st["positions"].items():
            v = sh * float(px[c]["close"].asof(last_d))
            pos_view.append(dict(name=code2name.get(c, c), code=c, w=round(v / tot * 100, 1),
                                 val=round(v)))
    out = dict(
        inception=st["inception"], cash=round(st["cash"]), nav=cur_nav,
        nav_history=nav[-520:], positions=pos_view, pending=st.get("pending"),
        trades=st["trades"][-40:], gate_on=gate_on, signal_asof=asof,
        picks=picks, init_cap=INIT_CAP,
        method="实盘模拟：每周五收盘出正式信号，如需调仓在下周一开盘价成交（节前节后顺延至下一交易日），双边万五已扣。"
               "按整数份额下单（不允许碎股），不足 1 份的余款留在现金并按短融ETF(%s)日收益计息。"
               "虚拟本金 100 万，净值按收盘价逐日估值。" % cash_code,
    )
    js = "window.WAW = window.WAW || {};\nwindow.WAW.paper=%s;" % json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    open(OUT, "w", encoding="utf-8").write(js)
    print("实盘模拟 → %s（净值 %d 条，持仓 %d，挂单 %s）"
          % (OUT, len(nav), len(st["positions"]), "有" if st.get("pending") else "无"))
    if st.get("pending"):
        print("  待执行：%s 开盘 %s" % (st["pending"]["exec_date"], st["pending"]["note"]))


if __name__ == "__main__":
    main()
