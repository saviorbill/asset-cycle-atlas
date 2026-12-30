# -*- coding: utf-8 -*-
"""期权策略（中证1000 MO 事件抄底主腿 + 地量彩票埋伏副腿 · 买 Call 双腿并行）→ web/option.js

规则（信号日收盘确认，次日 T+1 收盘价/结算价直接买入，不等反弹确认）：
  通道一（事件恐慌踩踏）：全市场跌停 ≥500 家，或（跌停 ≥200 家 且 中证2000 当日跌 ≤−3%）。
      覆盖小盘流动性危机、关税冲击、外部黑天鹅等引发全面踩踏的事件。跌停家数不做跨日填充。
  通道二（股指连续下跌）：中证1000 10 个交易日累计跌幅 ≤−12%。
  合约与仓位：自然日 20–60 天窗口内最近到期月的 3% 虚值 Call；每注预算 5 万元
      （单手权利金 ≤4 万时若不足 1 手预算仍至少买 1 手，超 4 万单手不买）；
      持有满 15 个交易日平仓，剩余自然日 DTE ≤7 天提前平仓。
  风控去重：单账户最多 1 笔持仓，持仓期间不开新仓，平仓后冷却 10 个交易日。
  成本：单边 2.5% 滑点 + 2 元/手手续费（与线上原左侧腿口径一致）。
"""
import json
import os
import sys
from math import exp, log, sqrt

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, APP_DATA, CACHE_DIR, LIMIT_DAILY_CSV  # noqa: E402
from exp_extreme_index_options import load_underlying  # noqa: E402
from exp_two_regimes import pick_call  # noqa: E402

OUT = os.path.join(ROOT, "web", "option.js")
PAPER_FP = os.path.join(APP_DATA, "option_paper_state.json")
PAPER_VERSION = "mo_dyn_scale_v1"

EQ0 = 500_000.0
SLIP = 0.025
MIN_DTE_EXIT = 7

OPT_BUDGET = 50_000.0
DTE_RANGE = (20, 60)
OTM = 0.03
HOLD_DAYS = 15
CD_EXIT_DAYS = 10

LD_FULL = 500
LD_HALF = 200
ZZ2000_CRASH = -0.03
R10_CRASH = -0.12

# 副腿：地量彩票埋伏（独立 1 万小预算，低胜率博尾部赔率）
LOT_BUDGET = 10_000.0
LOT_PCT250 = 0.05
LOT_R20 = -0.05
LOT_VRATIO = 0.78
LOT_OTM = 0.05

# 动态减仓规则（无固定持有天数全平）
SIGNAL_GAP_DAYS = 45       # 同一腿两次入场信号至少间隔 45 个交易日（固定信号名单，不受平仓早晚影响）
MAX_POS_PER_LEG = 2        # 每腿最多同时在途笔数（独立小额预算池）
MIN_HOLD_DAYS = 3          # 建仓后至少满 3 个交易日才启用减仓/止损规则（DTE 硬保护除外）
WEAK_DAYS = 10             # 持仓满 10 个交易日仍未回本（权利金<成本）则清理
TRAIL_ACT_MULT = 1.3       # 权利金最高曾达成本 1.3 倍才激活峰值回撤止盈
TRAIL_DD = 0.35            # 权利金从峰值回撤 35% 清尾仓
MAX_HOLD_CAP = 40          # 极端最长 40 个交易日兜底（非择时固定卖出）
ZZ1000_AMT_PQ = os.path.join(CACHE_DIR, "zz1000_daily_amount.parquet")


def load_limit_down_series(index):
    if not os.path.exists(LIMIT_DAILY_CSV):
        return pd.Series(np.nan, index=index), None
    df = pd.read_csv(LIMIT_DAILY_CSV)
    dt = pd.to_datetime(df.trade_date.astype(str).str.replace("-", "", regex=False), format="%Y%m%d", errors="coerce")
    s = pd.Series(pd.to_numeric(df.limit_down_n, errors="coerce").values, index=dt).dropna()
    s = s.groupby(s.index).last().sort_index()
    return s.reindex(index), s.index.max()


def load_index_pair():
    idx = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date").sort_index()
    s1 = idx["中证1000"].where(idx["中证1000"] > 0).dropna()
    s2 = idx["中证2000"].where(idx["中证2000"] > 0).dropna()
    s_hs = idx["沪深300"].where(idx["沪深300"] > 0).dropna()
    return s1, s2, s_hs


def build_features(s1, s2):
    f = pd.DataFrame(index=s1.index)
    f["r1"] = s1.pct_change()
    f["r5"] = s1 / s1.shift(5) - 1.0
    f["r10"] = s1 / s1.shift(10) - 1.0
    f["r20"] = s1 / s1.shift(20) - 1.0
    f["r60"] = s1 / s1.shift(60) - 1.0
    f["pct250"] = s1.rolling(250, min_periods=120).rank(pct=True)
    f["r2000_1"] = s2.reindex(s1.index).pct_change()
    ld_al, ld_max_date = load_limit_down_series(s1.index)
    f["ld"] = ld_al
    amt_s = load_zz1000_amount_series()
    amt_al = amt_s.reindex(s1.index) if amt_s is not None else pd.Series(np.nan, index=s1.index)
    f["amt20_ratio"] = (amt_al.rolling(20, min_periods=20).mean() / amt_al.rolling(250, min_periods=200).mean())
    return f, ld_max_date

def load_zz1000_amount_series():
    if not os.path.exists(ZZ1000_AMT_PQ):
        return None
    df = pd.read_parquet(ZZ1000_AMT_PQ)
    df["date"] = pd.to_datetime(df["date"])
    s = pd.Series(pd.to_numeric(df["amount"], errors="coerce").values, index=df["date"]).dropna()
    return s.groupby(s.index).last().sort_index()


def signal_masks(f):
    ld = f["ld"]
    w_fire = ((ld >= LD_FULL) | ((ld >= LD_HALF) & (f["r2000_1"] <= ZZ2000_CRASH))).fillna(False)
    c_fire = (f["r10"] <= R10_CRASH).fillna(False)
    return w_fire, c_fire


def channel_label(is_w, is_c):
    if is_w and is_c:
        return "踩踏+连跌"
    if is_w:
        return "事件踩踏"
    return "连续下跌"


def run_crisis_leg(S, by_day, w_fire, c_fire, cal, budget=OPT_BUDGET):
    cash = EQ0
    pos = pend = None
    cool_until = -10 ** 6
    trades, daily_eq, pos_snaps = [], [], []

    for i, d in enumerate(cal):
        day = by_day[d]
        S1 = float(S.loc[d])
        if pos is not None:
            sub = day[(day.call_put == "C") & (day.mat == pos["mat"]) & (day.K == pos["K"])]
            if len(sub):
                pos["last_px"] = float(sub.px.iloc[0])
            pos["held"] += 1
            dte_now = int((pos["mat"] - d).days)
            if pos["held"] >= HOLD_DAYS or dte_now <= MIN_DTE_EXIT or i == len(cal) - 1:
                proceeds = pos["lots"] * (pos["mult"] * pos["last_px"] - (2.0 + SLIP * pos["last_px"] * pos["mult"]))
                pnl = proceeds - pos["cost"]
                cash += proceeds
                pos = dict(pos, pnl=pnl, mult_ret=pos["last_px"] / pos["entry_px"], close_d=d,
                           S_exit=S1, reason="到期前平仓" if dte_now <= MIN_DTE_EXIT else "持有15天平仓")
                trades.append(pos)
                pos = None
                cool_until = i + CD_EXIT_DAYS

        if pos is None and pend is not None:
            leg = pick_call(day, S1, OTM, DTE_RANGE[0], DTE_RANGE[1])
            if leg:
                unit_tot = leg["px"] * leg["mult"] + 2.0 + SLIP * leg["px"] * leg["mult"]
                lots = int(np.floor(budget / unit_tot))
                if lots < 1 and unit_tot <= 0.08 * EQ0:
                    lots = 1
                if 1 <= lots <= 100 and cash >= lots * unit_tot:
                    cost = lots * unit_tot
                    cash -= cost
                    pos = dict(open_d=d, sig_d=pend["sig_d"], mat=leg["mat"], K=leg["K"],
                               code=f"MO{leg['mat'].strftime('%y%m')}-C-{int(leg['K'])}",
                               lots=lots, mult=leg["mult"], entry_px=leg["px"], last_px=leg["px"],
                               cost=cost, held=0, S_entry=S1, strat_key=pend["strat_key"], strat=pend["strat"])
            pend = None

        if pos is None and pend is None and i + 1 < len(cal) and i >= cool_until:
            is_w = bool(w_fire.loc[d]) if d in w_fire.index else False
            is_c = bool(c_fire.loc[d]) if d in c_fire.index else False
            if is_w or is_c:
                sk = "w" if (is_w and not is_c) else ("r10" if (is_c and not is_w) else "both")
                pend = dict(sig_d=d, strat_key=sk, strat=channel_label(is_w, is_c))

        mtm = pos["lots"] * pos["mult"] * pos["last_px"] if pos else 0.0
        daily_eq.append((d, cash + mtm))
        pos_snaps.append((d, dict(pos) if pos is not None else None))
    return pd.Series(dict(daily_eq)).sort_index(), trades, pos, pend, pos_snaps


def run_lottery_leg(S, by_day, lot_fire, cal, budget=LOT_BUDGET):
    cash = EQ0
    pos = pend = None
    cool_until = -10 ** 6
    trades, daily_eq = [], []

    for i, d in enumerate(cal):
        day = by_day[d]
        S1 = float(S.loc[d])
        if pos is not None:
            sub = day[(day.call_put == "C") & (day.mat == pos["mat"]) & (day.K == pos["K"])]
            if len(sub):
                pos["last_px"] = float(sub.px.iloc[0])
            pos["held"] += 1
            dte_now = int((pos["mat"] - d).days)
            if pos["held"] >= LOT_HOLD or dte_now <= MIN_DTE_EXIT or i == len(cal) - 1:
                proceeds = pos["lots"] * (pos["mult"] * pos["last_px"] - (2.0 + SLIP * pos["last_px"] * pos["mult"]))
                pnl = proceeds - pos["cost"]
                cash += proceeds
                pos = dict(pos, pnl=pnl, mult_ret=pos["last_px"] / pos["entry_px"], close_d=d,
                           S_exit=S1, reason="到期前平仓" if dte_now <= MIN_DTE_EXIT else "持有20天平仓")
                trades.append(pos)
                pos = None
                cool_until = i + LOT_CD_EXIT

        if pos is None and pend is not None:
            leg = pick_call(day, S1, LOT_OTM, DTE_RANGE[0], DTE_RANGE[1])
            if leg:
                unit_tot = leg["px"] * leg["mult"] + 2.0 + SLIP * leg["px"] * leg["mult"]
                lots = int(np.floor(budget / unit_tot))
                if lots < 1 and unit_tot <= 0.08 * EQ0:
                    lots = 1
                if 1 <= lots <= 100 and cash >= lots * unit_tot:
                    cost = lots * unit_tot
                    cash -= cost
                    pos = dict(open_d=d, sig_d=pend["sig_d"], mat=leg["mat"], K=leg["K"],
                               code=f"MO{leg['mat'].strftime('%y%m')}-C-{int(leg['K'])}",
                               lots=lots, mult=leg["mult"], entry_px=leg["px"], last_px=leg["px"],
                               cost=cost, held=0, S_entry=S1, strat_key="lottery", strat="地量彩票")
            pend = None

        if pos is None and pend is None and i + 1 < len(cal) and i >= cool_until and bool(lot_fire.get(d, False)):
            pend = dict(sig_d=d)

        mtm = pos["lots"] * pos["mult"] * pos["last_px"] if pos else 0.0
        daily_eq.append((d, cash + mtm))
    return pd.Series(dict(daily_eq)).sort_index(), trades, pos


def run_dynamic_leg(S, by_day, fire_series, cal, budget, otm, leg_group, main_w=None, main_c=None):
    """固定信号名单 + 动态减仓执行器（T+1 收盘买，信号触发当日收盘卖，成本同线上）。"""
    ma5 = S.rolling(5).mean()
    ma10 = S.rolling(10).mean()
    sig_indices = precompute_signal_dates(cal, fire_series, SIGNAL_GAP_DAYS)
    sig_set = set(sig_indices)
    pend_list = []

    cash = EQ0
    positions = []
    trades = []
    eqs = []
    sig_dates_kept = []

    for i, d in enumerate(cal):
        day = by_day[d]
        S1 = float(S.loc[d])
        m5 = float(ma5.loc[d]) if pd.notna(ma5.loc[d]) else np.nan
        m10 = float(ma10.loc[d]) if pd.notna(ma10.loc[d]) else np.nan

        # 1. existing positions: MTM update + dynamic reduce/exit
        for p in list(positions):
            sub = day[(day.call_put == "C") & (day.mat == p["mat"]) & (day.K == p["K"])]
            if len(sub):
                p["last_px"] = float(sub.px.iloc[0])
            p["held"] += 1
            p["max_px"] = max(p["max_px"], p["last_px"])
            if np.isfinite(m5) and S1 > m5:
                p["above5"] = True
            if np.isfinite(m10) and S1 > m10:
                p["above10"] = True
            dte_now = int((p["mat"] - d).days)
            r_mult = p["last_px"] / p["entry_px"]
            held = p["held"]

            # lifecycle / backstop close
            if dte_now <= MIN_DTE_EXIT or i == len(cal) - 1:
                sell_lots(p, p["lots_left"], "临到期平仓" if i < len(cal) - 1 else "期末平仓")
            else:
                # partial scale out on breaking MA5 once armed
                if p["above5"] and np.isfinite(m5) and S1 < m5 and held >= MIN_HOLD_DAYS and p["lots_left"] >= 2 and "m5half" not in p["flags"]:
                    k = max(1, p["lots_left"] // 2)
                    sell_lots(p, k, f"破MA5减{k}手", is_partial=True)
                    p["flags"].add("m5half")
                # close remaining conditions
                close_rsn = None
                if held >= WEAK_DAYS and r_mult < 1.0:
                    close_rsn = f"{WEAK_DAYS}日未回本清"
                elif p["max_px"] >= p["entry_px"] * TRAIL_ACT_MULT and r_mult <= (p["max_px"] / p["entry_px"]) * (1.0 - TRAIL_DD):
                    close_rsn = f"峰值回撤{int(TRAIL_DD*100)}%清"
                elif held >= MAX_HOLD_CAP:
                    close_rsn = f"兜底{MAX_HOLD_CAP}天平"
                elif p["above10"] and np.isfinite(m10) and S1 < m10 and held >= MIN_HOLD_DAYS and r_mult < 1.0:
                    close_rsn = "破MA10清"
                if close_rsn and p["lots_left"] > 0:
                    sell_lots(p, p["lots_left"], close_rsn)

            # account cash updates handled in sell_lots via closure list
            for (pr, _k) in p.get("_cash_deltas", []):
                cash += pr
            p["_cash_deltas"] = []
            if p["lots_left"] <= 0:
                pnl = p["proceeds_sum"] - p["cost"]
                p_out = dict(p)
                p_out.pop("_cash_deltas", None)
                p_out.update(pnl=round(pnl, 4), mult_ret=p["proceeds_sum"] / p["cost"], close_d=d,
                             lots=p["lots0"], reason="/".join(p["exit_notes"]) if p["exit_notes"] else "动态平")
                trades.append(p_out)
                positions.remove(p)

        # 2. execute pending buy at T+1 close
        for pd_one in pend_list:
            if len(positions) >= MAX_POS_PER_LEG:
                continue
            leg = pick_call(day, S1, otm, DTE_RANGE[0], DTE_RANGE[1])
            if leg:
                unit_tot = leg["px"] * leg["mult"] + 2.0 + SLIP * leg["px"] * leg["mult"]
                lots = int(np.floor(budget / unit_tot))
                if lots < 1 and unit_tot <= 0.08 * EQ0:
                    lots = 1
                if 1 <= lots <= 100 and cash >= lots * unit_tot:
                    cost = lots * unit_tot
                    cash -= cost
                    positions.append(dict(
                        open_d=d, sig_d=pd_one["sig_d"], mat=leg["mat"], K=leg["K"],
                        code=f"MO{leg['mat'].strftime('%y%m')}-C-{int(leg['K'])}",
                        lots=lots, lots0=lots, lots_left=lots, mult=leg["mult"],
                        entry_px=leg["px"], last_px=leg["px"], max_px=leg["px"],
                        cost=cost, held=0, proceeds_sum=0.0, flags=set(), exit_notes=[], actions_log=[],
                        above5=False, above10=False, strat=pd_one["strat"], strat_key=pd_one["strat_key"], _cash_deltas=[],
                    ))
        pend_list = []

        # 3. new signal today -> schedule buy tomorrow close
        if i in sig_set:
            sig_dates_kept.append(d)
            if leg_group == "lottery":
                stxt = "地量彩票"
            else:
                stxt = channel_label(bool(main_w.loc[d]), bool(main_c.loc[d])) if main_w is not None else "主腿"
            pend_list.append(dict(sig_d=d, strat=stxt, strat_key="lottery" if leg_group == "lottery" else "main"))

        mtm = sum(p["lots_left"] * p["mult"] * p["last_px"] for p in positions)
        eqs.append((d, cash + mtm))

    return pd.Series(dict(eqs)).sort_index(), trades, positions, pend_list, sig_dates_kept


def sell_lots(p, k, note, is_partial=False):
    k = min(p["lots_left"], int(k))
    if k <= 0:
        return
    px = p["last_px"]
    pr = k * (p["mult"] * px - (2.0 + SLIP * p["mult"] * px))
    p["proceeds_sum"] += pr
    p["lots_left"] -= k
    p["_cash_deltas"].append((pr, k))
    label = ("减" if is_partial else "") + note if is_partial else note
    p["exit_notes"].append(note)
    p["actions_log"].append(f"{note}")


def precompute_signal_dates(cal, fire_series, min_gap):
    out = []
    last_i = -10 ** 6
    for i, d in enumerate(cal):
        if d in fire_series.index and bool(fire_series.loc[d]):
            if i - last_i >= min_gap:
                out.append(i)
                last_i = i
    return out

def channel_attrib_stats(trades, keys):
    sub = [t for t in trades if t.get("strat_key") in keys]
    if not sub:
        return dict(n_trades=0, pnl=0, win_rate=0.0, max_mult=0.0, ex1_pnl=0, total_ret=0.0)
    pnls = [t["pnl"] for t in sub]
    ex1 = sum(pnls) - max(pnls)
    return dict(
        n_trades=len(sub), pnl=round(sum(pnls)), total_ret=round(sum(pnls) / EQ0 * 100, 1),
        win_rate=round(sum(1 for x in pnls if x > 0) / len(pnls) * 100, 1),
        max_mult=round(max(t["mult_ret"] for t in sub), 1), ex1_pnl=round(ex1),
    )


def perf_stats(nav_series, trades):
    rets = nav_series.pct_change(fill_method=None).dropna()
    yrs = len(nav_series) / 244.0
    cagr = (nav_series.iloc[-1] ** (1.0 / yrs) - 1.0) * 100
    sharpe = float(rets.mean() * 244 / (rets.std() * np.sqrt(244))) if rets.std() > 0 else 0.0
    mdd = float((nav_series / nav_series.cummax() - 1.0).min() * 100)
    tr = pd.DataFrame(trades)
    win_amt = tr.loc[tr.pnl > 0, "pnl"].sum() if len(tr) else 0.0
    loss_amt = abs(tr.loc[tr.pnl <= 0, "pnl"].sum()) if len(tr) else 0.0
    pnl_sum = sum(t["pnl"] for t in trades)
    pnls = [t["pnl"] for t in trades]
    ex1 = pnl_sum - (max(pnls) if pnls else 0.0)
    return dict(
        cagr=round(cagr, 1), vol=0.0, sharpe=round(sharpe, 2), mdd=round(mdd, 1),
        total_ret=round((nav_series.iloc[-1] - 1.0) * 100, 1), pnl=round(pnl_sum),
        pf=round(win_amt / max(loss_amt, 1.0), 2), n_trades=len(tr),
        win_rate=round((tr.pnl > 0).mean() * 100, 1) if len(tr) else 0.0,
        max_mult=round(tr.mult_ret.max(), 1) if len(tr) else 0.0,
        worst_trade=round(tr.pnl.min()) if len(tr) else 0.0,
        avg_pnl=round(tr.pnl.mean()) if len(tr) else 0.0,
        ex1_pnl=round(ex1), ex1_total_ret=round(ex1 / EQ0 * 100, 1),
    )


def build_paper(eq_combo, positions_out, trade_rows_model, cal, inception_str):
    old = {}
    if os.path.exists(PAPER_FP):
        try:
            old = json.load(open(PAPER_FP, encoding="utf-8"))
        except Exception:
            old = {}
    if old.get("version") == PAPER_VERSION and old.get("inception"):
        inception_str = old["inception"]
    inception = pd.Timestamp(inception_str)
    sub_cal = [d for d in cal if d >= inception]
    d0 = sub_cal[0]
    base_eq = float(eq_combo.asof(d0))
    nav_hist = []
    pre_days = [d for d in cal if d < d0]
    if pre_days:
        nav_hist.append(dict(d=str(pre_days[-1].date()), nav=1.0))
    nav_hist.append(dict(d=str(d0.date()), nav=1.0))
    for d in sub_cal:
        if d == d0:
            continue
        inc = float(eq_combo.asof(d)) - base_eq
        nav_hist.append(dict(d=str(d.date()), nav=round(1.0 + inc / EQ0, 6)))
    ded = {r["d"]: r for r in nav_hist}
    nav_hist = [ded[k] for k in sorted(ded.keys())]
    last_nav = nav_hist[-1]["nav"]
    peak, mdd = -1e9, 0.0
    for r in nav_hist:
        peak = max(peak, r["nav"])
        mdd = min(mdd, r["nav"] / peak - 1)

    pos_out = []
    for p in positions_out:
        q = dict(p)
        q["w"] = round((p["lots"] * p["mult"] * p["last_px"]) / max(last_nav * EQ0, 1.0) * 100, 1)
        pos_out.append(q)
    tr_list = []
    for r in trade_rows_model:
        if r.get("_close_d") and r["_close_d"] >= inception_str:
            tr_list.append(dict(d=r["close"], side="卖出", strat=r["strat"], code=r["code"], px=r["exit"], lots=r["lots"], pnl=r["pnl"]))
        if r.get("_open_d") and r["_open_d"] >= inception_str:
            tr_list.append(dict(d=r["open"], side="买入", strat=r["strat"], code=r["code"], px=r["entry"], lots=r["lots"]))
    tr_list.sort(key=lambda x: x["d"])
    cash_est = round(last_nav * EQ0 - sum(p["lots"] * p["mult"] * p["last_px"] for p in positions_out))
    out_p = dict(
        version=PAPER_VERSION, inception=inception_str, start=inception_str,
        nav=round(last_nav, 4), history=nav_hist[-520:], history_daily=nav_hist,
        cash=cash_est, positions=pos_out, trades=tr_list[-40:],
        ret_pct=round((last_nav - 1) * 100, 2), mdd=round(mdd * 100, 2),
        asof=str(sub_cal[-1].date()),
        method="50 万本金基准账户，自 %s 收盘起按主腿+地量彩票双腿模型合并盈亏逐日盯市记账（含滑点与手续费）。" % inception_str,
    )
    tmp = PAPER_FP + ".tmp"
    json.dump(dict(out_p, nav_hist_full=nav_hist), open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(tmp, PAPER_FP)
    return out_p


def build_contract_matrix(ctx_mo):
    from scipy.stats import norm as _norm
    from exp_extreme_index_options import daily_features
    rows = []
    S_ser, ch, by_day = ctx_mo["S"], ctx_mo["ch"], ctx_mo["by_day"]
    d = ch.dt.max()
    day = by_day[d]
    S = float(S_ser.asof(d))
    iv_s = daily_features(S_ser, ch)["iv"].dropna()
    iv = float(iv_s.iloc[-1]) if len(iv_s) else 0.25
    r, q = 0.015, 0.010
    g = day.assign(dte=(day.mat - day.dt).dt.days)
    for bname, lo, hi in (("近月", 15, 45), ("次近月", 45, 75), ("季月", 90, 150)):
        near = g[(g.call_put == "C") & (g.dte >= lo) & (g.dte <= hi)]
        if near.empty:
            continue
        mat = near.sort_values("dte").mat.iloc[0]
        sub = near[near.mat == mat]
        for oname, otm in (("平值", 0.0), ("虚值3%", 0.03), ("虚值6%", 0.06), ("虚值10%", 0.10), ("虚值15%", 0.15)):
            row = min(sub.itertuples(), key=lambda x: abs(x.K - S * (1 + otm)))
            if row.px <= 0:
                continue
            T = (mat - d).days / 365.0
            sig = max(iv, 0.08)
            d1 = (log(S / row.K) + (r - q + 0.5 * sig * sig) * T) / (sig * sqrt(T))
            delta = float(exp(-q * T) * _norm.cdf(d1))
            px, mult = float(row.px), float(row.mult)
            actual_otm = (row.K / S - 1) * 100.0
            be = ((row.K + px) / S - 1) * 100.0
            if 20 <= (mat - d).days <= 60 and 1.5 <= actual_otm <= 4.5:
                fit = "本策略主选区"
            elif actual_otm >= 9.0:
                fit = "高虚值区（非本策略）"
            else:
                fit = "观察（非目标窗口）"
            rows.append(dict(
                target="中证1000", bucket=bname, otm_label=oname,
                code=f"MO{mat.strftime('%y%m')}-C-{int(row.K)}", mat=mat.strftime("%Y-%m-%d"),
                dte=int((mat - d).days), K=float(row.K), otm=round(actual_otm, 1), px=round(px, 1),
                cost1=round(px * mult), lev=round(S / px, 1), delta=round(delta, 2), be=round(be, 2),
                lots_50k=int(50000 // (px * mult)), fit=fit, iv=round(iv * 100, 1),
                spot=round(S, 1), asof=d.strftime("%Y-%m-%d"),
            ))
    return rows


def make_pending_from_runner(pend_info, budget, otm, S1, day, note_txt):
    leg = pick_call(day, S1, otm, DTE_RANGE[0], DTE_RANGE[1])
    if not leg:
        return None
    unit_tot = leg["px"] * leg["mult"] + 2.0 + SLIP * leg["px"] * leg["mult"]
    lots = int(np.floor(budget / unit_tot))
    if lots < 1 and unit_tot <= 0.08 * EQ0:
        lots = 1
    if not (1 <= lots <= 100):
        return None
    return dict(strat=pend_info["strat"], strat_key=pend_info["strat_key"],
                sig_date=pend_info["sig_d"].strftime("%Y-%m-%d"), exec_note="次日收盘买入",
                code=f"MO{leg['mat'].strftime('%y%m')}-C-{int(leg['K'])}", K=leg["K"], px=round(leg["px"], 2),
                lots=lots, budget=round(budget), note=note_txt)


def main():
    s1, s2, s_hs = load_index_pair()
    f, ld_max_date = build_features(s1, s2)
    w_fire, c_fire = signal_masks(f)
    lot_fire = ((f["pct250"] <= LOT_PCT250) & (f["r20"] <= LOT_R20) & (f["amt20_ratio"] <= LOT_VRATIO)).fillna(False)

    ch_mo = load_underlying("OP000852.SH")
    by_day = {dt: g for dt, g in ch_mo.groupby("dt")}
    start_d = pd.Timestamp("2022-07-22")
    end_d = min(s1.index.max(), ch_mo.dt.max())
    cal = [d for d in s1.index if start_d <= d <= end_d and d in by_day]

    ctx_mo = dict(S=s1, by_day=by_day, feat=f, ch=ch_mo)
    eq_main, trades_main, pos_main_list, pend_main, sig_m_kept = run_dynamic_leg(
        s1, by_day, w_fire | c_fire, cal, OPT_BUDGET, OTM, "main", main_w=w_fire, main_c=c_fire)
    eq_lot, trades_lot, pos_lot_list, pend_lot, sig_l_kept = run_dynamic_leg(
        s1, by_day, lot_fire, cal, LOT_BUDGET, LOT_OTM, "lottery")

    all_trades = trades_main + trades_lot
    eq_combo = eq_main + (eq_lot - EQ0)
    nav_s = eq_combo / EQ0

    current_pos_list = []
    for leg_p in (pos_main_list + pos_lot_list):
        p = dict(leg_p)
        p["open_str"] = p["open_d"].strftime("%Y-%m-%d")
        p["sig_date"] = p["sig_d"].strftime("%Y-%m-%d")
        p["lots_orig"] = p["lots0"]
        p["lots"] = p["lots_left"]
        mtm_left = p["lots_left"] * p["mult"] * p["last_px"]
        p["float_pnl"] = round((p["proceeds_sum"] + mtm_left * (1 - SLIP)) - p["cost"])
        p["float_pct"] = round((p["last_px"] / p["entry_px"] - 1) * 100, 1)
        p["watch_note"] = "动态跟踪中：破MA5减半(未减半过)、峰值回撤35%清尾仓、临到期DTE≤7平仓"
        current_pos_list.append(p)

    pending_orders = []
    d_last = cal[-1]
    day_last = by_day[d_last]
    if pend_main and len(pos_main_list) < MAX_POS_PER_LEG:
        po = make_pending_from_runner(pend_main[0], OPT_BUDGET, OTM, float(s1.loc[d_last]), day_last,
                                      "参考合约（主腿次日收盘按实际点位重选 3% 虚值 Call）")
        if po:
            pending_orders.append(po)
    if pend_lot and len(pos_lot_list) < MAX_POS_PER_LEG:
        po = make_pending_from_runner(pend_lot[0], LOT_BUDGET, LOT_OTM, float(s1.loc[d_last]), day_last,
                                      "参考合约（彩票腿次日收盘按实际点位重选 5% 虚值 Call，名义预算 1 万）")
        if po:
            pending_orders.append(po)

    dates = [d.strftime("%Y-%m-%d") for d in cal]
    bench_s = s1.reindex(cal)
    bench_c = bench_s / bench_s.iloc[0]
    nav_main = eq_main / EQ0
    curves = {
        "combo": [round(float(v - 1.0), 4) for v in nav_s.values],
        "mo": [round(float(v - 1.0), 4) for v in nav_main.values],
        "lottery": [round(float(v - 1.0), 4) for v in (eq_lot / EQ0).values],
        "bench": [round(float(v - 1.0), 4) for v in bench_c.values],
    }

    yearly = []
    for y in sorted(set(d.year for d in cal)):
        sub_r = nav_s.loc[[d for d in cal if d.year == y]]
        prev_nav = nav_s[[d for d in cal if d.year < y]].iloc[-1] if any(d.year < y for d in cal) else 1.0
        y_ret = (float(sub_r.iloc[-1]) / float(prev_nav) - 1) * 100
        y_tr = [t for t in all_trades if t["close_d"].year == y]
        y_lot = sum(t["pnl"] for t in y_tr if t.get("leg_group") == "lottery")
        y_main = sum(t["pnl"] for t in y_tr if t.get("leg_group") != "lottery")
        yearly.append(dict(year=int(y), ret=round(y_ret, 1), pnl=round(sum(t["pnl"] for t in y_tr)),
                           n_trades=len(y_tr), main_pnl=round(y_main), lot_pnl=round(y_lot)))

    rows = []
    for t in sorted(all_trades, key=lambda x: (x["open_d"], x["strat_key"] == "lottery"), reverse=True):
        sk_raw = t.get("strat_key", "main")
        lg = "lottery" if (sk_raw == "lottery" or t.get("strat") == "地量彩票") else "main"
        lg_keys = [lg]
        if lg == "main":
            lg_keys = [sk_raw] if sk_raw in ("w", "r10", "both") else ["w"]
        rows.append(dict(
            strat=t.get("strat", "抄底"), strat_key=t.get("strat_key", "w"), leg_group=lg,
            sig_date=t["sig_d"].strftime("%Y-%m-%d"),
            open=t["open_d"].strftime("%Y-%m-%d"), close=t["close_d"].strftime("%Y-%m-%d"),
            code=t["code"], K=t["K"], lots=t["lots0"] if "lots0" in t else t["lots"],
            entry=round(t["entry_px"], 2), exit=round(t["last_px"], 2),
            cost=round(t["cost"]), pnl=round(t["pnl"]), mult=round(t["mult_ret"], 2), reason=t["reason"],
            actions=" → ".join(t.get("actions_log", [])),
            _open_d=t["open_d"].strftime("%Y-%m-%d"), _close_d=t["close_d"].strftime("%Y-%m-%d"),
        ))

    stats = dict(
        combo=perf_stats(nav_s, all_trades),
        main=perf_stats(nav_main, trades_main),
        lottery=perf_stats(eq_lot / EQ0, trades_lot),
    )

    ld_val_last = float(f["ld"].loc[d_last]) if pd.notna(f["ld"].loc[d_last]) else None
    r10_last = float(f["r10"].loc[d_last]) * 100
    r2000_last = float(f["r2000_1"].loc[d_last]) * 100
    vr_last = float(f["amt20_ratio"].loc[d_last]) if pd.notna(f["amt20_ratio"].loc[d_last]) else None
    amt_lag = bool(pd.isna(f["amt20_ratio"].loc[d_last]))
    ld_lag = bool(pd.isna(f["ld"].loc[d_last]))
    is_w_last = bool(w_fire.loc[d_last]) if not ld_lag else False
    is_c_last = bool(c_fire.loc[d_last]) if d_last in c_fire.index else False
    lot_cond_last = bool(lot_fire.loc[d_last]) if not amt_lag else False
    has_pend_main = any(p["strat_key"] != "lottery" for p in pending_orders)
    has_pend_lot = any(p["strat_key"] == "lottery" for p in pending_orders)

    monitors = [dict(
        name="中证1000", date=str(d_last.date()), close=round(float(s1.loc[d_last]), 2),
        r5=round(float(f["r5"].loc[d_last]) * 100, 2), r10=round(r10_last, 2),
        r20=round(float(f["r20"].loc[d_last]) * 100, 2), r60=round(float(f["r60"].loc[d_last]) * 100, 2),
        pct250=round(float(f["pct250"].loc[d_last]) * 100, 1),
        r2000_1=round(r2000_last, 2), ld_n=ld_val_last,
        ld_date=ld_max_date.strftime("%Y-%m-%d") if ld_max_date is not None else None, ld_lag=ld_lag,
        w_fire=is_w_last, crash_fire=is_c_last,
        fired=bool(pending_orders),
        w_dist_pct=round(max(0.0, (1.0 - 0.88 / (1.0 + r10_last / 100.0)) * 100.0), 2),
        vol_ratio=round(vr_last, 3) if vr_last is not None else None, amt_lag=amt_lag,
        lot_fire=has_pend_lot, lot_cond=lot_cond_last,
        reb_fire=False, fix_fire=False, lot_old_fire=False, ign_fire=False, overheat=False,
        summary="主腿：" + ("次日收盘买" if has_pend_main else ("条件满足但信号间隔冷却" if (is_w_last or is_c_last) else "未触发"))
                + " ｜ 彩票腿：" + ("次日收盘买" if has_pend_lot else ("条件满足但信号间隔冷却" if lot_cond_last else "未触发")),
    )]

    markers = []
    for t in sorted(all_trades, key=lambda x: x["open_d"]):
        s_in = float(s1.asof(t["open_d"]))
        s_out = float(s1.asof(t["close_d"]))
        tag = t.get("strat", "抄底")
        markers.append(dict(side="buy", d=t["open_d"].strftime("%Y-%m-%d"), px=round(s_in, 1), strat=f"{tag}买入",
                            code=t["code"], lots=t.get("lots0", t["lots"]), cost=round(t["cost"]), pnl=round(t["pnl"]),
                            mult=round(t["mult_ret"], 2), close_d=t["close_d"].strftime("%Y-%m-%d")))
        markers.append(dict(side="sell", d=t["close_d"].strftime("%Y-%m-%d"), px=round(s_out, 1), strat=f"{tag}平仓",
                            code=t["code"], lots=t.get("lots0", t["lots"]), cost=round(t["cost"]), pnl=round(t["pnl"]),
                            mult=round(t["mult_ret"], 2), open_d=t["open_d"].strftime("%Y-%m-%d")))
    sig_zone = {d.strftime("%Y-%m-%d"): (d in sig_m_kept or d in sig_l_kept) for d in cal}
    sub_s = s1.loc[cal[0]:cal[-1]]
    ds = [d.strftime("%Y-%m-%d") for d in sub_s.index]
    idx_series = dict(
        name="中证1000", dates=ds, close=[round(float(v), 2) for v in sub_s.values],
        low_zone=[sig_zone.get(x, False) for x in ds], markers=markers,
    )

    paper = build_paper(eq_combo, current_pos_list, rows, cal, inception_str=end_d.strftime("%Y-%m-%d"))

    out = dict(
        name="期权策略", asof=end_d.strftime("%Y-%m-%d"), start=start_d.strftime("%Y-%m-%d"), eq0=EQ0,
        dates=dates, curves=curves, stats=stats, ex924={}, monitors=monitors,
        positions=current_pos_list, pending=pending_orders, yearly=yearly, paper=paper,
        trades=[{k: v for k, v in r.items() if not k.startswith("_")} for r in rows],
        idx_series=idx_series, contract_matrix=build_contract_matrix(ctx_mo), surge_924=[],
        params=dict(budget=OPT_BUDGET, otm=OTM, dte=list(DTE_RANGE), signal_gap=SIGNAL_GAP_DAYS,
                    ld_full=LD_FULL, ld_half=LD_HALF, r10_th=R10_CRASH,
                    lot_budget=LOT_BUDGET, lot_otm=LOT_OTM, lot_vratio=LOT_VRATIO,
                    min_hold=MIN_HOLD_DAYS, weak_days=WEAK_DAYS, trail_act=TRAIL_ACT_MULT,
                    trail_dd=TRAIL_DD, max_hold_cap=MAX_HOLD_CAP),
        method=(
            f"双腿独立预算、动态减仓卖出（不固定持仓天数卖出），只买中证1000 MO 认购 Call。"
            f"主腿（5 万/注，3% 虚值）：事件踩踏（跌停≥{LD_FULL}家，或≥{LD_HALF}家且中证2000跌≤−3%）或 10 日跌≥12%；"
            f"彩票腿（1 万/注，5% 虚值）：250日分位≤5% 且 20日跌≥5% 且量比(20日均量/250日均量)≤0.78。"
            f"信号日收盘确认、次日收盘买入，同一腿两次入场信号间隔 ≥{SIGNAL_GAP_DAYS} 个交易日，每腿最多 {MAX_POS_PER_LEG} 笔在途。"
            f"动态减仓规则（两腿统一，收盘执行）：①指数跌破 MA5（曾站上 MA5 后、持仓满 {MIN_HOLD_DAYS} 天）先减半仓（仅一次，需剩余≥2手）；"
            f"②尾仓跟踪止盈：权利金曾达成本 {TRAIL_ACT_MULT} 倍以上后从峰值回撤 {int(TRAIL_DD*100)}% 清剩余；"
            f"③弱势清理：持仓满 {WEAK_DAYS} 个交易日仍未回本（或满 {MIN_HOLD_DAYS} 天跌破 MA10 且未回本）清剩余；"
            f"④保护约束：剩余自然日 DTE≤{MIN_DTE_EXIT} 天必平，最长 {MAX_HOLD_CAP} 个交易日兜底（回测中多数在此之前已按上述信号退出）。"
            f"成本单边 {SLIP*100:.1f}% 滑点+2元/手，回测 {start_d.strftime('%Y-%m-%d')}～{end_d.strftime('%Y-%m-%d')}。"
        ),
    )

    js = "window.WAW = window.WAW || {};\nwindow.WAW.option=%s;\n" % json.dumps(out, ensure_ascii=False, separators=(",", ":"), default=str)
    open(OUT, "w", encoding="utf-8").write(js)
    st = stats["combo"]
    print("期权策略（MO 主腿事件/连跌 + 地量彩票 · 动态减仓）→ %s（%.0f KB）｜ 截至 %s" % (OUT, os.path.getsize(OUT) / 1024, out["asof"]))
    print("  合并：累计 %+.1f%%（净赚 %.2f 万） 年化 %.1f%% 最大回撤 %.1f%% ｜ %d 回合 胜率 %.0f%% 去最大1笔净赚 %.2f 万"
          % (st["total_ret"], st["pnl"] / 10000.0, st["cagr"], st["mdd"], st["n_trades"], st["win_rate"], st["ex1_pnl"] / 10000.0))
    print("  主腿：%d 回合 净赚 %.2f 万（累计 %+.1f%%） ｜ 彩票腿：%d 回合 净赚 %.2f 万（累计 %+.1f%%，胜率 %.0f%%，最大 %.1fx）"
          % (stats["main"]["n_trades"], stats["main"]["pnl"] / 10000.0, stats["main"]["total_ret"],
             stats["lottery"]["n_trades"], stats["lottery"]["pnl"] / 10000.0, stats["lottery"]["total_ret"],
             stats["lottery"]["win_rate"], stats["lottery"]["max_mult"]))
    print("  当前持仓 %d 笔 ｜ 待执行 %d 笔 ｜ %s" % (len(current_pos_list), len(pending_orders), monitors[0]["summary"]))
    return out

if __name__ == "__main__":
    main()
