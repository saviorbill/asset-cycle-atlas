# -*- coding: utf-8 -*-
"""CTA 回测：日频调仓 vs 周度调仓 对比（离线，只读，不改 web/）。

日频（现状）：signed_units / raw_w 每日按信号重算（周五只换池），日频调仓。
周度：每周五收盘把当日截面（signed_units、raw_w、板块缩放、目标波动缩放）冻结，
      下一周 5 个交易日沿用，下周五再更新；周内不做方向/单位/规模调整。
成本与风控同 build_cta：板块 ≤1/3、总敞口 ≤3.5、目标波动 15%、COST=0.0004。
"""
import os
import sys
import inspect
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import build_cta as B  # noqa: E402

TARGET_VOL = B.TARGET_VOL
COST = 0.0004


def run():
    data = B.load_continuous()
    carry = B.load_carry_panel()
    src = inspect.getsource(B.compute_cta)
    patched = src.replace(
        "return daily_ret, sig_rows, weights_now, latest_day, fri_pools[-3:]",
        "return daily_ret, sig_rows, weights_now, latest_day, fri_pools[-3:], signed_units, raw_w, cal, is_fri, sec_scale, scale_cap, vol_scale, rets")
    ns = dict(B.__dict__)
    exec(patched, ns)
    out = ns["compute_cta"](data, carry, TARGET_VOL)
    daily_ret, sig_rows, weights_now, latest_day, pool_hist, su, rw, cal, is_fri, sec_scale, scale_cap, vol_scale, rets = out

    # 资产日收益 + 板块映射
    r_asset = pd.DataFrame({k: df.a_close.pct_change(fill_method=None).reindex(cal).fillna(0) for k, df in data.items()})
    sec_map = {k: k.split("_")[0] for k in data}

    # 周度：每周五冻结截面（周五收盘 → 下一周）
    n = len(cal)
    lev = np.zeros(n, dtype=int)
    last = -1
    for i in range(n):
        lev[i] = max(last, 0)
        if is_fri[i]:
            last = i
    su_w = su.iloc[lev].set_axis(cal)
    rw_w = rw.iloc[lev].set_axis(cal)

    # 板块预算（周度）
    sec_risk_w = pd.DataFrame(0.0, index=cal, columns=["金属", "黑色", "能化", "农产", "新能源"])
    for k in data:
        sec_risk_w[sec_map[k]] = sec_risk_w[sec_map[k]] + rw_w[k]
    total_u = sec_risk_w.sum(axis=1).replace(0, np.nan)
    sec_scale_w = sec_risk_w.copy()
    for sc in sec_risk_w.columns:
        excess = sec_risk_w[sc] > total_u / 3.0
        sec_scale_w.loc[excess, sc] = (total_u[excess] / 3.0 / sec_risk_w.loc[excess, sc]).values
    sec_scale_w = sec_scale_w.fillna(1.0)
    rets_w = pd.DataFrame(0.0, index=cal, columns=data.keys())
    for k in data:
        rets_w[k] = su_w[k] * sec_scale_w[sec_map[k]] * r_asset[k]

    gross_w = rw_w.sum(axis=1)
    cap_w = np.where(gross_w > 3.5, 3.5 / gross_w.replace(0, np.nan), 1.0)
    port_raw_w = (rets_w.mul(cap_w, axis=0)).sum(axis=1)
    rv_w = port_raw_w.ewm(halflife=20).std().shift(1) * np.sqrt(244)
    vs_w = (TARGET_VOL / rv_w.replace(0, np.nan)).clip(upper=2.5).fillna(1.0)
    vs_w = vs_w.iloc[lev].set_axis(cal)          # 周内冻结
    turnover_w = rw_w.diff().abs().sum(axis=1) * COST * vs_w
    weekly_ret = port_raw_w * vs_w - turnover_w + 0.015 / 244.0

    # 日频成本序列（对照）
    turnover_d = rw.diff().abs().sum(axis=1) * COST * vol_scale
    daily2 = port_raw_w * 0 + 0  # placeholder
    return dict(cal=cal, daily_ret=daily_ret, weekly_ret=weekly_ret,
                rw_d=rw, rw_w=rw_w, su=su, su_w=su_w, vs_d=vol_scale, vs_w=vs_w,
                turnover_d=turnover_d, turnover_w=turnover_w, is_fri=is_fri,
                sig_rows=sig_rows, weights_now=weights_now, latest_day=latest_day,
                rets=rets, rets_w=rets_w)


def perf(x, ppy=244):
    x = x.dropna()
    if len(x) < 20:
        return None
    nav = (1 + x).cumprod()
    yrs = len(x) / ppy
    cagr = nav.iloc[-1] ** (1 / yrs) - 1
    vol = x.std() * np.sqrt(ppy)
    sharpe = x.mean() * ppy / vol if vol > 0 else None
    dd = nav / nav.cummax() - 1
    mdd = dd.min()
    # 最长水下（水下天数）
    uw = mx = 0
    for v in (dd < -1e-12).values:
        uw = uw + 1 if v else 0
        mx = max(mx, uw)
    calmar = cagr / abs(mdd) if mdd < 0 else None
    return dict(cagr=cagr * 100, vol=vol * 100, sharpe=sharpe, mdd=mdd * 100,
                uw=int(mx), calmar=calmar, years=yrs,
                win=(x > 0).mean() * 100)


def main():
    r = run()
    cal = r["cal"]
    daily, weekly = r["daily_ret"], r["weekly_ret"]
    print("  数据起止: %s ~ %s" % (cal[0].date(), cal[-1].date()))
    windows = [("全样本 2012-01 起", "2012-01-01", None),
               ("2012-01 ~ 2026-11-30（当前统计口径）", "2012-01-01", "2026-11-30"),
               ("2017-01 起（网页图坐标）", "2017-01-01", None),
               ("近 5 年", "2021-12-21", None),
               ("近 3 年", "2023-12-21", None)]
    for nm, s, e in windows:
        d = daily.loc[(daily.index >= s) & ((daily.index <= e) if e else True)]
        w = weekly.loc[(weekly.index >= s) & ((weekly.index <= e) if e else True)]
        pd_ = perf(d); pw_ = perf(w)
        print("\n=== %s ===" % nm)
        print("  %-8s | %8s %8s %8s %8s %8s %8s | %s" % ("口径", "年化", "年化波动", "夏普", "最大回撤", "卡玛", "最长水下", "换手/年"))
        for label, p, rwmat in [("日频调仓", pd_, r["rw_d"]), ("周度调仓", pw_, r["rw_w"])]:
            if p is None:
                continue
            turn = rwmat.diff().abs().sum(axis=1).loc[d.index if label == "日频调仓" else w.index].sum() / (
                (d.index if label == "日频调仓" else w.index)[-1] - (d.index if label == "日频调仓" else w.index)[0]).days * 365.25
            print("  %-8s | %+7.2f%% %7.2f%% %7.2f %+7.2f%% %7.2f %7d 天 | %.1f" %
                  (label, p["cagr"], p["vol"], p["sharpe"], p["mdd"], p["calmar"], p["uw"], turn))
    # 分年度
    print("\n=== 分年度收益（日频 / 周度） ===")
    for y in range(2012, 2027):
        d = daily[daily.index.year == y]
        w = weekly[weekly.index.year == y]
        if len(d) < 20:
            continue
        rd = (1 + d).prod() - 1
        rwv = (1 + w).prod() - 1
        print("  %d: 日频 %+7.1f%%  周度 %+7.1f%%  差 %+6.1fpp" % (y, rd * 100, rwv * 100, (rd - rwv) * 100))
    # 周内日更频率
    print("\n  日频：有仓位变动(方向/单位)的交易日占比 %.1f%%" % (100 * (((r["su"].diff().abs().sum(axis=1) > 1e-9) | (r["rw_d"].diff().abs().sum(axis=1) > 1e-9)).sum() / len(cal))))
    print("  周度：有仓位变动的交易日占比 %.1f%%" % (100 * ((r["rw_w"].diff().abs().sum(axis=1) > 1e-9).sum() / len(cal))))


if __name__ == "__main__":
    main()
