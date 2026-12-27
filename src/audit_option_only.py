# -*- coding: utf-8 -*-
import os, sys, json, re
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import build_option as O


def main():
    print("========== 股指期权策略（MO，2022-07 起） ==========")
    idx = pd.read_csv(O.INDEX_CSV, parse_dates=["date"]).set_index("date")
    s = idx["中证1000"].dropna(); s = s[s > 0]
    ch = O.load_underlying("OP000852.SH")
    by_day = {dt: day for dt, day in ch.groupby("dt")}
    f = pd.DataFrame(index=s.index)
    f["pct250"] = s.rolling(250, min_periods=120).rank(pct=True)
    f["r5"] = s / s.shift(5) - 1.0
    f["r20"] = s / s.shift(20) - 1.0
    f["r60"] = s / s.shift(60) - 1.0
    ctx = dict(S=s, by_day=by_day, feat=f)
    mo_cal = [d for d in f.index if d in by_day and d >= pd.Timestamp("2022-07-22")]

    def run_one(st_key, st, cost_pct, trig_override=None):
        S_, by_day = ctx["S"], ctx["by_day"]
        if trig_override is None:
            fire = O.trigger_for(st_key, ctx["feat"], S_)
        else:
            fire = trig_override
        cash, pos, pend, trades, daily_eq = O.EQ0, None, None, [], []
        budget = st["bet"] * O.EQ0
        for i, d in enumerate(mo_cal):
            day = by_day[d]
            S1 = float(S_.asof(d))
            if pos is not None:
                sub = day[(day.call_put == "C") & (day.mat == pos["mat"]) & (day.K == pos["K"])]
                if len(sub): pos["last_px"] = float(sub.px.iloc[0])
                pos["held"] += 1
                dte = (pos["mat"] - d).days
                if pos["held"] >= st["hold"] or dte <= O.MIN_DTE_EXIT or i == len(mo_cal) - 1:
                    sell_px = pos["last_px"] * (1 - cost_pct)
                    proceeds = pos["lots"] * pos["mult"] * sell_px - pos["lots"] * 2.0
                    cash += proceeds
                    pos["pnl"] = proceeds - pos["cost"]
                    trades.append(pos); pos = None
            if pos is None and pend is not None:
                leg = O.pick_call(day, S1, st["otm"], st["dte"][0], st["dte"][1])
                if leg:
                    buy_px = leg["px"] * (1 + cost_pct)
                    unit = buy_px * leg["mult"] + 2.0
                    lots = int(np.floor(budget / unit))
                    if lots < 1 and unit <= 0.08 * O.EQ0: lots = 1
                    if 1 <= lots <= 100 and cash >= lots * unit:
                        cost = lots * unit
                        cash -= cost
                        pos = dict(open_d=d, lots=lots, mult=leg["mult"], entry_px=buy_px, last_px=buy_px,
                                   cost=cost, held=0, mat=leg["mat"], K=leg["K"], pnl=0.0)
                pend = None
            if pos is None and pend is None and i + 1 < len(mo_cal) and bool(fire.loc[d]):
                pend = dict(sig_d=d)
            mtm = pos["lots"] * pos["mult"] * pos["last_px"] if pos else 0.0
            daily_eq.append((d, cash + mtm))
        return pd.Series(dict(daily_eq)).sort_index(), trades

    def eval_combo(cost_pct, mods=None, thresh_mods=None):
        curves, allt = {}, []
        for key, st0 in O.STRATS.items():
            st = dict(st0)
            if mods and key in mods: st.update(mods[key])
            if thresh_mods and key in thresh_mods:
                thr = thresh_mods[key]
                overheat = (ctx["feat"].pct250 >= 0.85) & (ctx["feat"].r60 >= 0.30)
                if key == "rebound":
                    fire = (ctx["feat"].r5 <= thr.get("r5", -0.06)) & (~overheat)
                elif key == "panic_fix":
                    fire = (ctx["feat"].r20 <= thr.get("r20", -0.12)) & (ctx["feat"].pct250 <= thr.get("pct", 0.50)) & (~overheat)
                else:
                    fire = (ctx["feat"].pct250 <= thr.get("pct", 0.05)) & (ctx["feat"].r20 <= thr.get("r20", -0.05)) & (~overheat)
            else:
                fire = None
            eq, tr = run_one(key, st, cost_pct, fire)
            curves[key] = eq / O.EQ0
            allt.extend(tr)
        combo = curves["rebound"] + curves["panic_fix"] + curves["lottery"] - 2.0
        rets = combo.pct_change().dropna()
        sh = rets.mean() * 244 / (rets.std() * np.sqrt(244))
        mdd = (combo / combo.cummax() - 1).min() * 100
        win = sum(t["pnl"] for t in allt if t["pnl"] > 0)
        loss = abs(sum(t["pnl"] for t in allt if t["pnl"] <= 0))
        pf = win / max(loss, 1)
        keep = [t for t in allt if not (pd.Timestamp("2024-08-01") <= t["open_d"] <= pd.Timestamp("2024-09-30"))]
        pnl_ex = sum(t["pnl"] for t in keep)
        # 样本外：2025-01-01 以后开仓
        oos = [t for t in allt if t["open_d"] >= pd.Timestamp("2025-01-01")]
        pnl_oos = sum(t["pnl"] for t in oos)
        win_oos = sum(1 for t in oos if t["pnl"] > 0) / max(1, len(oos))
        return dict(tot=f"{(combo.iloc[-1]-1)*100:.1f}%", sh=round(sh,2), mdd=f"{mdd:.1f}%", pf=round(pf,2), pnl_ex=round(pnl_ex), pnl_oos=round(pnl_oos), n_oos=len(oos), w_oos=f"{win_oos*100:.0f}%")

    print("基准(含线上微成本) / 加盘口价差冲击：")
    for cp in [0.0, 0.02, 0.05, 0.10]:
        print(f"  单边冲击 {cp*100:.0f}% → {eval_combo(cp)}")

    print("  参数邻域测试：")
    print("    rebound r5 阈值:")
    for v in [-0.045, -0.05, -0.06, -0.07, -0.08]:
        print(f"      r5<={v} → {eval_combo(0.0, thresh_mods={'rebound': {'r5': v}})}")
    print("    panic_fix r20 阈值:")
    for v in [-0.09, -0.10, -0.12, -0.14, -0.16]:
        print(f"      r20<={v} → {eval_combo(0.0, thresh_mods={'panic_fix': {'r20': v}})}")
    print("    hold 天数:")
    for k in [1, 2, 4, 6]:
        print(f"      rebound hold={k} → {eval_combo(0.0, mods={'rebound': {'hold': k}})}")

    # 子策略单独去 9·24 与样本外贡献
    for key in ["rebound", "panic_fix", "lottery"]:
        eq, tr = run_one(key, O.STRATS[key], 0.0)
        keep = [t for t in tr if not (pd.Timestamp("2024-08-01") <= t["open_d"] <= pd.Timestamp("2024-09-30"))]
        oos = [t for t in tr if t["open_d"] >= pd.Timestamp("2025-01-01")]
        print(f"  子策略 {key}: 全样本净赚 {sum(t['pnl'] for t in tr):.0f}，去9·24净赚 {sum(t['pnl'] for t in keep):.0f}，2025以来净赚 {sum(t['pnl'] for t in oos):.0f}（{len(oos)}笔）")

if __name__ == "__main__":
    main()
