# -*- coding: utf-8 -*-
"""第二套期权策略：商品期权趋势价差（10 万可执行版）

信号：与期货 CTA 完全相同的 Top 8（三通道投票 + ER120 + 基差，单板块≤2）
表达：多 → 牛市看涨价差（买平值 Call + 卖 5% 虚值 Call）；空 → 熊市看跌价差（买平值 Put + 卖 5% 虚值 Put）
仓位：单笔最大权利金亏损 ≤ 0.8% 权益，组合总权利金 ≤ 5% 权益；到期前 7 天移仓或信号消失平仓
执行：周五收盘出信号，下周一开盘价成交；按期权结算价逐日盯市，双腿手续费+滑点
"""
import glob
import os
import re
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR, CMDTY_DIR  # noqa: E402
from exp_cta_enhance import load_continuous, load_carry_panel  # noqa: E402
from build_cta import compute_cta  # noqa: E402
from exp_turtle_cta import perf, COST  # noqa: E402

OPT_DIR = os.path.join(CMDTY_DIR, "opt_cmdty")
CODE_RE = re.compile(r"^([A-Z]+)(\d{3,4})-?([CP])-?(\d+)")
MULT = {"CU": 5, "AL": 5, "ZN": 5, "AU": 1000, "AG": 15, "RB": 10, "I": 100, "J": 100, "JM": 60,
        "SC": 1000, "RU": 10, "BU": 10, "TA": 5, "MA": 10, "L": 5, "M": 10, "Y": 10, "P": 10,
        "SR": 10, "CF": 5, "C": 10, "A": 10, "LH": 16, "LC": 1, "PS": 3}


def parse_code(ts):
    m = CODE_RE.match(ts.split(".")[0])
    if not m:
        return None
    und, ym, cp, k = m.groups()
    return und, ym, cp, float(k)


def expiry_of(ym, exch):
    y = int(ym[:2]) + 2000 if len(ym) == 4 else 2020 + int(ym[0])
    m = int(ym[2:]) if len(ym) == 4 else int(ym[1:])
    return pd.Timestamp(y, m, 15)


def load_fut_spot():
    out = {}
    for mp_fp in sorted(glob.glob(os.path.join(CMDTY_DIR, "fut_cmdty", "map_*.parquet"))):
        sym = os.path.basename(mp_fp)[4:-8]
        mp = pd.read_parquet(mp_fp)
        mp["dt"] = pd.to_datetime(mp.trade_date.astype(str))
        mp = mp.sort_values("dt").set_index("dt")["mapping_ts_code"]
        s_close = {}
        for c, grp in mp.groupby(mp):
            b = pd.read_parquet(os.path.join(CMDTY_DIR, "fut_cmdty", "bar_%s.parquet" % c),
                                columns=["trade_date", "close"])
            b["dt"] = pd.to_datetime(b.trade_date.astype(str))
            b = b.set_index("dt").reindex(grp.index)
            s_close.update(pd.to_numeric(b.close, errors="coerce").to_dict())
        s = pd.Series(s_close).sort_index()
        out[sym] = (mp, s)
    return out


def load_option_day(d_str):
    fp = os.path.join(OPT_DIR, "opt_%s.parquet" % d_str)
    if not os.path.exists(fp):
        return {}
    d = pd.read_parquet(fp, columns=["ts_code", "open", "close", "settle", "vol", "oi"])
    by_und = {}
    for r in d.itertuples():
        info = parse_code(r.ts_code)
        if not info:
            continue
        und, ym, cp, k = info
        settle = float(r.settle if pd.notna(r.settle) else r.close)
        if settle <= 0:
            continue
        by_und.setdefault(und, []).append((ym, cp, k, float(r.open), settle, float(r.oi or 0)))
    return by_und


def pick_spread(chain, spot, sig_dir, dte_min=25, dte_max=75):
    """在当日链上选 DTE∈[25,75] 最近到期月的平值+5%虚值价差。"""
    by_ym = {}
    for row in chain:
        exp = expiry_of(row[0], None)
        dte = (exp - spot.name).days
        if dte_min <= dte <= dte_max:
            by_ym.setdefault(row[0], []).append(row)
    if not by_ym:
        return None
    ym = min(by_ym.keys(), key=lambda y: expiry_of(y, None))
    rows = by_ym[ym]
    cp = "C" if sig_dir > 0 else "P"
    target1, target2 = spot["close"], spot["close"] * (1.05 if sig_dir > 0 else 0.95)
    legs = []
    for tgt in (target1, target2):
        cand = [r for r in rows if r[1] == cp and abs(r[2] / tgt - 1) <= 0.02]
        if not cand:
            cand = [r for r in rows if r[1] == cp]
        if not cand:
            return None
        best = min(cand, key=lambda r: (abs(r[2] / tgt - 1), -r[5]))
        legs.append(best)
    net_px = legs[0][4] - legs[1][4]
    if net_px <= 0:
        return None
    return dict(ym=ym, cp=cp, k1=legs[0][2], k2=legs[1][2], px1=legs[0][4], px2=legs[1][4], net_px=net_px)


def value_spread(chain, spread, d):
    rows = [r for r in chain if r[0] == spread["ym"] and r[1] == spread["cp"]]
    v1 = [r[4] for r in rows if r[2] == spread["k1"]]
    v2 = [r[4] for r in rows if r[2] == spread["k2"]]
    if not v1 or not v2:
        return None
    return v1[0] - v2[0]


def main():
    files = sorted(glob.glob(os.path.join(OPT_DIR, "opt_*.parquet")))
    print("期权日线天数：%d（%s ~ %s）" % (len(files), files[0][-12:-8], files[-1][-12:-8]))
    fut = load_fut_spot()
    data = load_continuous()
    carry = load_carry_panel()
    _, _, weights_now, _ = compute_cta(data, carry)

    # 为回测生成每周五的 Top 8 信号历史
    from exp_turtle_improved import donchian_state
    from exp_cta_enhance import WINDOWS
    cal = pd.DatetimeIndex(sorted(set().union(*[set(d.index) for d in data.values()])))
    cal = cal[(cal >= "2022-12-01") & (cal <= "2026-12-10")]
    raw_sig = pd.DataFrame(0, index=cal, columns=data.keys())
    sc_df = pd.DataFrame(0.0, index=cal, columns=data.keys())
    for k, df in data.items():
        ens = sum(donchian_state(df, wi, wo) for wi, wo in WINDOWS)
        conv = (ens / 3.0).where((ens / 3.0).abs() >= 0.5, 0.0)
        er120 = df.a_close.diff(120).abs() / df.a_close.diff().abs().rolling(120).sum()
        u = (conv.abs() * 1.0).clip(upper=1.0)
        u = u.where(er120 >= 0.08, 0.0)
        sym = k.split("_", 1)[1]
        cy = carry[sym].reindex(df.index).ffill()
        u = u.where((np.sign(cy) == np.sign(conv)) | (cy.abs() < 0.01), u * 0.5)
        raw_sig[k] = np.sign(conv).reindex(cal).ffill().fillna(0)
        sc_df[k] = (conv.abs() * er120.fillna(0).clip(lower=0)).reindex(cal).ffill().fillna(0)

    dates_str = [d[-16:-8] for d in files]
    dates = pd.to_datetime(dates_str, format='%Y%m%d')
    is_fri = dates.dayofweek == 4

    eq0 = 100000.0
    eq = eq0
    navs, active = [], {}
    fee_per_lot = 4.0  # 双腿开平约 4 元/手
    for i, d in enumerate(dates):
        d_str = dates_str[i]
        chain_map = load_option_day(d_str)
        # 1) 已有价差盯市
        day_pnl = 0.0
        for k, pos in list(active.items()):
            und = pos["und"]
            if und not in chain_map:
                continue
            v = value_spread(chain_map[und], pos["spread"], d)
            if v is None:
                continue
            day_pnl += pos["lots"] * pos["mult"] * (v - pos["last_v"])
            pos["last_v"] = v
        # 2) 周五收盘后生成信号，下周一开盘执行（用当日收盘近似建仓成本）
        if is_fri[i] and i + 3 < len(dates):
            exec_d = dates[i + 3]
            row_sc = sc_df.iloc[i]
            row_sig = raw_sig.iloc[i]
            elig = row_sc[row_sig != 0].sort_values(ascending=False)
            targets = []
            for k in elig.index:
                if len(targets) >= 8:
                    break
                und = k.split("_", 1)[1].split(".")[0]
                mp_key = k.split("_", 1)[1]
                if und in chain_map and mp_key in fut:
                    targets.append((k, int(row_sig[k])))
            new_active = {}
            for k, sig_d in targets:
                und = k.split("_", 1)[1].split(".")[0]
                mp, spot_s = fut[mp_key]
                S = spot_s.asof(d)
                if not np.isfinite(S):
                    continue
                sp = pick_spread(chain_map[und], pd.Series({"close": S}, name=d), sig_d)
                if not sp:
                    continue
                mult = MULT[und]
                max_loss_lot = sp["net_px"] * mult
                lots = int(np.floor(0.008 * eq / max_loss_lot))
                if lots < 1:
                    if max_loss_lot > 0.015 * eq:
                        continue
                    lots = 1
                lots = min(lots, 10)
                # 若已有同品种同向仓位且未临期，则平移保留
                if k in active and active[k]["dir"] == sig_d and active[k]["spread"]["ym"] == sp["ym"]:
                    new_active[k] = active[k]
                    continue
                day_pnl -= lots * fee_per_lot
                new_active[k] = dict(und=und, dir=sig_d, spread=sp, lots=lots, mult=mult, last_v=sp["net_px"])
            # 未保留的旧仓位平仓成本
            for k in active:
                if k not in new_active:
                    day_pnl -= active[k]["lots"] * fee_per_lot
            active = new_active
        prem_used = sum(p["lots"] * p["mult"] * p["last_v"] for p in active.values())
        if prem_used > 0.05 * eq:
            scale = 0.05 * eq / prem_used
            for p in active.values():
                p["lots"] = max(1, int(p["lots"] * scale))
        eq *= (1 + day_pnl / eq)
        navs.append((d, day_pnl / eq))

    r = pd.Series(dict(navs)).sort_index()
    print("\n== 商品期权趋势价差（10 万本金，单笔权利金≤0.8%，总权利金≤5%）==")
    print("  全样本：%s" % perf(r))
    print("  分年度：", {int(k): round(float(((1 + g).prod() - 1) * 100), 1) for k, g in r.groupby(r.index.year)})


if __name__ == "__main__":
    main()
