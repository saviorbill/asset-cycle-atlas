# -*- coding: utf-8 -*-
"""跨市场长期验证 → web/global.js

问题：A股股/金/债只有 10 年数据，「动量+避险资产轮动」范式是否在更长历史、
其他市场成立？用同一套规则（52 周相对强度 + 距高点 + 低波，前 2 名 + 排名缓冲，
周频，双边万五）在美股/日本市场回测：

- 美国（1975 起）：标普500 + 美债10Y（DGS10 收益率构建总回报代理，久期 8）+ 黄金（伦敦金）
- 日本（1989 起）：日经225 + 日债10Y（FRED IRLTLT01JPM156N，月度插值，久期 8）+ 黄金（美元金价）

债券总回报为近似（ret ≈ y/52 − D×Δy），不含汇率对冲；仅作策略范式验证，不构成可交易组合。
"""
import json
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import OVERSEAS_DIR, APP_DATA  # noqa: E402
import fred  # noqa: E402

OUT = os.path.join(ROOT, "web", "global.js")
COST = 0.0005
TOP_N, BUFFER = 2, 3


def weekly_xlsx(code):
    df = pd.read_excel(os.path.join(OVERSEAS_DIR, "K线导出_%s_日线数据.xlsx" % code))
    df = df[["交易时间", "收盘价"]].dropna()
    df.columns = ["date", "close"]
    df["date"] = pd.to_datetime(df["date"])
    s = df.drop_duplicates("date").set_index("date")["close"].sort_index()
    s = s[s > 0]
    return s


def bond_tr(y, wd, dur=8.0):
    """收益率序列 → 周频总回报指数（近似）。"""
    yw = y.reindex(y.index.union(wd)).ffill().reindex(wd)
    ret = yw.shift(1) / 100 / 52 - dur * yw.diff() / 100
    return (1 + ret.fillna(0)).cumprod()


def fred_series(sid):
    rows = fred.series(sid)
    if not rows:
        return None
    return pd.Series({pd.Timestamp(d): (np.nan if v == "." else float(v))
                      for d, v in rows.items()}).sort_index().dropna()


def cs_z(df):
    return df.sub(df.mean(axis=1), axis=0).div(df.std(axis=1).replace(0, np.nan), axis=0)


def run_market(name, prices, since):
    px = pd.DataFrame(prices).dropna(how="all")
    wd_all = px.resample("W-FRI").last().ffill()
    wd = wd_all.index[wd_all.index >= pd.Timestamp(since)]
    pw = wd_all.reindex(wd).dropna()
    ret = pw.pct_change()
    rps = pw.pct_change(52).rank(axis=1, pct=True) - 0.5
    dd = pw / pw.rolling(156, min_periods=52).max() - 1
    vol = ret.rolling(13).std() * np.sqrt(52)
    tot = cs_z(rps).fillna(0) + cs_z(dd).fillna(0) + cs_z(vol).fillna(0) * -1
    cnt = cs_z(rps).notna().astype(int) + cs_z(dd).notna().astype(int) + cs_z(vol).notna().astype(int)
    score = tot / cnt.replace(0, np.nan)
    score[cnt < 3] = np.nan

    rank = score.rank(axis=1, ascending=False)
    cur, hl = [], []
    for d in score.index:
        av = rank.loc[d].dropna()
        if len(av) >= TOP_N:
            cur = [c for c in cur if c in av.index and av[c] <= BUFFER]
            for c in av.sort_values().index:
                if len(cur) >= TOP_N:
                    break
                if c not in cur: cur.append(c)
        hl.append(list(cur))
    hold = pd.DataFrame(0.0, index=score.index, columns=pw.columns)
    for d, hs in zip(score.index, hl):
        for c in hs:
            hold.loc[d, c] = 1.0
    w = hold.div(hold.sum(axis=1).replace(0, np.nan), axis=0).shift(1)
    port = ((w * ret).sum(axis=1) - (w - w.shift(1)).abs().sum(axis=1) / 2 * COST * 2).dropna()

    def perf(x):
        nav = (1 + x).cumprod()
        yrs = len(x) / 52.0
        return dict(cagr=round(float(nav.iloc[-1] ** (1 / yrs) - 1) * 100, 1),
                    sharpe=round(float(x.mean() * 52 / (x.std() * np.sqrt(52))), 2),
                    mdd=round(float((nav / nav.cummax() - 1).min()) * 100, 1))

    stock = pw.columns[0]
    bench = ret[stock].reindex(port.index).dropna()
    navp = (1 + port).cumprod()
    navb = (1 + bench).cumprod()
    # 年度采样，控制体积
    yrs_p = navp.resample("YE").last()
    yrs_b = navb.resample("YE").last()
    dates = [d.strftime("%Y") for d in yrs_p.index]
    alt_share = round(float((hold[[c for c in pw.columns if c != stock]].sum().sum()
                             / hold.sum().sum()) * 100))
    return dict(name=name, since=str(port.index[0].date()), assets=list(pw.columns),
                stats=dict(strategy=perf(port), stock=perf(bench)), alt_share=alt_share,
                years=dates,
                nav=[round(float(v), 2) for v in (yrs_p / yrs_p.iloc[0])],
                bench=[round(float(v), 2) for v in (yrs_b / yrs_b.iloc[0])])


def main():
    gold = pd.read_csv(os.path.join(APP_DATA, "gold_brent.csv"), parse_dates=["date"]).set_index("date")["gold"].dropna()
    dgs = fred_series("DGS10")
    jgb = fred_series("IRLTLT01JPM156N")

    spx = weekly_xlsx("SPX")
    n225 = weekly_xlsx("N225")

    us_wd = spx.resample("W-FRI").last().dropna().index
    us_bond = bond_tr(dgs, us_wd) if dgs is not None else None
    jp_wd = n225.resample("W-FRI").last().dropna().index
    jp_bond = bond_tr(jgb, jp_wd) if jgb is not None else None

    out = []
    if us_bond is not None:
        out.append(run_market("美国", {"标普500": spx, "美债10Y": us_bond, "黄金": gold}, "1975-06-01"))
    if jp_bond is not None:
        out.append(run_market("日本", {"日经225": n225, "日债10Y": jp_bond, "黄金": gold}, "1990-01-01"))

    payload = dict(
        asof=pd.Timestamp.now().strftime("%Y-%m-%d"),
        markets=out,
        method="与指数策略同一套规则（52 周相对强度 + 距高点 + 低波 · 前 2 名 · 双边万五）；债券为收益率构建的总回报代理（久期 8），未对冲汇率。",
    )
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("/* generated by src/build_global.py */\n")
        f.write("window.WAW = window.WAW || {};\nwindow.WAW.global=")
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")
    for m in out:
        print("%s（%s 起，%s）策略：年化 %+.1f%% 夏普 %.2f 回撤 %.1f%% ｜ 股指：年化 %+.1f%% 夏普 %.2f 回撤 %.1f%% ｜ 避险资产持仓占比 %d%%" % (
            m["name"], m["since"], "/".join(m["assets"]),
            m["stats"]["strategy"]["cagr"], m["stats"]["strategy"]["sharpe"], m["stats"]["strategy"]["mdd"],
            m["stats"]["stock"]["cagr"], m["stats"]["stock"]["sharpe"], m["stats"]["stock"]["mdd"],
            m["alt_share"]))
    print("→ %s（%.0f KB）" % (OUT, os.path.getsize(OUT) / 1024))


if __name__ == "__main__":
    main()
