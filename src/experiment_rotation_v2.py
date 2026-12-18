# -*- coding: utf-8 -*-
"""离线实验：板块轮动改进方案对比（不改动线上 web/sector_rotation.js）"""
import os
import sys
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import CACHE_DIR, INDEX_CSV  # noqa: E402

COST = 0.0005


def resid_momentum(r, b, win, skip=5):
    """滚动 OLS: r_i = a + beta * r_m + e，计算过去 win 日残差收益 / 残差波动（t 值）"""
    out = pd.DataFrame(index=r.index, columns=r.columns, dtype=float)
    for c in r.columns:
        x = r[c].values
        y = b.values
        res = np.full(len(r), np.nan)
        for i in range(win + skip, len(r)):
            ys = y[i - win - skip:i - skip]
            xs = x[i - win - skip:i - skip]
            if np.isnan(ys).any() or np.isnan(xs).any():
                continue
            vx = np.var(ys)
            if vx <= 1e-12:
                continue
            beta = np.cov(xs, ys, ddof=0)[0, 1] / vx
            alpha = xs.mean() - beta * ys.mean()
            eps = xs - (alpha + beta * ys)
            sd = eps.std(ddof=2)
            res[i] = eps.sum() / (sd * np.sqrt(len(eps))) if sd > 1e-9 else 0.0
        out[c] = res
    return out


def load_all():
    th = pd.read_parquet(os.path.join(CACHE_DIR, "theme_daily.parquet"))
    th["date"] = pd.to_datetime(th["date"])
    cal = pd.DatetimeIndex(sorted(th["date"].unique()))
    ret = th.pivot(index="date", columns="theme", values="ret_mv").reindex(cal).fillna(0)
    amt = th.pivot(index="date", columns="theme", values="amount").reindex(cal).fillna(0)
    fl = pd.read_parquet(os.path.join(CACHE_DIR, "sector_flow_daily.parquet"))
    fl = fl[fl["kind"] == "theme"].pivot(index="date", columns="sector", values="net_mf").reindex(cal).fillna(0).reindex(columns=ret.columns, fill_value=0)

    px = pd.read_csv(INDEX_CSV, parse_dates=["date"]).set_index("date")["沪深300"].dropna().reindex(cal).ffill()
    b_ret = px.pct_change(fill_method=None).fillna(0)
    b_nav = px / px.iloc[0]

    # 残差动量（120 日、240 日，跳过最近 5 日防短期反转）
    rm120 = resid_momentum(ret, b_ret, 120, skip=5)
    rm240 = resid_momentum(ret, b_ret, 240, skip=5)
    res_mom = 0.5 * rm120.rank(axis=1, pct=True) + 0.5 * rm240.rank(axis=1, pct=True)

    # 普通相对动量
    nav = (1 + ret).cumprod()
    rs_raw = 0.5 * (nav / nav.shift(20) - 1) + 0.5 * (nav / nav.shift(60) - 1)
    rs_sc = rs_raw.sub(b_nav / b_nav.shift(60) - 1, axis=0).rank(axis=1, pct=True)

    # 资金流
    flow_ratio = (fl.rolling(20).sum() / amt.rolling(20).sum().replace(0, np.nan)).fillna(0) * 100
    cap_sc = flow_ratio.rank(axis=1, pct=True)

    # 拥挤度（3 年分位）
    share = amt.div(amt.sum(axis=1).replace(0, np.nan), axis=0).fillna(0)
    sh20 = share.rolling(20, min_periods=10).mean()
    crowd = pd.DataFrame(index=cal, columns=ret.columns, dtype=float)
    for i in range(len(cal)):
        if i < 120:
            crowd.iloc[i] = 50.0
        else:
            w = sh20.iloc[max(0, i - 749):i + 1]
            crowd.iloc[i] = (w <= sh20.iloc[i]).mean() * 100

    # 盈利拐点（申万一级 → 20 主题，保守按法定披露截止日 +15 天可用）
    from theme_map import THEMES
    sw2th = {
        "电子": "半导体电子", "计算机": "计算机软件", "通信": "计算机软件", "医药生物": "医药生物",
        "食品饮料": "食品饮料", "家用电器": "家用电器", "电力设备": "新能源设备", "汽车": "汽车",
        "银行": "银行", "非银金融": "非银金融", "房地产": "房地产", "建筑材料": "建筑建材", "建筑装饰": "建筑建材",
        "有色金属": "有色金属", "煤炭": "煤炭", "钢铁": "钢铁", "石油石化": "石油石化", "基础化工": "基础化工",
        "机械设备": "机械装备", "公用事业": "公用环保", "环保": "公用环保", "交通运输": "公用环保",
        "商贸零售": "消费传媒", "社会服务": "消费传媒", "传媒": "消费传媒", "纺织服饰": "消费传媒", "轻工制造": "消费传媒",
        "国防军工": "军工农业其他", "农林牧渔": "军工农业其他",
    }
    fp = pd.read_parquet(os.path.join(CACHE_DIR, "fund_panel.parquet"))
    fp = fp[(fp["asset_type"] == "sector") & fp["op_yoy"].notna()].copy()
    fp["theme"] = fp["name"].map(sw2th)
    fp = fp.dropna(subset=["theme"])

    def avail_date(d):
        # end_date 为报告期当月 1 日（如 2018-10-01 代表三季报）：三季报 11/15 可用，半年报 9/15，一季报 5/15，年报次年 5/15
        m = d.month
        if m in (1, 2, 3):
            return pd.Timestamp(d.year, 5, 15)
        if m in (4, 5, 6):
            return pd.Timestamp(d.year, 9, 15)
        if m in (7, 8, 9):
            return pd.Timestamp(d.year, 11, 15)
        return pd.Timestamp(d.year + 1, 5, 15)

    fp["avail"] = fp["end_date"].map(avail_date)
    th_earn = fp.groupby(["theme", "avail"]).agg(op_yoy=("op_yoy", "mean"), or_yoy=("or_yoy", "mean")).reset_index().sort_values("avail")
    th_earn["accel"] = th_earn.groupby("theme")["op_yoy"].diff()
    earn_sc = pd.DataFrame(50.0, index=cal, columns=ret.columns)
    accel_sc = pd.DataFrame(50.0, index=cal, columns=ret.columns)
    for t in THEMES:
        sub = th_earn[th_earn["theme"] == t].set_index("avail")
        s_lvl = (0.6 * sub["op_yoy"] + 0.4 * sub["or_yoy"]).reindex(cal, method="ffill")
        s_acc = sub["accel"].reindex(cal, method="ffill")
        earn_sc[t] = s_lvl
        accel_sc[t] = s_acc
    earn_sc = earn_sc.rank(axis=1, pct=True)
    accel_sc = accel_sc.rank(axis=1, pct=True)

    # 大盘状态（P0 总开关）
    ma200 = px.rolling(200).mean()
    ma60 = px.rolling(60).mean()
    above = px > ma200
    slope_down = ma200 < ma200.shift(20)
    mom13w = px / px.shift(65) - 1

    # 4 档总开关：MA200 上方=100%；跌破 MA200 但在 5% 内=40%；深度跌破或 MA200 下行且跌破=0%
    pos_ma = pd.Series(1.0, index=cal)
    pos_ma[~above] = 0.4
    pos_ma[(~above) & (slope_down | (px < ma200 * 0.95))] = 0.0

    # 绝对动量总开关：大盘 13 周收益为负时降至 0%~30%
    pos_abs = pd.Series(1.0, index=cal)
    pos_abs[mom13w < 0] = 0.2
    pos_abs[(mom13w < 0) & (~above)] = 0.0

    # 波动率状态：沪深300 20日年化波动率 & 1年分位；市场宽度（20主题 13周正收益占比）
    vol20 = b_ret.rolling(20).std() * np.sqrt(252)
    vol_pct = vol20.rolling(252, min_periods=120).rank(pct=True)
    sec_mom65 = nav / nav.shift(65) - 1
    breadth65 = (sec_mom65 > 0).mean(axis=1)
    pos_vol = pd.Series(1.0, index=cal)
    pos_vol[(vol_pct > 0.85) & (px < ma60)] = 0.3
    pos_vol[(vol_pct > 0.92) & (mom13w < 0)] = 0.0
    pos_breadth = (0.2 + 1.6 * breadth65).clip(0.0, 1.0)

    return dict(cal=cal, ret=ret, px=px, b_ret=b_ret, nav=nav, rs_sc=rs_sc, cap_sc=cap_sc,
                crowd=crowd, res_mom=res_mom, earn_sc=earn_sc, accel_sc=accel_sc,
                pos_ma=pos_ma, pos_abs=pos_abs, sec_mom65=sec_mom65, pos_vol=pos_vol, pos_breadth=pos_breadth)


def perf(r_daily, dates):
    nav = (1 + r_daily).cumprod()
    yrs = (dates[-1] - dates[0]).days / 365.25
    cagr = (nav.iloc[-1] ** (1 / yrs) - 1) * 100
    mdd = (nav / nav.cummax() - 1).min() * 100
    sharpe = r_daily.mean() / r_daily.std() * np.sqrt(252) if r_daily.std() > 0 else 0
    calmar = cagr / abs(mdd) if mdd < 0 else 0
    return dict(cagr=cagr, mdd=mdd, sharpe=sharpe, calmar=calmar, nav=nav)


def run():
    D = load_all()
    cal, ret = D["cal"], D["ret"]
    fri = [d for d in pd.Series(cal, index=cal).resample("W-FRI").last().dropna() if d >= pd.Timestamp("2017-01-01")]

    # (名称, 评分模式, 调仓间隔周, 板块绝对动量过滤, 组合波动目标, 总开关)
    strategies = [
        ("基准 旧评分 周频 满仓", "old", 1, False, None, None),
        ("A3 旧评分 + 板块绝对动量(周频)", "old", 1, True, None, None),
        ("A4 旧评分 + 板块绝对动量(双周)", "old", 2, True, None, None),
        ("A5 旧评分 + 板块绝对动量 + 波动目标15%", "old", 2, True, 0.15, None),
        ("A6 旧评分 + 板块绝对动量 + 恐慌降仓", "old", 2, True, None, "vol"),
        ("B1 残差+盈利 双周 满仓", "new", 2, False, None, None),
        ("C1 残差+盈利 + 板块绝对动量(双周)", "new", 2, True, None, None),
        ("C2 残差+盈利 + 板块绝对动量 + 波动15%", "new", 2, True, 0.15, None),
        ("C3 残差+盈利 + 板块绝对动量 + 恐慌降仓", "new", 2, True, None, "vol"),
        ("C4 残差+盈利 + 板块绝对动量 + 宽度仓位", "new", 2, True, None, "breadth"),
        ("C5 残差+盈利 周频 + 板块绝对动量 + 波动15%", "new", 1, True, 0.15, None),
        ("C6 残差+盈利 + 绝对动量 + 波动15% + 恐慌", "new", 2, True, 0.15, "vol"),
    ]

    target_w = {}
    for idx, d in enumerate(fri):
        i = cal.get_loc(d)
        g_crowd = D["crowd"].iloc[i]
        ok = g_crowd[g_crowd < 85].index
        if len(ok) < 5:
            ok = g_crowd.index
        old_s = 0.35 * D["rs_sc"].iloc[i] + 0.35 * D["cap_sc"].iloc[i] + 0.30 * (1 - g_crowd / 100)
        new_s = (0.45 * D["res_mom"].iloc[i] + 0.25 * D["rs_sc"].iloc[i]
                 + 0.15 * D["earn_sc"].iloc[i] + 0.15 * D["accel_sc"].iloc[i])
        for name, mode, _, _, _, _ in strategies:
            sc = old_s if mode == "old" else new_s
            top = sc.loc[ok].nlargest(5).index
            w = pd.Series(0.0, index=ret.columns)
            w.loc[top] = 0.2
            target_w[(name, idx)] = w

    start_i = cal.get_loc(fri[0])
    daily_dates = cal[start_i:]
    res = {}
    details = {}
    for name, mode, step, sec_abs, voltgt, gate in strategies:
        w_cur = pd.Series(0.0, index=ret.columns)
        scale = 1.0
        r_list = []
        turn_sum = 0.0
        for k, dt in enumerate(daily_dates):
            r_p = float((w_cur * scale * ret.loc[dt]).sum()) if k > 0 else 0.0
            f_idx = fri.index(dt) if dt in fri else None
            if f_idx is not None and f_idx % step == 0:
                w_new = target_w[(name, f_idx)]
                if sec_abs:
                    m65 = D["sec_mom65"].loc[dt]
                    w_new = w_new.where(m65 > 0, 0.0)
                # 组合自身过去 20 日波动率目标
                if voltgt and len(r_list) >= 20:
                    rv = np.std(r_list[-20:]) * np.sqrt(252)
                    scale = min(1.0, voltgt / rv) if rv > 1e-6 else 1.0
                else:
                    scale = 1.0
                if gate == "vol":
                    scale = min(scale, float(D["pos_vol"].loc[dt]))
                elif gate == "breadth":
                    scale = min(scale, float(D["pos_breadth"].loc[dt]))
                turn = float((w_new - w_cur).abs().sum() / 2.0)
                r_p -= turn * COST * 2
                turn_sum += turn
                w_cur = w_new
            r_list.append(r_p)
        r_s = pd.Series(r_list, index=daily_dates)
        st = perf(r_s, daily_dates)
        yrs = (daily_dates[-1] - daily_dates[0]).days / 365.25
        oos = r_s[r_s.index >= "2022-01-01"]
        oos_st = perf(oos, oos.index)
        res[name] = (st, oos_st, turn_sum / yrs)
        details[name] = r_s

    hs_st = perf(D["b_ret"].loc[daily_dates], daily_dates)
    hs_oos = perf(D["b_ret"].loc["2022-01-01":], D["b_ret"].loc["2022-01-01":].index)
    print("回测区间: %s ~ %s" % (daily_dates[0].date(), daily_dates[-1].date()))
    print("%-38s | %7s %7s %6s %6s | %7s %7s %6s | %6s" % ("策略", "年化", "回撤", "夏普", "卡玛", "22后年化", "22后回撤", "22后夏普", "年换手"))
    print("-" * 122)
    print("%-38s | %+6.2f%% %6.2f%% %6.2f %6.2f | %+6.2f%% %6.2f%% %6.2f | %5.1fx" % (
        "沪深300", hs_st["cagr"], hs_st["mdd"], hs_st["sharpe"], hs_st["calmar"], hs_oos["cagr"], hs_oos["mdd"], hs_oos["sharpe"], 0))
    for name, (st, oos, to) in res.items():
        print("%-38s | %+6.2f%% %6.2f%% %6.2f %6.2f | %+6.2f%% %6.2f%% %6.2f | %5.1fx" % (
            name, st["cagr"], st["mdd"], st["sharpe"], st["calmar"], oos["cagr"], oos["mdd"], oos["sharpe"], to))


if __name__ == "__main__":
    run()
