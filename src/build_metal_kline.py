# -*- coding: utf-8 -*-
"""黄金 / 白银长历史 K 线（1971-01 起）→ web/metal_kline.js

- 2006-12-18 起：新浪财经伦敦现货 XAU / XAG 日 K（真实开高低收）。
- 2006-12 以前：与 build_gold.py / build_silver_six.py 完全一致的拼接序列——
  黄金 1975-01 起为本地日度定盘收盘价（gold_brent.csv），1971-01 ~ 1974-12 用世界银行月频；
  白银 2006-12 以前用世界银行月频（按重叠月比例对齐）。早期无日内高低，以平线蜡烛如实呈现，
  不虚构日内影线，并在输出 early_note 中注明口径。
须在 build_gold.py / build_silver_six.py 之后运行（asof 对齐页面周度日期）。
"""
import datetime as dt
import json
import os
import sys

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import APP_DATA  # noqa: E402

WEB_DIR = os.path.join(ROOT, "web")
from fetch_gold_brent import fetch_sina  # noqa: E402

API = ("https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%20_{sym}=/"
       "GlobalFuturesService.getGlobalFuturesDailyKLine?symbol={sym}")
OUT_JS = os.path.join(WEB_DIR, "metal_kline.js")
OUT_CSV = os.path.join(APP_DATA, "metal_ohlc.csv")
START = "1971-01-01"


def _early_gold(end_date):
    """1971-01-01 → 2006-12-15 的日度序列（1975 起仅用真实交易日收盘，更早月频按工作日铺开）。"""
    gb = pd.read_csv(os.path.join(APP_DATA, "gold_brent.csv"), parse_dates=["date"]).set_index("date")["gold"]
    gb = pd.to_numeric(gb, errors="coerce").dropna()
    gb = gb[gb.index <= pd.Timestamp(end_date)]
    wb = pd.read_csv(os.path.join(APP_DATA, "wb_metals_monthly.csv"), parse_dates=["date"]).set_index("date")["gold_wb"].dropna()
    first_m = gb.index[0].replace(day=1)
    scale = float(gb.iloc[0]) / float(wb.asof(first_m))
    pre_m = wb[(wb.index < first_m) & (wb.index >= START)] * scale
    m_days = pd.bdate_range(START, first_m - pd.Timedelta(days=1))
    s = pd.concat([pre_m.reindex(m_days, method="ffill").dropna(), gb])
    out = []
    prev = None
    for d, v in s.items():
        v = round(float(v), 3)
        if prev is None or d < first_m:
            out.append((d.strftime("%Y-%m-%d"), v, v, v, v))
        else:
            out.append((d.strftime("%Y-%m-%d"), prev, round(max(prev, v), 3), round(min(prev, v), 3), v))
        prev = v
    return out


def _early_silver(end_date):
    """1971-01-01 → 2006-12-15 的白银月频定盘价（按 build_silver_six.py 重叠月比例对齐）。"""
    wb = pd.read_csv(os.path.join(APP_DATA, "wb_metals_monthly.csv"), parse_dates=["date"]).set_index("date")["silver_wb"].dropna()
    sv = pd.read_csv(os.path.join(APP_DATA, "silver_daily.csv"), parse_dates=["date"]).set_index("date")["close"].dropna()
    first_m = sv.index[0].replace(day=1)
    scale = float(sv.iloc[0]) / float(wb.asof(first_m))
    s = wb[(wb.index < first_m) & (wb.index >= START)] * scale
    days = pd.bdate_range(START, end_date)
    s = s.reindex(days, method="ffill").dropna()
    return [(d.strftime("%Y-%m-%d"), round(float(v), 4), round(float(v), 4), round(float(v), 4), round(float(v), 4))
            for d, v in s.items()]


def main():
    today = dt.datetime.now().strftime("%Y-%m-%d")
    payload, csv_rows = {}, []
    for sym, key in (("XAU", "gold"), ("XAG", "silver")):
        try:
            rows = fetch_sina(API.format(sym=sym))
            recent = []
            for r in rows:
                if not r.get("date") or r["date"] >= today:
                    continue
                o, h, l, c = (float(r[k]) for k in ("open", "high", "low", "close"))
                if min(o, h, l, c) <= 0:
                    continue
                h, l = max(h, o, c), min(l, o, c)
                recent.append((r["date"], round(o, 3), round(h, 3), round(l, 3), round(c, 3)))
            cut = recent[0][0] if recent else "2006-12-18"
            end_early = (pd.Timestamp(cut) - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
            early = _early_gold(end_early) if key == "gold" else _early_silver(end_early)
            bars = early + recent
            payload[key] = {
                "dates": [b[0] for b in bars],
                "open": [b[1] for b in bars],
                "high": [b[2] for b in bars],
                "low": [b[3] for b in bars],
                "close": [b[4] for b in bars],
                "early_cut": cut,
                "early_note": "2006-12 以前为定盘价拼接（无日内高低）",
            }
            for b in bars:
                csv_rows.append({"date": b[0], "symbol": sym, "open": b[1], "high": b[2], "low": b[3], "close": b[4]})
            print("%s K线：%d 根（%s → %s，其中 2006 前拼接 %d 根）" % (key, len(bars), bars[0][0], bars[-1][0], len(early)))
        except Exception as e:  # noqa: BLE001
            print("[warn] %s K线拉取失败：%s" % (sym, str(e)[:80]))
    if not payload:
        return
    if os.path.exists(OUT_JS):
        try:
            old = json.loads(open(OUT_JS, encoding="utf-8").read().split("=", 2)[2].rstrip().rstrip(";"))
            for k in ("gold", "silver"):
                if k not in payload and k in old:
                    payload[k] = old[k]
        except Exception:
            pass
    if csv_rows:
        pd.DataFrame(csv_rows).to_csv(OUT_CSV, index=False)
    js = ("window.WAW = window.WAW || {};\nwindow.WAW.metal_kline = " +
          json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";")
    with open(OUT_JS, "w", encoding="utf-8") as f:
        f.write(js)
    print("→ %s（%.0f KB）" % (OUT_JS, len(js) / 1024))


if __name__ == "__main__":
    main()
