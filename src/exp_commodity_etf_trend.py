# -*- coding: utf-8 -*-
"""方案 1：商品 ETF / LOF + 趋势择时（10 万可执行，100 元起投，无杠杆无做空）

标的与信号源：
  518880 黄金ETF ← AU.SHF
  161226 白银LOF ← AG.SHF
  159985 豆粕ETF ← M.DCE
  159980 有色ETF ← CU/AL/ZN 等权期货指数
  159981 能化ETF ← TA/MA/RU/L 等权期货指数
  501018 原油LOF ← SC.INE
规则：对应期货三通道投票≥2 多 + ER120≥0.08 + 基差贴水 → 持有该 ETF；否则转短融ETF（511360）。
单只 ETF 权重上限 25%，周五信号、下周一执行，双边万五成本。
"""
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR  # noqa: E402
from exp_cta_enhance import load_continuous, load_carry_panel, WINDOWS  # noqa: E402
from exp_turtle_improved import donchian_state  # noqa: E402
from exp_turtle_cta import perf, COST  # noqa: E402

ETF_MAP = {"518880.SH": "黄金ETF", "161226.SZ": "白银LOF", "159985.SZ": "豆粕ETF",
           "159980.SZ": "有色ETF", "159981.SZ": "能化ETF", "501018.SH": "原油LOF"}


def refresh_etfs(fp):
    """补全商品 ETF 近期行情（失败则沿用本地缓存）。"""
    etf = pd.read_csv(fp)
    try:
        for line in open(os.path.expanduser("~/.ashare_env")):
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.strip().split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip("\"'"))
        import update_tushare as ut
        pro = ut.get_pro()
        changed = False
        for code in ETF_MAP:
            sub = etf[etf.ts_code == code]
            last = int(sub.trade_date.max()) if len(sub) else 20160101
            if last >= 20261201:
                continue
            df = ut.call(pro, "fund_daily", ts_code=code, start_date=str(last + 1), end_date="20261211")
            if df is not None and len(df):
                add = pd.DataFrame({"ts_code": code, "trade_date": df.trade_date.astype(int),
                                    "open": df.open, "high": df.high, "low": df.low, "close": df.close,
                                    "pre_close": df.pre_close, "change": df.change, "pct_chg": df.pct_chg,
                                    "vol": df.vol, "amount": df.amount})
                etf = pd.concat([etf, add], ignore_index=True).drop_duplicates(["ts_code", "trade_date"], keep="last")
                changed = True
                print("  补全 %s → %s" % (code, df.trade_date.max()))
        if changed:
            etf.to_csv(fp, index=False)
    except Exception as e:  # noqa: BLE001
        print("  ETF 更新跳过（%s）" % str(e)[:60])
    return pd.read_csv(fp)


def perf_w(x):
    x = x.dropna()
    nav = (1 + x).cumprod()
    yrs = len(x) / 52.0
    cagr = nav.iloc[-1] ** (1 / yrs) - 1
    vol = x.std() * np.sqrt(52)
    dn = x[x < 0]
    dvol = dn.std() * np.sqrt(52)
    return dict(cagr=round(cagr * 100, 2), sharpe=round(x.mean() * 52 / vol, 2),
                sortino=round(x.mean() * 52 / dvol, 2) if dvol > 0 else np.nan,
                mdd=round((nav / nav.cummax() - 1).min() * 100, 2), vol=round(vol * 100, 2),
                win=round((x > 0).mean() * 100, 1))


def main():
    fp = os.path.join(DATA_DIR, "alt_etf_daily.csv")
    etf = refresh_etfs(fp)
    etf["dt"] = pd.to_datetime(etf.trade_date.astype(str))
    # 用 pct_chg 复权净值（避免份额折算跳空）
    navs, rets = {}, {}
    for code in ETF_MAP:
        g = etf[etf.ts_code == code].drop_duplicates("dt").sort_values("dt")
        r = pd.to_numeric(g.pct_chg, errors="coerce").fillna(0) / 100.0
        s = (1 + r).cumprod()
        s.index = g.dt
        r.index = g.dt
        navs[code], rets[code] = s, r
    cg = etf[etf.ts_code == "511360.SH"].drop_duplicates("dt").sort_values("dt")
    cash_d = pd.to_numeric(cg.pct_chg, errors="coerce").fillna(0) / 100.0
    cash_d.index = cg.dt
    cash_w = (1 + cash_d).resample("W-FRI").prod() - 1

    data = load_continuous()
    carry = load_carry_panel()
    cal = pd.DatetimeIndex(sorted(set().union(*[set(d.index) for d in data.values()])))
    cal = cal[(cal >= "2019-12-01") & (cal <= "2026-12-11")]

    def long_signal(series_df, cy):
        ens = sum(donchian_state(series_df, wi, wo) for wi, wo in WINDOWS)
        conv = (ens / 3.0).where((ens / 3.0).abs() >= 0.5, 0.0)
        er120 = series_df.a_close.diff(120).abs() / series_df.a_close.diff().abs().rolling(120).sum()
        ok = (conv > 0) & (er120 >= 0.08) & (cy > -0.05)  # 排除深度升水即可，黄金ETF跟踪现货不宜套严格贴水
        return ok.astype(float)

    sig = pd.DataFrame(0.0, index=cal, columns=list(ETF_MAP))
    sig["518880.SH"] = long_signal(data["金属_AU.SHF"], carry["AU.SHF"])
    sig["161226.SZ"] = long_signal(data["金属_AG.SHF"], carry["AG.SHF"])
    sig["159985.SZ"] = long_signal(data["农产_M.DCE"], carry["M.DCE"])
    sig["501018.SH"] = long_signal(data["能化_SC.INE"], carry["SC.INE"])
    for code, syms in [("159980.SZ", ["金属_CU.SHF", "金属_AL.SHF", "金属_ZN.SHF"]),
                       ("159981.SZ", ["能化_TA.ZCE", "能化_MA.ZCE", "能化_RU.SHF", "能化_L.DCE"])]:
        sub_sig = pd.concat([long_signal(data[s], carry[s.split("_")[1]]) for s in syms], axis=1)
        # 板块内过半数品种多头共振才开仓
        sig[code] = (sub_sig.mean(axis=1) >= 0.5).astype(float)

    wk_fri = cal[cal.dayofweek == 4]
    wk_rets = pd.DataFrame({c: (1 + rets[c].reindex(cal).fillna(0)).resample("W-FRI").prod() - 1
                            for c in ETF_MAP}).reindex(wk_fri)
    cash_wk = cash_w.reindex(wk_fri).fillna(0)
    sig_wk = sig.resample("W-FRI").last().reindex(wk_fri).fillna(0)

    w = pd.DataFrame(0.0, index=wk_fri, columns=list(ETF_MAP))
    for i in range(len(wk_fri)):
        active = sig_wk.iloc[i]
        on = active[active > 0].index.tolist()
        if not on:
            continue
        each = min(0.25, 1.0 / len(on))
        for c in on:
            w.iat[i, w.columns.get_loc(c)] = each
    w_l = w.shift(1).fillna(0)
    cash_l = (1 - w_l.sum(axis=1)).clip(lower=0)
    strat = (w_l * wk_rets.fillna(0)).sum(axis=1) + cash_l * cash_wk
    turnover = w_l.diff().abs().sum(axis=1).fillna(w_l.abs().sum(axis=1))
    strat_net = strat - turnover * 0.001  # 双边万五
    bench_ew = wk_rets.fillna(0).mean(axis=1)

    alloc = pd.read_json  # noqa
    import re, json
    aj = json.loads(re.search(r"window.WAW.alloc=(\{.*\});",
                              open(os.path.join(ROOT, "web", "alloc.js")).read(), re.S).group(1))
    wk_idx = pd.to_datetime(aj["backtest"]["dates"])
    a_ret = (1 + pd.Series(aj["backtest"]["gated"], index=wk_idx, dtype=float)).pct_change(fill_method=None).dropna()
    a_wk = (1 + a_ret).resample("W-FRI").prod() - 1

    df = pd.concat({"择时": strat_net, "等权持有": bench_ew, "A股轮动": a_wk}, axis=1).loc["2020-02-01":].dropna()
    blend = 0.5 * df["A股轮动"] + 0.5 * df["择时"]
    print("\n== 方案 1：商品 ETF 趋势择时（2020-02 ~ 2026-12，%d 周）==" % len(df))
    for lbl, s in [("商品 ETF 等权买入持有", df["等权持有"]),
                   ("商品 ETF 趋势择时（单只≤25%）", df["择时"]),
                   ("50% A股轮动 + 50% 商品ETF择时", blend),
                   ("A股大类资产轮动（对照）", df["A股轮动"])]:
        p = perf_w(s)
        print("  %-32s %s | 卡玛 %.2f" % (lbl, p, round(p["cagr"] / abs(p["mdd"]), 2)))
    print("  择时与A股轮动周收益相关 %.3f" % df["择时"].corr(df["A股轮动"]))
    print("  平均商品ETF仓位 %.0f%%，平均持有 %.1f 只" % (w.loc[df.index].sum(axis=1).mean() * 100,
          (w.loc[df.index] > 0).sum(axis=1).mean()))
    yr = ((1 + df["择时"]).resample("YE").prod() - 1) * 100
    print("  择时分年度:", {k.year: round(float(v), 1) for k, v in yr.items()})


if __name__ == "__main__":
    main()
