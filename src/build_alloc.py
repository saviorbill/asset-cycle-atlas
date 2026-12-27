# -*- coding: utf-8 -*-
"""P2 · 跨风格配置（L2）：4 大 A 股风格 + 黄金/国债/纳指/白银 截面排序 → web/alloc.js

设计原则：
- 用 4 个低相关、可 ETF 交易的风格指数（红利低波 / 创成长 / 创业板指 / 中证1000）替代高重叠的 7 宽基；
- 截面三因子等权 z 分：52 周相对强度（动量）+ 13 周低波 + 距 3 年高点（位置），不套用宽基 PE 分位；
- 组合：前 2 名各半仓，跌出前 4 才换仓；信号滞后 1 周，双边万五成本；
- L1 闸门：沪深300 周度评分 ≥0 满仓权益、<0 清零（清出部分换短融ETF）；
- QDII 风控：纳指ETF 近 20 日平均溢价率 > 12% 时暂停买入/调入，切换至下一名资产（避免额度溢价均值回归损耗）。

输出 web/alloc.js：asof, ranking[], picks, backtest{...}, rank_ic, qdii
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

LOCAL_IDX = ["创业板指", "中证1000"]
STYLE_IDX = {"红利低波": "H30269.CSI", "创成长": "399296.SZ"}
STYLE_ETF = {"红利低波": "512890.SH", "创成长": "159967.SZ"}
EQ = ["红利低波", "创成长", "创业板指", "中证1000"]
FALLBACK_ALT = {"黄金ETF": "518880.SH", "国债ETF": "511260.SH", "纳指ETF": "513100.SH"}
ALT = {n: get_etf_code(n) for n in FALLBACK_ALT}
CASH_CODE = get_etf_code("短融ETF")
QDII_PREM_TH = 0.12
RPS_N = 52
TOP_N = 2
GATE_FULL_TH = 0.0
GATE_HALF_TH = -0.4
GATE_HALF_MULT = 0.5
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


def load_style_weekly(wd, etf, extra_etf):
    """读取长历史风格指数（缓存 + 增量更新），ETF 上市后拼接真实 ETF 复权收益（含分红）。"""
    cache_fp = os.path.join(CACHE_DIR, "style_indices_daily.parquet")
    sidx = pd.read_parquet(cache_fp) if os.path.exists(cache_fp) else pd.DataFrame()
    try:
        import update_tushare as ut
        pro = ut.get_pro()
        frames = [sidx] if len(sidx) else []
        for nm, code in STYLE_IDX.items():
            sub = sidx[sidx["ts_code"] == code] if len(sidx) else pd.DataFrame()
            start = "20050101" if sub.empty else (pd.Timestamp(str(sub["trade_date"].max())) + pd.Timedelta(days=1)).strftime("%Y%m%d")
            if start <= pd.Timestamp.today().strftime("%Y%m%d"):
                df = ut.call(pro, "index_daily", ts_code=code, start_date=start)
                if df is not None and len(df):
                    df["name"] = nm
                    frames.append(df[["ts_code", "name", "trade_date", "close"]])
        if frames:
            sidx = pd.concat(frames, ignore_index=True).drop_duplicates(["ts_code", "trade_date"], keep="last")
            sidx.to_parquet(cache_fp, index=False)
    except Exception as e:  # noqa: BLE001
        print("[warn] 风格指数增量更新跳过（沿用缓存）：%s" % str(e)[:80])
    sidx = sidx.copy()
    sidx["dt"] = pd.to_datetime(sidx["trade_date"].astype(str))
    spx = sidx.pivot(index="dt", columns="name", values="close").sort_index()
    out = {}
    for nm, code in STYLE_ETF.items():
        g = etf[etf.ts_code == code].drop_duplicates("trade_date").sort_values("trade_date")
        r_etf = g.set_index("trade_date")["pct_chg"].astype(float) / 100
        s_etf = (1 + r_etf.fillna(0)).cumprod().resample("W-FRI").last().reindex(wd)
        r_idx = spx[nm].resample("W-FRI").last().reindex(wd).ffill().pct_change()
        first = s_etf.first_valid_index()
        r_all = pd.concat([r_idx[r_idx.index < first], s_etf.pct_change().loc[first:]]) if first is not None else r_idx
        out[nm] = (1 + r_all.fillna(0)).cumprod()
    return pd.DataFrame(out)


def load_nasdaq_prem(wd):
    """纳指ETF 20 日平均溢价率（close/unit_nav − 1，缓存 + 增量更新），用于 QDII 额度风控。"""
    cache_fp = os.path.join(CACHE_DIR, "nasdaq_premium_daily.parquet")
    prem = pd.read_parquet(cache_fp) if os.path.exists(cache_fp) else pd.DataFrame()
    try:
        import update_tushare as ut
        pro = ut.get_pro()
        frames = [prem] if len(prem) else []
        ed = pd.read_csv(os.path.join(DATA_DIR, "alt_etf_daily.csv"), usecols=["ts_code", "trade_date", "close"])
        extra_pq = os.path.join(CACHE_DIR, "selected_etf_daily.parquet")
        if os.path.exists(extra_pq):
            ed = pd.concat([ed, pd.read_parquet(extra_pq, columns=["ts_code", "trade_date", "close"])], ignore_index=True)
        ed = ed.drop_duplicates(["ts_code", "trade_date"], keep="last")
        for code in ["513100.SH", "513390.SH"]:
            sub = prem[prem["ts_code"] == code] if len(prem) else pd.DataFrame()
            start = "20150101" if sub.empty else (pd.Timestamp(str(sub["trade_date"].max())) + pd.Timedelta(days=1)).strftime("%Y%m%d")
            if start <= pd.Timestamp.today().strftime("%Y%m%d"):
                nv = ut.call(pro, "fund_nav", ts_code=code, start_date=start)
                if nv is not None and len(nv):
                    sub_ed = ed[ed["ts_code"] == code].copy()
                    sub_ed["trade_date"] = sub_ed["trade_date"].astype(str)
                    m = sub_ed.merge(nv[["nav_date", "unit_nav"]], left_on="trade_date", right_on="nav_date")
                    m = m.dropna(subset=["close", "unit_nav"])
                    m = m[m["unit_nav"] > 0]
                    frames.append(pd.DataFrame({"ts_code": code, "trade_date": m["trade_date"].astype(str),
                                                "prem": m["close"].astype(float) / m["unit_nav"].astype(float) - 1}))
        if frames:
            prem = pd.concat(frames, ignore_index=True).drop_duplicates(["ts_code", "trade_date"], keep="last")
            prem.to_parquet(cache_fp, index=False)
    except Exception as e:  # noqa: BLE001
        print("[warn] 纳指溢价更新跳过（沿用缓存）：%s" % str(e)[:80])
    if prem.empty:
        return pd.Series(0.0, index=wd), pd.Series(0.0, index=wd)
    prem["dt"] = pd.to_datetime(prem["trade_date"].astype(str))
    s = prem.sort_values("dt").drop_duplicates("dt", keep="last").set_index("dt")["prem"]
    s20 = s.rolling(20, min_periods=10).mean().resample("W-FRI").last().reindex(wd).ffill()
    return s.resample("W-FRI").last().reindex(wd).ffill(), s20


def cs_z(df):
    """截面 z 分（按行）。"""
    mu = df.mean(axis=1)
    sd = df.std(axis=1).replace(0, np.nan)
    return df.sub(mu, axis=0).div(sd, axis=0)


def build_open_weekly_returns(wd, etf, extra_etf, universe, cash_code, ret_fallback):
    """构造「下周一开盘调仓」周收益：隔夜跳空 ov（上周五复权收盘→本周一复权开盘）与日内 intra（本周一开盘→本周五复权收盘）。
    复权开盘价 = 复权净值 × (open/close)，规避 ETF 份额拆分/折算的未复权假跳空；ETF 未上市期回退用风格指数周收益。"""
    cols_in = ["ts_code", "trade_date", "open", "close", "pct_chg"]
    d_all = pd.concat([etf[cols_in], extra_etf[cols_in]] if extra_etf is not None else [etf[cols_in]], ignore_index=True)
    d_all = d_all.dropna(subset=["open", "close", "pct_chg"])
    code_of = {"红利低波": STYLE_ETF["红利低波"], "创成长": STYLE_ETF["创成长"],
               "创业板指": "159915.SZ", "中证1000": "512100.SH",
               **{k: v for k, v in ALT.items()}, "白银": "161226.SZ"}
    fb_map = dict(FALLBACK_ALT)
    fb_map["白银"] = "161226.SZ"

    mon_onav, fri_cnav, mon_cnav = {}, {}, {}
    for name in list(universe) + ["现金"]:
        code = cash_code if name == "现金" else code_of[name]
        fb = cash_code if name == "现金" else fb_map.get(name, code)
        g_fb = d_all[d_all.ts_code == fb].drop_duplicates("trade_date").sort_values("trade_date").set_index("trade_date")
        g_new = d_all[d_all.ts_code == code].drop_duplicates("trade_date").sort_values("trade_date").set_index("trade_date")
        if code != fb and len(g_new):
            r_ser = pd.concat([g_fb["pct_chg"].astype(float)[lambda x: x.index < g_new.index[0]] / 100, g_new["pct_chg"].astype(float) / 100])
            o_rat = pd.concat([g_fb["open"].astype(float)[lambda x: x.index < g_new.index[0]] / g_fb["close"].astype(float)[lambda x: x.index < g_new.index[0]],
                               (g_new["open"].astype(float) / g_new["close"].astype(float))])
        else:
            r_ser = g_fb["pct_chg"].astype(float) / 100
            o_rat = (g_fb["open"].astype(float) / g_fb["close"].astype(float))
        nav_c = (1 + r_ser.fillna(0)).cumprod()
        nav_o = nav_c * o_rat.reindex(nav_c.index).fillna(1.0)
        mon_cnav[name] = nav_c.resample("W-FRI").last().reindex(wd)
        mon_onav[name] = nav_o.resample("W-FRI").first().reindex(wd)
        fri_cnav[name] = nav_c.resample("W-FRI").last().reindex(wd)

    mo_o, mo_c, fc_c = pd.DataFrame(mon_onav), pd.DataFrame(mon_cnav), pd.DataFrame(fri_cnav)
    cols = list(universe)
    has_etf = mo_o[cols].notna() & fc_c[cols].notna()
    intra_etf = (fc_c[cols] / mo_o[cols] - 1.0).fillna(0.0)
    ov_etf = (mo_o[cols] / mo_c[cols].shift(1) - 1.0).fillna(0.0)   # 上周五复权收盘 = mo_c.shift(1)
    fb_df = ret_fallback[cols].reindex(wd).fillna(0.0)
    intra = intra_etf.where(has_etf, fb_df).fillna(0.0)
    ov = ov_etf.where(has_etf & has_etf.shift(1).fillna(False), 0.0).fillna(0.0)
    intra["现金"] = (fc_c["现金"] / mo_o["现金"] - 1.0).fillna(0.0)
    return ov, intra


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
    cols = {c: px[c].resample("W-FRI").last().reindex(wd).ffill() for c in LOCAL_IDX + ["沪深300"]}
    etf = pd.read_csv(os.path.join(DATA_DIR, "alt_etf_daily.csv"), usecols=["ts_code", "trade_date", "open", "close", "pct_chg"])
    etf["trade_date"] = pd.to_datetime(etf["trade_date"].astype(str))
    extra_pq = os.path.join(CACHE_DIR, "selected_etf_daily.parquet")
    extra_etf = None
    if os.path.exists(extra_pq):
        extra_etf = pd.read_parquet(extra_pq, columns=["ts_code", "trade_date", "open", "close", "pct_chg"])
        extra_etf["trade_date"] = pd.to_datetime(extra_etf["trade_date"].astype(str))
    for n, code in ALT.items():
        r = load_etf_ret(etf, extra_etf, code, FALLBACK_ALT[n])
        nav = (1 + r.fillna(0)).cumprod()   # 复权净值：close 在份额拆分日有假跳空（513100 2022-01 一拆五）
        cols[n] = nav.resample("W-FRI").last().reindex(wd).ffill()
    sv = pd.read_csv(os.path.join(APP_DATA, "silver_daily.csv"), parse_dates=["date"]).set_index("date")["close"]
    cols["白银"] = pd.to_numeric(sv, errors="coerce").resample("W-FRI").last().reindex(wd).ffill()
    for n, s in load_style_weekly(wd, etf, extra_etf).items():
        cols[n] = s
    UNIVERSE = EQ + list(ALT) + ["白银"]
    prem_last, prem20 = load_nasdaq_prem(wd)
    pw = pd.DataFrame(cols)
    ret = pw.pct_change()

    # 配置分：截面 z 等权（52 周相对强度 + 13 周低波 + 距 3 年高点，风格指数不套用宽基 PE 分位）
    rps = pw[UNIVERSE].pct_change(RPS_N).rank(axis=1, pct=True) - 0.5
    dd156 = pw[UNIVERSE] / pw[UNIVERSE].rolling(156, min_periods=52).max() - 1
    vol13 = pw[UNIVERSE].pct_change().rolling(13).std() * np.sqrt(52)
    parts = [cs_z(rps), cs_z(vol13) * -1, cs_z(dd156)]
    tot = cnt = None
    for p in parts:
        tot = p.fillna(0) if tot is None else tot + p.fillna(0)
        cnt = p.notna().astype(int) if cnt is None else cnt + p.notna().astype(int)
    score = tot / cnt.replace(0, np.nan)
    score[cnt < 3] = np.nan
    score = score.where(score.notna().sum(axis=1) >= 5)

    # QDII 额度风控：纳指ETF 20 日平均溢价 > 12% 时暂停买入/调入（滞后 1 周，无未来函数）
    qdii_blocked = (prem20.shift(1) > QDII_PREM_TH).reindex(wd).fillna(False)
    score.loc[qdii_blocked, "纳指ETF"] = np.nan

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
    w_l = w.shift(1)   # 信号周五收盘生成 → 下周一开盘执行的新仓权重（t 周收益用 w.shift(1)，隔夜部分用 w.shift(2)）
    ov_w, in_w = build_open_weekly_returns(wd, etf, extra_etf, UNIVERSE, CASH_CODE, ret)

    def open_exec_port(w_target):
        """w_target: 未加闸门的原始目标权重 DataFrame（列 UNIVERSE）。返回下周一开盘调仓的周收益与换手。"""
        new_w = w_target.shift(1).reindex(wd).fillna(0.0)
        old_w = w_target.shift(2).reindex(wd).fillna(0.0)
        new_cash = (1 - new_w.sum(axis=1)).clip(lower=0)
        p_on = (old_w * ov_w[UNIVERSE]).sum(axis=1)
        p_in = (new_w * in_w[UNIVERSE]).sum(axis=1) + new_cash * in_w["现金"]
        return p_on + p_in, new_w

    port, _ = open_exec_port(w)
    turnover = (w_l - w_l.shift(1)).abs().sum(axis=1) / 2
    port_net = port - turnover * COST * 2
    bench_eq = ret[EQ].mean(axis=1)                   # 4 大 A 股风格等权（股市基准）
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
        # 硬闸门：评分≥0 满仓权益；<0 清零换短融（近10年回测 年化17.2%/夏普1.63/回撤-8.2%）
        gpos = (gate >= 0).astype(float).shift(1)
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
        # 三级缓冲闸门目标权重：A 股权益 F≥0 满仓(×1)、−0.4≤F<0 半仓(×0.5)、F<−0.4 清零转短融；非 A 股资产不乘此闸门
        w_gated_target = w.copy()
        gvec_sig = pd.Series(np.where(gate >= GATE_FULL_TH, 1.0, np.where(gate >= GATE_HALF_TH, GATE_HALF_MULT, 0.0)), index=wd)
        w_gated_target[EQ] = w[EQ].mul(gvec_sig, axis=0)
        port_g_raw, new_w_g = open_exec_port(w_gated_target)
        to_g = (new_w_g - new_w_g.shift(1)).abs().sum(axis=1) / 2
        port_gated = (port_g_raw - to_g * COST * 2 - extra_cost * COST * 2).dropna()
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
        wg[EQ] = wg[EQ].mul(gvec_sig.shift(1).reindex(w_l.index).fillna(0.0), axis=0)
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
    for c in UNIVERSE + ["沪深300"]:
        nav = (1 + ret[c][sl].fillna(0)).cumprod()
        idx_nav[c] = [round(float(x), 3) for x in (nav.reindex(tail) / nav.reindex(tail).iloc[0] - 1)]

    cur = score.iloc[-1].sort_values(ascending=False, na_position="last")
    ranking = []
    for name, v in cur.items():
        comps = {"52 周相对强度": round(float(rps.iloc[-1].get(name, float("nan"))), 2),
                 "距 3 年高点": round(float(dd156.iloc[-1][name]), 2),
                 "13 周波动": round(float(vol13.iloc[-1][name]), 2)}
        if name == "纳指ETF":
            comps["20 日溢价率"] = round(float(prem20.iloc[-1]) * 100, 2)
        ranking.append(dict(name=name, score=(None if pd.isna(v) else round(float(v), 2)),
                            pick=bool(name in holds_list[-1]), comps=comps,
                            note=("溢价>12%暂停" if (name == "纳指ETF" and bool(qdii_blocked.iloc[-1])) else "")))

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

    # 最近已完成的周五正式信号（供模拟盘挂单与页面目标配置使用，周中未完成本周不当作新信号）
    now_ts = pd.Timestamp.now()
    cutoff_d = now_ts.normalize() if (now_ts.hour * 60 + now_ts.minute >= 15 * 60 + 5) else (now_ts.normalize() - pd.Timedelta(days=1))
    _sig_idxs = [i for i, d in enumerate(wd) if d <= cutoff_d]
    i_sig = _sig_idxs[-1] if _sig_idxs else len(wd) - 1
    d_sig = wd[i_sig]
    f_sig = float(gate.iloc[i_sig]) if pd.notna(gate.iloc[i_sig]) else 0.0
    gm_sig = float(gvec_sig.iloc[i_sig]) if pd.notna(gvec_sig.iloc[i_sig]) else 0.0
    signal_info = dict(date=str(d_sig.date()), picks=list(holds_list[i_sig]), f_score=round(f_sig, 4), gate_mult=gm_sig)

    payload = dict(
        signal=signal_info,
        asof=wd[-1].strftime("%Y-%m-%d"),
        etf_codes={**STYLE_ETF, "创业板指": "159915.SZ", "中证1000": "512100.SH",
                   **ALT, "白银": "161226.SZ", "短融ETF": CASH_CODE},
        etf_meta=get_etf_meta(),
        qdii=dict(code=ALT["纳指ETF"], prem20=round(float(prem20.iloc[-1]) * 100, 2),
                  threshold=QDII_PREM_TH * 100, blocked=bool(qdii_blocked.iloc[-1])),
        universe=UNIVERSE, top_n=TOP_N,
        rank_ic=rank_ic, rank_ic_recent=rank_ic_recent,
        turnover=round(float(turnover.mean()) * 52, 1),
        ranking=ranking,
        switches=switches, month_win=month_win,
        signal_stats=signal_stats, contrib=contrib,
        holdings=dict(
            recent=[dict(d=d.strftime("%Y-%m-%d"),
                         g=(None if _gate_fast is None else float(gvec_sig.shift(1).reindex(w_l.index).loc[d])),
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
        method=("%d 资产（红利低波 + 创成长 + 创业板指 + 中证1000 + 黄金 + 10年国债 + 纳指 + 白银）·" % len(UNIVERSE)
                + "52 周相对强度 + 距 3 年高点 + 13 周低波 · 前 2 名 各半仓 · 跌出前 4 才换仓 · 周五信号下周一开盘价成交 · "
                + "沪深300 评分 ≥0 满仓权益、−0.4~0 半仓、<−0.4 清零（清出部分换短融）· "
                + "纳指 20 日平均溢价 >12%% 暂停买入（本期溢价 %+.2f%%，%s）· 双边万五已扣。" % (
                    float(prem20.iloc[-1]) * 100, "已触发过滤" if bool(qdii_blocked.iloc[-1]) else "未触发")),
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
    print("4 风格等权：年化 %+.1f%% 夏普 %.2f 回撤 %.1f%%" % (be["cagr"], be["sharpe"], be["mdd"]))
    print("沪深300：  年化 %+.1f%% 夏普 %.2f 回撤 %.1f%%" % (b3["cagr"], b3["sharpe"], b3["mdd"]))
    print("当前 Top%d：%s ｜ 纳指20日溢价 %+.2f%%（%s）" % (
        TOP_N, "、".join(r["name"] for r in ranking if r["pick"]), float(prem20.iloc[-1]) * 100,
        "已触发>12%过滤" if bool(qdii_blocked.iloc[-1]) else "未触发"))
    for r in ranking:
        print("  %-6s %s %s" % (r["name"], ("%+.2f" % r["score"]) if r["score"] is not None else "  —  ", "◀" if r["pick"] else r["note"]))
    print("→ %s（%.0f KB）" % (OUT, os.path.getsize(OUT) / 1024))


if __name__ == "__main__":
    main()
