# -*- coding: utf-8 -*-
"""P2 · 跨指数配置（L2）：8 指数截面排序 → web/alloc.js

设计原则：
- 截面问题，不做单指数时序预测：每周对 8 个指数按 4 个特征打截面 z 分，
  等权合成配置分，选 前 2 名 等权持有；
- 特征与方向全部来自先验理论（动量/估值/位置/波动），不拟合任何参数，
  因此整条回测路径无样本内成分；信号滞后 1 周，含双边万五成本敏感性；
- 闸门联动：沪深300 快频分 ≥0 满仓权益、-0.5~0 减半、<-0.5 清零（L1 决定做多少，L2 决定买什么）。

输出 web/alloc.js：asof, ranking[], picks, backtest{...}, rank_ic
"""
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, CACHE_DIR, DATA_DIR, APP_DATA  # noqa: E402
from select_etf import get_etf_code, get_etf_meta  # noqa: E402

PANEL = os.path.join(CACHE_DIR, "factor_panel.parquet")
OUT = os.path.join(ROOT, "web", "alloc.js")

EQ = ["沪深300", "上证50", "创业板指", "科创50", "中证500", "中证1000", "中证2000"]
FALLBACK_ALT = {"黄金ETF": "518880.SH", "国债ETF": "511260.SH", "纳指ETF": "513100.SH"}
ALT = {n: get_etf_code(n) for n in FALLBACK_ALT}
# 商品期货 ETF（2019-12 上市起纳入统一池，无 PE 自动按其余三特征打分；WAW_ALLOC_CMDTY=0 可回退 11 资产池）
CMDTY_ETF = {"豆粕ETF": "159985.SZ", "有色ETF": "159980.SZ", "能化ETF": "159981.SZ"}
# 大类资产：黄金 + 10 年国债 + 纳指（唯一低相关海外权益；标普/白银经评估增量为负或为零，见 AGENTS.md）
CASH_CODE = get_etf_code("短融ETF")   # 短融ETF：空仓信号清出的股票仓位的现金替代（不进打分池，避免零波动霸榜）
UNIVERSE = EQ + list(ALT)
# 特征与方向先验：+ 越大越该配。相对强度用 52 周涨幅的池内分位（12 个月动量，
# 稳健性检验：39–52 周为平台区，夏普 0.81–0.83；13 周窗口与 RSI 均更差，见 AGENTS.md）。
# 债/金无 PE（NaN 自动剔除），其余三特征与股指同口径。
FEATS = [("pe_pct_", -1, "PE 分位（便宜优先）"),
         ("dd156_", +1, "距 3 年高点"), ("vol13_", -1, "13 周波动（低波优先）")]
RPS_N = 52
TOP_N = 2
COST = 0.0005          # 单边万五


def load_etf_ret(etf_df, extra_df, code, fb_code):
    """读取 ETF 日收益；若四维筛选切换了新 ETF，则用原默认 ETF 收益回填其上市前历史。"""
    g_fb = etf_df[etf_df.ts_code == fb_code].drop_duplicates("trade_date").sort_values("trade_date")
    r_fb = g_fb.set_index("trade_date")["pct_chg"].astype(float) / 100
    if code == fb_code or extra_df is None:
        return r_fb
    g_new = extra_df[extra_df.ts_code == code].drop_duplicates("trade_date").sort_values("trade_date")
    if g_new.empty:
        return r_fb
    r_new = g_new.set_index("trade_date")["pct_chg"].astype(float) / 100
    return pd.concat([r_fb[r_fb.index < r_new.index[0]], r_new])


def cs_z(df):
    """截面 z 分（按行）。"""
    mu = df.mean(axis=1)
    sd = df.std(axis=1).replace(0, np.nan)
    return df.sub(mu, axis=0).div(sd, axis=0)


def perf(x):
    nav = (1 + x).cumprod()
    yrs = len(x) / 52.0
    cagr = nav.iloc[-1] ** (1 / yrs) - 1 if yrs > 0 else np.nan
    vola = x.std() * np.sqrt(52)
    dn = x[x < 0]
    dvol = dn.std() * np.sqrt(52) if len(dn) > 4 else np.nan
    uw, mx = 0, 0
    for v in (nav < nav.cummax()).values:
        uw = uw + 1 if v else 0
        mx = max(mx, uw)
    return dict(cagr=round(float(cagr) * 100, 1),
                sharpe=None if vola == 0 else round(float(x.mean() * 52 / vola), 2),
                mdd=round(float((nav / nav.cummax() - 1).min()) * 100, 1),
                vol=round(float(vola) * 100, 1),
                sortino=None if not dvol or np.isnan(dvol) else round(float(x.mean() * 52 / dvol), 2),
                max_uw=int(mx),
                cur_dd=round(float(nav.iloc[-1] / nav.cummax().iloc[-1] - 1) * 100, 1))


def main():
    panel = pd.read_parquet(PANEL)
    wd = panel.index
    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")
    px = px[px > 0]
    cols = {c: px[c].resample("W-FRI").last().reindex(wd).ffill() for c in EQ}
    etf = pd.read_csv(os.path.join(DATA_DIR, "alt_etf_daily.csv"), usecols=["ts_code", "trade_date", "close", "pct_chg"])
    etf["trade_date"] = pd.to_datetime(etf["trade_date"].astype(str))
    extra_pq = os.path.join(CACHE_DIR, "selected_etf_daily.parquet")
    extra_etf = None
    if os.path.exists(extra_pq):
        extra_etf = pd.read_parquet(extra_pq, columns=["ts_code", "trade_date", "close", "pct_chg"])
        extra_etf["trade_date"] = pd.to_datetime(extra_etf["trade_date"].astype(str))
    for n, code in ALT.items():
        r = load_etf_ret(etf, extra_etf, code, FALLBACK_ALT[n])
        nav = (1 + r.fillna(0)).cumprod()   # 复权净值：close 在份额拆分日有假跳空（513100 2022-01 一拆五）
        cols[n] = nav.resample("W-FRI").last().reindex(wd).ffill()
    UNIVERSE = EQ + list(ALT)
    # 白银（伦敦银现货，2006 起）：2026-12-06 对比回测后正式入池（年化 +2.6、夏普 +0.11，
    # 持仓仅 6/520 周、集中于主升浪——截面动量的机会主义持有；可交易工具为 161226 LOF/期货，存在跟踪误差）
    sv = pd.read_csv(os.path.join(APP_DATA, "silver_daily.csv"), parse_dates=["date"]).set_index("date")["close"]
    cols["白银"] = pd.to_numeric(sv, errors="coerce").resample("W-FRI").last().reindex(wd).ffill()
    UNIVERSE = UNIVERSE + ["白银"]
    if os.environ.get("WAW_ALLOC_CMDTY", "0") == "1":
        for n, code in CMDTY_ETF.items():
            g = etf[etf.ts_code == code].drop_duplicates("trade_date").sort_values("trade_date")
            r = g.set_index("trade_date")["pct_chg"].astype(float) / 100
            cols[n] = (1 + r.fillna(0)).cumprod().resample("W-FRI").last().reindex(wd).ffill()
        UNIVERSE = UNIVERSE + list(CMDTY_ETF)
    pw = pd.DataFrame(cols)
    ret = pw.pct_change()

    # 配置分：截面 z 等权（52 周相对强度 + 逐特征 NaN 安全合成，至少 3 个特征可用）
    rps = pw.pct_change(RPS_N).rank(axis=1, pct=True) - 0.5
    dd156 = pw / pw.rolling(156, min_periods=52).max() - 1
    vol13 = ret.rolling(13).std() * np.sqrt(52)
    parts = [cs_z(rps).reindex(columns=UNIVERSE),
             cs_z(vol13).reindex(columns=UNIVERSE) * -1,
             cs_z(dd156).reindex(columns=UNIVERSE)]
    pe_cols = [c for c in panel.columns if c.startswith("pe_pct_") and c[7:] in UNIVERSE]
    if pe_cols:
        pe = panel[pe_cols].copy()
        pe.columns = [c[7:] for c in pe_cols]
        parts.append((cs_z(pe) * -1).reindex(columns=UNIVERSE))
    tot = cnt = None
    for p in parts:
        tot = p.fillna(0) if tot is None else tot + p.fillna(0)
        cnt = p.notna().astype(int) if cnt is None else cnt + p.notna().astype(int)
    score = tot / cnt.replace(0, np.nan)
    score[cnt < 3] = np.nan
    score = score.where(score.notna().sum(axis=1) >= 5)

    # 组合：TopN 等权 + 排名缓冲（持有的指数跌出前 BUFFER 名才换出），滞后 1 周
    # WAW_ALLOC_TOPN>2（实验）：只选得分 > 0 的资产、每个固定 1/N 权重、空位配短融（现金）
    TOP_N = int(os.environ.get("WAW_ALLOC_TOPN", "2"))
    POS_CASH = TOP_N > 2
    rank = score.rank(axis=1, ascending=False)
    BUFFER = TOP_N + 2
    cash_ret_w = None
    if POS_CASH:
        cash_ret_w = (1 + load_etf_ret(etf, extra_etf, CASH_CODE, "511360.SH").fillna(0)).cumprod() \
            .resample("W-FRI").last().reindex(wd).ffill().pct_change().fillna(0)
    holds_list = []
    cur_holds = []
    for d in score.index:
        avail = rank.loc[d].dropna()
        if POS_CASH:
            avail = avail[score.loc[d, avail.index] > 0]
        if len(avail) >= 1:
            cur_holds = [c for c in cur_holds if c in avail.index and avail[c] <= BUFFER]
            for c in avail.sort_values().index:
                if len(cur_holds) >= TOP_N:
                    break
                if c not in cur_holds:
                    cur_holds.append(c)
        holds_list.append(list(cur_holds))
    hold = pd.DataFrame(0.0, index=score.index, columns=UNIVERSE)
    for d, hs in zip(score.index, holds_list):
        for c in hs:
            hold.loc[d, c] = 1.0
    if POS_CASH:
        w = hold / TOP_N                                  # 每个 1/N，空位为现金
    else:
        w = hold.div(hold.sum(axis=1).replace(0, np.nan), axis=0)
    w_l = w.shift(1)
    port = (w_l * ret).sum(axis=1)
    if POS_CASH:
        port = port + (1 - w_l.sum(axis=1)).fillna(0) * cash_ret_w
    turnover = (w_l - w_l.shift(1)).abs().sum(axis=1) / 2
    port_net = port - turnover * COST * 2
    bench_eq = ret[EQ].mean(axis=1)                   # 7 股指等权（股市基准）
    bench300 = ret["沪深300"]

    # 起点：分数有效且满 10 年窗口
    valid = port.dropna()
    start = max(valid.index[0], valid.index[-1] - pd.Timedelta(days=365 * 10))
    sl = slice(start, None)
    port, port_net, bench_eq, bench300, turnover = (x[sl] for x in (port, port_net, bench_eq, bench300, turnover))

    # 持有信号联动（L1 × L2）：沪深300 周度评分 < 0 → 只清空权益仓位（换短融ETF），黄金/国债保留
    gate_path = os.path.join(CACHE_DIR, "fast_hs300.parquet")
    port_gated = None
    signal_stats = None
    contrib = None
    if os.path.exists(gate_path):
        gate = pd.read_parquet(gate_path)["fast"].reindex(wd)
        # 分级闸门：评分≥0 满仓权益；-0.5~0 减半；<-0.5 清零（比硬清零少误伤，回测 15.5%/夏普 1.42）
        gpos = pd.Series(np.where(gate >= 0, 1.0, np.where(gate >= -0.5, 0.5, 0.0)),
                         index=gate.index).shift(1)
        cash_ret = (1 + load_etf_ret(etf, extra_etf, CASH_CODE, "511360.SH").fillna(0)).cumprod() \
            .resample("W-FRI").last().reindex(wd).ffill().pct_change().fillna(0)
        alt_cols = [c for c in UNIVERSE if c not in EQ]
        weq = w_l[EQ].mul(gpos, axis=0)
        blocked = w_l[EQ].mul(1 - gpos, axis=0).sum(axis=1)   # 被清出的权益权重 → 短融
        # 黄金闸门（实验，WAW_GOLD_GATE=1 开启）：黄金六维综合分 < 0 时黄金仓位也换短融
        w_alt = w_l[alt_cols]
        extra_cost = 0.0
        if os.environ.get("WAW_GOLD_GATE") == "1":
            try:
                import re as _re
                gj = _re.search(r"window\.WAW\.gold=(\{.*\});",
                                open(os.path.join(ROOT, "web", "gold.js"), encoding="utf-8").read(), _re.S)
                G = json.loads(gj.group(1))
                gs = pd.Series(G["chart"]["score"], index=pd.to_datetime(G["chart"]["dates"]))
                gpos_gold = (gs.reindex(wd).ffill() >= 0).astype(float).shift(1)
                gold_w = w_l["黄金ETF"] * gpos_gold.reindex(w_l.index).fillna(1.0)
                blocked = blocked + (w_l["黄金ETF"] - gold_w)
                w_alt = w_l[alt_cols].copy()
                w_alt["黄金ETF"] = gold_w
                extra_cost = (w_l["黄金ETF"] - gold_w).diff().abs().fillna(0)   # 黄金↔短融切换的额外换手
            except Exception as e:  # noqa: BLE001
                print("[warn] 黄金闸门读取失败：%s" % e)
        base_cash = (1 - w_l.sum(axis=1)).clip(lower=0).fillna(0) if POS_CASH else 0
        port_gated = ((weq * ret[EQ]).sum(axis=1) + (w_alt * ret[alt_cols]).sum(axis=1)
                      + (blocked + base_cash) * cash_ret - turnover * COST * 2 - extra_cost * COST * 2).dropna()
        # 杠杆实验（WAW_ALLOC_LEV，默认 1）：借款部分按 FIN 年化计息，交易成本随名义本金放大
        LEV = float(os.environ.get("WAW_ALLOC_LEV", "1"))
        if LEV != 1:
            FIN = float(os.environ.get("WAW_ALLOC_FIN", "0.05"))
            port_gated = (LEV * port_gated - (LEV - 1) * FIN / 52
                          - (LEV - 1) * turnover.reindex(port_gated.index).fillna(0) * COST * 2)
        port_gated = port_gated[port_gated.index >= start]

        # 信号质量：切换点后 4/13 周沪深300 走向 + 空仓期累计避开涨跌
        r300 = ret["沪深300"]
        sw_dates = gpos[(gpos != gpos.shift(1)) & gpos.notna()].index
        i300 = {d: i for i, d in enumerate(pw.index)}
        def fwd_of(d, n):
            i = i300.get(d)
            if i is None or i + n >= len(pw):
                return None
            return float(pw["沪深300"].iloc[i + n] / pw["沪深300"].iloc[i] - 1) * 100
        to_off = [fwd_of(d, 13) for d in sw_dates if gpos[d] == 0]
        to_on = [fwd_of(d, 13) for d in sw_dates if gpos[d] == 1]
        to_off = [v for v in to_off if v is not None]
        to_on = [v for v in to_on if v is not None]
        off_weeks = r300[(gpos == 0).reindex(r300.index).fillna(False)]
        signal_stats = dict(
            n_off=int(((gpos == 0) & (gpos.shift(1) == 1)).sum()),
            off_weeks=int((gpos == 0).sum()),
            off_fwd_med=round(float(np.median(to_off)), 1) if len(to_off) >= 3 else None,
            off_fwd_win=round(float((np.array(to_off) < 0).mean()) * 100) if to_off else None,
            on_fwd_med=round(float(np.median(to_on)), 1) if len(to_on) >= 3 else None,
            on_fwd_win=round(float((np.array(to_on) > 0).mean()) * 100) if to_on else None,
            avoid=round(float(off_weeks.sum()) * 100, 1))

        # 收益贡献分解（信号版口径，算术累计近似）
        wg = w_l.copy()
        wg[EQ] = wg[EQ].mul(gpos.reindex(w_l.index), axis=0)
        cg = (wg * ret).reindex(port_gated.index)
        contrib = {k: round(float(v), 1) for k, v in (cg.sum() * 100).items()}

    # 截面 rank IC：分数 vs 未来 4 周收益
    f4 = pw.shift(-4) / pw - 1
    ics = []
    for d in score.index[::4]:
        a, b = score.loc[d], f4.loc[d]
        df = pd.concat([a, b], axis=1).dropna()
        if len(df) >= 6:
            v = df.iloc[:, 0].corr(df.iloc[:, 1], method="spearman")
            if not np.isnan(v):
                ics.append(v)
    rank_ic = round(float(np.nanmean(ics)), 3)
    rank_ic_recent = round(float(np.nanmean(ics[-52:])), 3)

    tail = port.index[-520:]
    _gate_fast = (pd.read_parquet(gate_path)["fast"].reindex(wd)
                  if os.path.exists(gate_path) else None)
    navp = (1 + port_net.fillna(0)).cumprod()
    nave = (1 + bench_eq.fillna(0)).cumprod()
    idx_nav = {}
    for c in UNIVERSE:
        nav = (1 + ret[c][sl].fillna(0)).cumprod()
        idx_nav[c] = [round(float(x), 3) for x in (nav.reindex(tail) / nav.reindex(tail).iloc[0] - 1)]

    cur = score.iloc[-1].dropna().sort_values(ascending=False)
    ranking = []
    for name, v in cur.items():
        comps = {"52 周相对强度": round(float(rps.iloc[-1].get(name, float("nan"))), 2),
                 "距 3 年高点": round(float(dd156.iloc[-1][name]), 2),
                 "13 周波动": round(float(vol13.iloc[-1][name]), 2)}
        pecol = "pe_pct_" + name
        if pecol in panel.columns and not pd.isna(panel[pecol].iloc[-1]):
            comps["PE 分位"] = round(float(panel[pecol].iloc[-1]), 2)
        ranking.append(dict(name=name, score=round(float(v), 2),
                            pick=bool(name in holds_list[-1]), comps=comps))

    yearly = []
    for y, grp in port_net.groupby(port_net.index.year):
        if len(grp) < 8:
            continue
        b = bench_eq.reindex(grp.index)
        row = dict(year=int(y), ret=round(float((1 + grp).prod() - 1) * 100, 1),
                   bench=round(float((1 + b.fillna(0)).prod() - 1) * 100, 1))
        if port_gated is not None:
            g = port_gated.reindex(grp.index).dropna()
            if len(g):
                navg = (1 + g).cumprod()
                row["gated"] = round(float(navg.iloc[-1] - 1) * 100, 1)
                row["mdd"] = round(float((navg / navg.cummax() - 1).min()) * 100, 1)
                row["ex"] = round(row["gated"] - row["bench"], 1)
        yearly.append(row)

    # 调仓记录（排名缓冲触发的换仓）
    switches = []
    prev = None
    for d, hs in zip(score.index, holds_list):
        key = tuple(sorted(hs))
        if prev is not None and key != prev[0]:
            switches.append(dict(d=d.strftime("%Y-%m-%d"),
                                 out=[c for c in prev[1] if c not in hs],
                                 inn=[c for c in hs if c not in prev[1]]))
        prev = (key, hs)
    switches = switches[-12:][::-1]

    # 信号版月度胜率
    month_win = None
    if port_gated is not None and len(port_gated):
        mm = (1 + port_gated).resample("ME").prod() - 1
        mm = mm[mm.index >= start]
        month_win = round(float((mm > 0).mean()) * 100)

    payload = dict(
        asof=wd[-1].strftime("%Y-%m-%d"),
        etf_codes={**ALT, "短融ETF": CASH_CODE},
        etf_meta=get_etf_meta(),
        universe=UNIVERSE, top_n=TOP_N,
        rank_ic=rank_ic, rank_ic_recent=rank_ic_recent,
        turnover=round(float(turnover.mean()) * 52, 1),
        ranking=ranking,
        switches=switches, month_win=month_win,
        signal_stats=signal_stats, contrib=contrib,
        holdings=dict(
            recent=[dict(d=d.strftime("%Y-%m-%d"),
                         g=(None if _gate_fast is None else (1 if (_gate_fast.get(d) or 0) >= 0 else 0)),
                         h=[c for c in UNIVERSE if w_l.loc[d].get(c, 0) > 0])
                    for d in w_l.dropna().index[-104:]],
            weeks={c: int((w_l[c] > 0).sum()) for c in UNIVERSE},
            total=int(w_l.dropna().shape[0])),
        backtest=dict(
            dates=[d.strftime("%Y-%m-%d") for d in tail],
            strategy=[round(float(x), 3) for x in (navp.reindex(tail) / navp.reindex(tail).iloc[0] - 1)],
            benchmark=[round(float(x), 3) for x in (nave.reindex(tail) / nave.reindex(tail).iloc[0] - 1)],
            indices=idx_nav,
            stats=dict(strategy=perf(port_net), equal_weight=perf(bench_eq), hs300=perf(bench300),
                       gated=perf(port_gated) if port_gated is not None else None),
            gated=([round(float(x), 3) for x in ((1 + port_gated).cumprod().reindex(tail)
                    / (1 + port_gated).cumprod().reindex(tail).iloc[0] - 1)]
                   if port_gated is not None else None),
            yearly=yearly),
        method=("%d 资产（7 股指 + 黄金 + 10年国债 + 纳指 + 白银现货）·" % len(UNIVERSE) + "52 周相对强度 + PE 分位（仅股指）+ 距高点 + 低波 · 前 2 名 各半仓 · 跌出前 4 才换仓 · 评分 ≥0 满仓权益、−0.5~0 减半、<−0.5 清零（清出部分换短融）· 双边万五已扣。"),
    )

    def clean(o):
        if isinstance(o, dict):
            return {k: clean(v) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return [clean(v) for v in o]
        if isinstance(o, (np.floating,)):
            return float(o)
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.bool_,)):
            return bool(o)
        return o

    with open(OUT, "w", encoding="utf-8") as f:
        f.write("/* generated by src/build_alloc.py */\n")
        f.write("window.WAW = window.WAW || {};\nwindow.WAW.alloc=")
        json.dump(clean(payload), f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")

    st, be, b3 = perf(port_net), perf(bench_eq), perf(bench300)
    print("rank IC 全样本 %.3f ｜ 近 2 年 %.3f ｜ 年化换手 %.1f 倍" % (rank_ic, rank_ic_recent, payload["turnover"]))
    print("前 2 名 组合：年化 %+.1f%% 夏普 %.2f 回撤 %.1f%%" % (st["cagr"], st["sharpe"], st["mdd"]))
    if port_gated is not None:
        gt = perf(port_gated)
        print("前 2 名×闸门：年化 %+.1f%% 夏普 %.2f 回撤 %.1f%%" % (gt["cagr"], gt["sharpe"], gt["mdd"]))
    print("8 指数等权：年化 %+.1f%% 夏普 %.2f 回撤 %.1f%%" % (be["cagr"], be["sharpe"], be["mdd"]))
    print("沪深300：  年化 %+.1f%% 夏普 %.2f 回撤 %.1f%%" % (b3["cagr"], b3["sharpe"], b3["mdd"]))
    print("当前 Top%d：%s" % (TOP_N, "、".join(r["name"] for r in ranking if r["pick"])))
    for r in ranking:
        print("  %-6s %+.2f %s" % (r["name"], r["score"], "◀" if r["pick"] else ""))
    print("→ %s（%.0f KB）" % (OUT, os.path.getsize(OUT) / 1024))


if __name__ == "__main__":
    main()
