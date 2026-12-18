# -*- coding: utf-8 -*-
"""A股板块评分轮动策略回测（无未来函数）→ web/sector_rotation.js

数据：theme_daily.parquet（20 主题市值加权日收益/成交额/PE 中位数，2016 起）
      sector_flow_daily.parquet（个股大单+超大单净流入聚合，亿元）
      alt_top_list_tushare.csv（龙虎榜净买入）
规则：
  每周五收盘计算五维评分（RS 25% + CAP 25% + VAL 15% + CAT 15% + POS 20%，横截面分位）
  → 按周五收盘价成交（尾盘集合竞价可执行）→ 持有完整下周一至周五
  交易成本：单边万五（0.0005），按调仓换手率双边扣除
  回测区间：2017-01-06 ~ 最新完整周五（首年 2016 作为滚动窗口预热期）
"""
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import INDEX_CSV, CACHE_DIR, STOCK_BASIC_CSV, TOP_LIST_CSV  # noqa: E402
from theme_map import industry_to_theme  # noqa: E402

OUT = os.path.join(ROOT, "web", "sector_rotation.js")
COST = 0.0005


def load_inputs():
    th = pd.read_parquet(os.path.join(CACHE_DIR, "theme_daily.parquet"))
    th["date"] = pd.to_datetime(th["date"])
    fl = pd.read_parquet(os.path.join(CACHE_DIR, "sector_flow_daily.parquet"))
    fl = fl[fl["kind"] == "theme"].pivot(index="date", columns="sector", values="net_mf").sort_index()

    cols = ["trade_date", "ts_code", "net_amount"]
    lhb = pd.read_csv(TOP_LIST_CSV, usecols=cols, dtype={"trade_date": str})
    sb = pd.read_csv(STOCK_BASIC_CSV, usecols=["ts_code", "industry"]).dropna(subset=["industry"])
    sb["theme"] = sb["industry"].map(industry_to_theme)
    lhb = lhb.merge(sb[["ts_code", "theme"]], on="ts_code", how="inner")
    lhb["date"] = pd.to_datetime(lhb["trade_date"])
    lhb["net"] = pd.to_numeric(lhb["net_amount"], errors="coerce").fillna(0) / 1e8
    lhb_p = lhb.groupby(["date", "theme"])["net"].sum().unstack("theme").sort_index()

    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")["沪深300"].dropna()
    return th, fl, lhb_p, px


def build_weekly_scores(th, fl, lhb_p, px):
    dates = sorted(th["date"].unique())
    cal = pd.DatetimeIndex(dates)
    # 日度宽表
    ret = th.pivot(index="date", columns="theme", values="ret_mv").reindex(cal).fillna(0)
    amt = th.pivot(index="date", columns="theme", values="amount").reindex(cal).fillna(0)
    pe = th.pivot(index="date", columns="theme", values="pe_median").reindex(cal)
    fl = fl.reindex(cal).fillna(0).reindex(columns=ret.columns, fill_value=0)
    lhb = lhb_p.reindex(cal).fillna(0).reindex(columns=ret.columns, fill_value=0)
    b_ret = px.pct_change(fill_method=None).reindex(cal).fillna(0)
    b_nav = (1 + b_ret).cumprod()

    nav = (1 + ret).cumprod()
    r20 = nav / nav.shift(20) - 1
    r60 = nav / nav.shift(60) - 1
    b20 = b_nav / b_nav.shift(20) - 1
    b60 = b_nav / b_nav.shift(60) - 1
    rs_raw = 0.5 * (r20.sub(b20, axis=0)) + 0.5 * (r60.sub(b60, axis=0))

    amt20 = amt.rolling(20).sum() / 1e8
    mf20 = fl.rolling(20).sum()
    flow_ratio = (mf20 / amt20.replace(0, np.nan)).fillna(0) * 100
    # 近 4 周（20 日按 5 日分段）主力净流入为正的次数
    pos_wks = sum((fl.shift(5 * k).rolling(5).sum() > 0).astype(float) for k in range(4))
    flow_raw = flow_ratio + 0.04 * (pos_wks - 2)

    tot_amt = amt.sum(axis=1).replace(0, np.nan)
    share = amt.div(tot_amt, axis=0).fillna(0)
    sh20 = share.rolling(20, min_periods=10).mean()

    # 每周五采样（若周五休市取该周最后一个交易日）
    wk_days = pd.Series(cal, index=cal).resample("W-FRI").last().dropna().tolist()
    wk_days = [d for d in wk_days if d >= pd.Timestamp("2017-01-01")]

    rows = []
    for d in wk_days:
        i = cal.get_loc(d)
        if i < 255:
            continue
        b0, b1 = max(0, i - 749), i + 1
        p0 = max(0, i - 1249)
        sh_win = sh20.iloc[b0:b1]
        pe_win = pe.iloc[p0:i + 1]
        sh_now = sh20.iloc[i]
        pe_now = pe.iloc[i]
        crowd = (sh_win <= sh_now).mean() * 100
        pos_sc = (100 - crowd).clip(0, 100)
        pe_pct = pd.Series(index=ret.columns, dtype=float)
        for c in ret.columns:
            s = pe_win[c].dropna()
            s = s[s > 0]
            if len(s) >= 60 and pd.notna(pe_now[c]) and pe_now[c] > 0:
                pe_pct[c] = (s <= pe_now[c]).mean() * 100
        val_sc = (100 - pe_pct).fillna(50.0)

        rs_sc = rs_raw.iloc[i].rank(pct=True) * 100
        cap_sc = flow_raw.iloc[i].rank(pct=True) * 100
        cat_raw = (lhb.iloc[max(0, i - 19):i + 1].sum() / amt20.iloc[i].replace(0, np.nan)).fillna(0) * 1000
        cat_sc = cat_raw.rank(pct=True) * 100

        score = (0.25 * rs_sc + 0.25 * cap_sc + 0.15 * val_sc + 0.15 * cat_sc + 0.20 * pos_sc)
        wk_ret = (nav.iloc[i] / nav.iloc[max(0, i - 5)] - 1) * 100
        ytd_base = nav[nav.index < "%d-01-01" % d.year].iloc[-1]
        ytd = (nav.iloc[i] / ytd_base - 1) * 100
        for c in ret.columns:
            rows.append(dict(
                date=d, theme=c, score=round(float(score[c]), 2),
                rs=round(float(rs_sc[c]), 1), cap=round(float(cap_sc[c]), 1),
                val=round(float(val_sc[c]), 1), cat=round(float(cat_sc[c]), 1), pos=round(float(pos_sc[c]), 1),
                crowd=round(float(crowd[c]), 1), ret20=round(float(r20.iloc[i][c] * 100 - b20.iloc[i] * 100), 2),
                mf20=round(float(mf20.iloc[i][c]), 2), wk_ret=float(wk_ret[c]), ytd=float(ytd[c]),
            ))
    return pd.DataFrame(rows), cal, ret, b_ret


def perf_stats(nav, rets, dates, cost_total, n_picks):
    yrs = (dates[-1] - dates[0]).days / 365.25
    cagr = (nav.iloc[-1] ** (1 / yrs) - 1) * 100 if yrs > 0 else 0
    vol = rets.std() * np.sqrt(52) * 100
    sharpe = (rets.mean() * 52) / (rets.std() * np.sqrt(52)) if rets.std() > 0 else 0
    mdd = (nav / nav.cummax() - 1).min() * 100
    calmar = cagr / abs(mdd) if mdd < 0 else 0
    win = (rets > 0).mean() * 100
    return dict(
        cagr=round(float(cagr), 2), vol=round(float(vol), 2), sharpe=round(float(sharpe), 2),
        mdd=round(float(mdd), 2), calmar=round(float(calmar), 2), win=round(float(win), 1),
        cost_pct=round(float(cost_total * 100), 2), avg_n=round(float(np.mean(n_picks)), 1) if n_picks else None,
        final=round(float(nav.iloc[-1]), 3),
    )


def main():
    th, fl, lhb_p, px = load_inputs()
    scores, cal, ret, b_ret = build_weekly_scores(th, fl, lhb_p, px)
    fri_dates = sorted(scores["date"].unique())
    themes = sorted(th["theme"].unique())

    # 周五 t 出信号 → 次周首个交易日（周一/周二）收盘调仓 → 持有至下周五收盘
    strategies = {
        "focus68": ("重点配置 ≥68分·非拥挤（周频）", lambda g: g[(g["score"] >= 68) & (g["crowd"] < 85)]),
        "top3": ("Top3 评分轮动·剔拥挤（周频）", lambda g: g[g["crowd"] < 85].nlargest(3, "score")),
        "top5": ("Top5 评分轮动·剔拥挤（周频）", lambda g: g[g["crowd"] < 85].nlargest(5, "score")),
        "top3_m": ("Top3 评分轮动·剔拥挤（4周频）", lambda g: g[g["crowd"] < 85].nlargest(3, "score")),
        "top5_m": ("Top5 评分轮动·剔拥挤（4周频）", lambda g: g[g["crowd"] < 85].nlargest(5, "score")),
        "top5_raw": ("Top5 评分轮动·不剔拥挤（周频）", lambda g: g.nlargest(5, "score")),
    }
    monthly_keys = {"top3_m", "top5_m"}
    navs = {k: [1.0] for k in strategies}
    rets_map = {k: [] for k in strategies}
    costs_map = {k: 0.0 for k in strategies}
    picks_map = {k: [] for k in strategies}
    prev_w = {k: pd.Series(0.0, index=themes) for k in strategies}
    hs_nav = [1.0]
    ew_nav = [1.0]
    out_dates = []

    for idx in range(len(fri_dates) - 1):
        d_sig = fri_dates[idx]
        d_next = fri_dates[idx + 1]
        week_days = cal[(cal > d_sig) & (cal <= d_next)]
        if len(week_days) < 2:
            continue
        hold_days = week_days
        g = scores[scores["date"] == d_sig].set_index("theme")
        for k, (_, fn) in strategies.items():
            if k in monthly_keys and idx > 0 and idx % 4 != 0 and prev_w[k].sum() > 0:
                w = prev_w[k]
                sel = w[w > 0].index.tolist()
                cost = 0.0
            else:
                sel = fn(g).index.tolist()
                w = pd.Series(1.0 / len(sel), index=sel) if sel else pd.Series(0.0, index=themes)
                turnover = float((w - prev_w[k]).abs().sum() / 2.0)
                cost = turnover * COST * 2  # 卖出+买入双边万五
            costs_map[k] += cost
            r_hold = float((w * ret.loc[hold_days].sum()).sum()) - cost
            navs[k].append(navs[k][-1] * (1 + r_hold))
            rets_map[k].append(r_hold)
            picks_map[k].append(len(sel))
            prev_w[k] = w
        hs_r = float(b_ret.loc[hold_days].sum())
        hs_nav.append(hs_nav[-1] * (1 + hs_r))
        ew_r = float(ret.loc[hold_days].mean(axis=1).sum())
        ew_nav.append(ew_nav[-1] * (1 + ew_r))
        out_dates.append(d_next)

    out_dates = [pd.Timestamp(fri_dates[0])] + [pd.Timestamp(d) for d in out_dates]
    hs_s = pd.Series(hs_nav, index=out_dates)
    ew_s = pd.Series(ew_nav, index=out_dates)
    stats = {}
    series = {"dates": [str(d.date()) for d in out_dates], "hs300": [round(x, 4) for x in hs_nav],
              "equal20": [round(x, 4) for x in ew_nav]}
    dd_series = {}
    for k, (label, _) in strategies.items():
        s = pd.Series(navs[k], index=out_dates)
        r_s = pd.Series([0.0] + rets_map[k], index=out_dates)
        st = perf_stats(s, r_s.iloc[1:], out_dates, costs_map[k], picks_map[k])
        st["excess_hs300"] = round(st["cagr"] - stats["hs300"]["cagr"], 2) if "hs300" in stats else None
        stats[k] = dict(label=label, **st)
        series[k] = [round(x, 4) for x in navs[k]]
        dd_series[k] = [round(float(x * 100), 2) for x in (s / s.cummax() - 1)]
    stats["hs300"] = dict(label="沪深300", **perf_stats(hs_s, hs_s.pct_change().fillna(0), out_dates, 0, None))
    stats["equal20"] = dict(label="20主题等权", **perf_stats(ew_s, ew_s.pct_change().fillna(0), out_dates, 0, None))
    for k in strategies:
        stats[k]["excess_hs300"] = round(stats[k]["cagr"] - stats["hs300"]["cagr"], 2)
        stats[k]["excess_ew"] = round(stats[k]["cagr"] - stats["equal20"]["cagr"], 2)
    series["dd_top5"] = dd_series["top5"]
    series["dd_focus68"] = dd_series["focus68"]

    # 分年度收益
    years = sorted(set(d.year for d in out_dates))
    yearly = []
    for y in years:
        row = {"year": y}
        mask = [d.year == y for d in out_dates]
        sub_d = [d for d, m in zip(out_dates, mask) if m]
        for k, arr in [("hs300", hs_nav), ("equal20", ew_nav)] + [(k, navs[k]) for k in strategies]:
            s = pd.Series(arr, index=out_dates)
            prev = s[s.index < sub_d[0]]
            base_v = prev.iloc[-1] if len(prev) else 1.0
            row[k] = round(float(s.loc[sub_d[-1]] / base_v - 1) * 100, 2)
        yearly.append(row)

    # 最新一周信号与调仓记录
    last_d = fri_dates[-1]
    g_last = scores[scores["date"] == last_d].sort_values("score", ascending=False).copy()
    g_last["date"] = g_last["date"].dt.strftime("%Y-%m-%d")
    latest_rows = g_last.to_dict("records")
    switches = []
    for idx in range(max(0, len(fri_dates) - 14), len(fri_dates)):
        d_sig = fri_dates[idx]
        g = scores[scores["date"] == d_sig]
        top5 = g[g["crowd"] < 85].nlargest(5, "score")
        foc = g[(g["score"] >= 68) & (g["crowd"] < 85)]
        switches.append(dict(
            date=str(pd.Timestamp(d_sig).date()),
            top5=top5["theme"].tolist(),
            focus= foc["theme"].tolist(),
            mean_top5_next=round(float(top5["next_ret"].mean()), 2) if "next_ret" in top5 else None,
        ))

    # 计算每周 Top5 / 重点配置 的次周实际收益（用于验证胜率）
    wk_fwd = []
    ic_list = []
    for idx in range(len(fri_dates) - 1):
        d_sig, d_next = fri_dates[idx], fri_dates[idx + 1]
        week_days = cal[(cal > d_sig) & (cal <= d_next)]
        if len(week_days) < 2:
            continue
        hold_days = week_days
        r_wk = ret.loc[hold_days].sum() * 100
        g = scores[scores["date"] == d_sig].copy()
        g["fwd"] = g["theme"].map(r_wk)
        ic_list.append(float(g["score"].corr(g["fwd"], method="spearman")))
        t5 = g[g["crowd"] < 85].nlargest(5, "score")
        fc = g[(g["score"] >= 68) & (g["crowd"] < 85)]
        wk_fwd.append(dict(date=str(pd.Timestamp(d_sig).date()), top5=float(t5["fwd"].mean()),
                           focus=float(fc["fwd"].mean()) if len(fc) else None, n_focus=len(fc)))
    wf = pd.DataFrame(wk_fwd)
    sig_summary = dict(
        top5_win=round(float((wf["top5"] > 0).mean() * 100), 1),
        top5_avg=round(float(wf["top5"].mean()), 3),
        focus_win=round(float((wf["focus"].dropna() > 0).mean() * 100), 1) if wf["focus"].notna().any() else None,
        focus_avg=round(float(wf["focus"].mean()), 3) if wf["focus"].notna().any() else None,
        focus_weeks=int(wf["focus"].notna().sum()),
        total_weeks=len(wf),
        ic_score=round(float(np.nanmean(ic_list)), 3),
    )

    payload = dict(
        asof=str(pd.Timestamp(last_d).date()), start=str(out_dates[0].date()), end=str(out_dates[-1].date()),
        cost="单边万五（0.05%），周五收盘出信号并按收盘价成交（尾盘竞价可执行），持有至下周五收盘",
        stats=stats, series=series, yearly=yearly, latest=latest_rows,
        switches=switches, sig=sig_summary,
    )
    js = "window.WAW = window.WAW || {};\nwindow.WAW.sector_rotation=%s;\n" % json.dumps(
        payload, ensure_ascii=False, separators=(",", ":"))
    open(OUT, "w", encoding="utf-8").write(js)
    print("板块轮动回测 → %s（%.1f KB，%s ~ %s）" % (OUT, os.path.getsize(OUT) / 1024, payload["start"], payload["end"]))
    for k in ["hs300", "equal20", "focus68", "top3", "top5", "top3_m", "top5_m", "top5_raw"]:
        s = stats[k]
        print("  %-22s 年化 %+6.2f%% ｜ 夏普 %4.2f ｜ 回撤 %6.2f%% ｜ 卡玛 %4.2f ｜ 超额沪深300 %+6.2f%% ｜ 均持仓 %s" % (
            s["label"], s["cagr"], s["sharpe"], s["mdd"], s["calmar"], s.get("excess_hs300") or 0, s.get("avg_n")))
    print("  信号统计：%s" % sig_summary)


if __name__ == "__main__":
    main()
