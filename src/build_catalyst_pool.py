# -*- coding: utf-8 -*-
"""主线观察池（Top5 动量 + 持续催化确认 + 去弱留强影子信号）→ web/catalyst_pool.js

原则：
- 事件日志单一事实源：~/Desktop/量化策略/05_信息收集/catalyst_log.csv
- 不直接改动实盘持仓，只输出影子信号并逐日存档（cache/catalyst_shadow_log.csv），供 4~8 周样本外对比。
"""
import json
import math
import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import CACHE_DIR  # noqa: E402
from theme_map import THEMES  # noqa: E402
import build_sector_strat as B  # noqa: E402

LOG_FP = os.path.join(os.path.expanduser("~/Desktop/量化策略/05_信息收集"), "catalyst_log.csv")
OUT = os.path.join(ROOT, "web", "catalyst_pool.js")
SHADOW_FP = os.path.join(CACHE_DIR, "catalyst_shadow_log.csv")


def load_catalysts():
    if not os.path.exists(LOG_FP):
        return pd.DataFrame(columns=["date", "slot", "category", "title", "summary", "direction", "strength", "themes", "source_name", "source_url"])
    df = pd.read_csv(LOG_FP)
    df["dt"] = pd.to_datetime(df["date"], errors="coerce")
    df["direction"] = pd.to_numeric(df["direction"], errors="coerce").fillna(0).clip(-1, 1)
    df["strength"] = pd.to_numeric(df["strength"], errors="coerce").fillna(1).clip(1, 3)
    return df.dropna(subset=["dt"]).sort_values("dt")


def parse_themes(s):
    if not isinstance(s, str) or not s.strip():
        return []
    parts = [p.strip() for p in s.replace("；", ";").replace(",", ";").replace("，", ";").split(";") if p.strip()]
    return [p for p in parts if p in THEMES]


def theme_catalyst_stats(cats, asof):
    """按 7 日半衰期计算主题催化热度；同时返回近 7 日代表事件。"""
    heat7, heat30, cnt7, pos7, neg7, top_ev = {}, {}, {}, {}, {}, {}
    for t in THEMES:
        heat7[t] = heat30[t] = 0.0
        cnt7[t] = pos7[t] = neg7[t] = 0
        top_ev[t] = []
    if cats.empty:
        return heat7, heat30, cnt7, pos7, neg7, top_ev
    sub = cats[(cats["dt"] <= asof + pd.Timedelta(days=1)) & (cats["dt"] >= asof - pd.Timedelta(days=45))]
    for _, r in sub.iterrows():
        ths = parse_themes(r["themes"])
        if not ths:
            continue
        age = max(0.0, (asof.normalize() - r["dt"].normalize()).days)
        w = float(r["direction"]) * float(r["strength"]) * (0.5 ** (age / 7.0))
        for t in ths:
            heat30[t] += w
            if age <= 7.5:
                heat7[t] += w
                cnt7[t] += 1
                if r["direction"] > 0:
                    pos7[t] += 1
                elif r["direction"] < 0:
                    neg7[t] += 1
                top_ev[t].append(dict(date=r["dt"].strftime("%m-%d"), title=r["title"],
                                      direction=int(r["direction"]), strength=int(r["strength"]),
                                      category=r["category"], url=r.get("source_url", "")))
    for t in THEMES:
        top_ev[t] = sorted(top_ev[t], key=lambda x: (-abs(x["direction"] * x["strength"]), x["date"]), reverse=False)[:5]
    return heat7, heat30, cnt7, pos7, neg7, top_ev


def classify(score, rs20, cat7, crowd_pct):
    if cat7 <= -1.5 and rs20 < 0:
        return "逻辑证伪·去弱预警", "alert"
    if cat7 >= 2 and rs20 > 0 and crowd_pct < 0.85:
        return "催化共振·留强", "ok"
    if cat7 > 0 and rs20 > 0:
        return "温和催化·关注", "ok"
    if cat7 < 0:
        return "负面催化·观察", "warn"
    if score >= 60 and cat7 == 0:
        return "纯价格动量·待催化", "muted"
    if cat7 > 0 and rs20 <= 0:
        return "催化先行·待价格确认", "warn"
    return "中性观察", "muted"


def main():
    cal, ret_t, amt_t, hyb_ret, is_etf, etf_c, sig_t, sig_g, rel_t, rel_g, b_nav = B.load_inputs()
    asof = pd.Timestamp(cal[-1])
    fri = [d for d in pd.Series(cal, index=cal).resample("W-FRI").last().dropna() if d >= pd.Timestamp("2017-01-01")]
    last_fri = fri[-1]

    sig = sig_t.loc[last_fri].dropna().sort_values(ascending=False)
    rs120 = (rel_t / rel_t.shift(120) - 1).loc[last_fri] * 100
    rs20 = (rel_t / rel_t.shift(20) - 1).loc[last_fri] * 100

    crowd_pct = {}
    cp_fp = os.path.join(CACHE_DIR, "new_factors", "untapped_sector_panel.parquet")
    if os.path.exists(cp_fp):
        cp = pd.read_parquet(cp_fp)
        cp["date"] = pd.to_datetime(cp["date"])
        mb = cp.pivot(index="date", columns="theme", values="marg_buy20").reindex(cal).ffill()
        crowd_pct = mb.rank(axis=1, pct=True).loc[last_fri].to_dict()

    cats = load_catalysts()
    heat7, heat30, cnt7, pos7, neg7, top_ev = theme_catalyst_stats(cats, asof)

    pool = []
    valid_sig = [(t, s) for t, s in sig.items() if t in THEMES]
    for rank, (theme, sc) in enumerate(valid_sig[:8], 1):
        c7 = round(float(heat7.get(theme, 0.0)), 2)
        st_txt, st_cls = classify(sc, rs20.get(theme, 0), c7, crowd_pct.get(theme, 0.5))
        pool.append(dict(
            rank=rank, theme=theme, score=round(float(sc), 1),
            rs120=round(float(rs120.get(theme, 0)), 1), rs20=round(float(rs20.get(theme, 0)), 1),
            crowd_pct=round(float(crowd_pct.get(theme, 0)) * 100, 0),
            cat_heat_7d=c7, cat_heat_30d=round(float(heat30.get(theme, 0.0)), 2),
            events_7d=int(cnt7.get(theme, 0)), pos_7d=int(pos7.get(theme, 0)), neg_7d=int(neg7.get(theme, 0)),
            status=st_txt, status_cls=st_cls, top_events=top_ev[theme],
        ))

    cur_theme = sig.index[0]
    cur = pool[0]
    shadow_switch = None
    if cur["rs20"] <= -1.0 or cur["cat_heat_7d"] <= -2.0:
        alt = next((p for p in pool[1:5] if p["cat_heat_7d"] > 0.5 and p["rs20"] > 0 and p["crowd_pct"] < 85), None)
        if alt:
            shadow_switch = dict(from_theme=cur_theme, to_theme=alt["theme"],
                                 reason="原主线20日相对强度转负或遭负面催化，候选主线有正向催化与强度共振")

    today_str = datetime.now().strftime("%Y-%m-%d")
    sh_row = dict(date=today_str, asof=str(asof.date()), price_top1=cur_theme, price_score=cur["score"],
                  cat_heat_7d=cur["cat_heat_7d"], shadow_pick=(shadow_switch["to_theme"] if shadow_switch else cur_theme),
                  switched=int(bool(shadow_switch)))
    if os.path.exists(SHADOW_FP):
        sh = pd.read_csv(SHADOW_FP)
        sh = sh[sh["date"] != today_str]
        sh = pd.concat([sh, pd.DataFrame([sh_row])], ignore_index=True)
    else:
        sh = pd.DataFrame([sh_row])
    sh.to_csv(SHADOW_FP, index=False, encoding="utf-8-sig")

    top5_names = {p["theme"] for p in pool[:5]}
    outside_watch = []
    for rank, (theme, sc) in enumerate(valid_sig, 1):
        if theme in top5_names or abs(heat7.get(theme, 0.0)) < 1.0:
            continue
        c7 = round(float(heat7.get(theme, 0.0)), 2)
        st_txt, st_cls = classify(sc, rs20.get(theme, 0), c7, crowd_pct.get(theme, 0.5))
        outside_watch.append(dict(rank=rank, theme=theme, score=round(float(sc), 1),
                                  rs120=round(float(rs120.get(theme, 0)), 1),
                                  rs20=round(float(rs20.get(theme, 0)), 1),
                                  crowd_pct=round(float(crowd_pct.get(theme, 0)) * 100, 0), cat_heat_7d=c7,
                                  events_7d=int(cnt7.get(theme, 0)), pos_7d=int(pos7.get(theme, 0)), neg_7d=int(neg7.get(theme, 0)),
                                  status=st_txt, status_cls=st_cls, top_events=top_ev[theme]))
    outside_watch.sort(key=lambda x: -abs(x["cat_heat_7d"]))

    payload = dict(
        asof=str(asof.date()), friday=str(last_fri.date()), built_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
        n_events=int(len(cats)), n_events_30d=int((cats["dt"] >= asof - pd.Timedelta(days=30)).sum()) if len(cats) else 0,
        current_theme=cur_theme, current_cat_heat=cur["cat_heat_7d"],
        shadow_pick=sh_row["shadow_pick"], shadow_switch=shadow_switch,
        pool=pool[:5], outside_watch=outside_watch,
        recent_events=[dict(date=r["dt"].strftime("%Y-%m-%d"), slot=r["slot"], category=r["category"],
                            title=r["title"], summary=r["summary"], direction=int(r["direction"]),
                            strength=int(r["strength"]), themes=parse_themes(r["themes"]),
                            source_name=r["source_name"], source_url=r["source_url"])
                       for _, r in cats.sort_values("dt", ascending=False).head(10).iterrows()],
        method="催化热度 = Σ(方向×强度×0.5^(天数/7))；仅作事件与动量热度观察参考，不构成买卖信号。",
    )
    js = "window.WAW = window.WAW || {};\nwindow.WAW.catalyst_pool=%s;" % json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    open(OUT, "w", encoding="utf-8").write(js)
    print("主线观察池 → %s（当前主线 %s，7日催化热度 %.2f，影子信号：%s）" % (
        OUT, cur_theme, cur["cat_heat_7d"], sh_row["shadow_pick"]))
    for p in pool[:5]:
        print("  #%d %-8s 动量%5.1f 20日超额%+5.1f%% 催化7日%+5.2f ｜ %s" % (
            p["rank"], p["theme"], p["score"], p["rs20"], p["cat_heat_7d"], p["status"]))


if __name__ == "__main__":
    main()
