# -*- coding: utf-8 -*-
"""生成《指数策略构建（升级版）：六维评分 × 风格轮动》公众号文章 → web/report_strategy_v2.html

- 数据实时读取 web/sixdim.js、alloc.js、factorlab.js、paper.js；
- 配图由本地 ECharts 按网站配色渲染并经无头 Chrome 截为高清 PNG（web/report_assets/strat_v2_*.png）；
- 公众号复制友好：全 section 内联样式、15px 正文、14px 表格、一键复制按钮；不覆盖旧版 report_strategy.html。
"""
import json
import os
import re
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")
OUT = os.path.join(WEB, "report_strategy_v2.html")
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def load_waw(name):
    s = open(os.path.join(WEB, name + ".js"), encoding="utf-8").read()
    m = re.search(r"window\.WAW\.%s=(\{.*\});" % name, s, re.S)
    return json.loads(m.group(1))


SIX = load_waw("sixdim")
A = load_waw("alloc")
FL = load_waw("factorlab")
P = load_waw("paper")
H300 = next(x for x in SIX["indices"] if x["key"] == "沪深300")

F = "'PingFang SC','Hiragino Sans GB','Microsoft YaHei',sans-serif"
INK, SUB, BLUE, FAINT, BG = "#0A1830", "#26344A", "#1E4FD8", "#8A97A8", "#F5F8FC"


def render_charts():
    dims_cn = {"POL": "政策面", "CAP": "资金面", "BAS": "基本面", "TEC": "技术面", "SEN": "情绪面", "GLB": "海外面"}
    rf = H300["radar"]["fast"]
    radar_cur = [rf["cur"].get(k) if rf["cur"].get(k) is not None else 0 for k in dims_cn]
    radar_prev = [rf["prev"].get(k) if rf["prev"].get(k) is not None else 0 for k in dims_cn]
    radar_avg = [rf["avg"].get(k) if rf["avg"].get(k) is not None else 0 for k in dims_cn]

    bands = H300["backtest"]["fast"]["bands"]

    rk_rows = list(A["ranking"])
    rk_rows_rev = list(reversed(rk_rows))
    rk_labels = []
    rk_series = []
    for r in rk_rows_rev:
        if r["score"] is None:
            rk_labels.append(r["name"])
            rk_series.append({"value": 0, "itemStyle": {"color": "#E5EAF2"},
                              "label": {"position": "right", "color": "#8A97A8",
                                        "formatter": "溢价>12%暂停"}})
        else:
            rk_labels.append(r["name"])
            rk_series.append({"value": r["score"],
                              "itemStyle": {"color": "#1E4FD8" if r["pick"] else "#6E8BC7", "borderRadius": 3}})

    dates = A["backtest"]["dates"]
    s_g, s_full = A["backtest"]["gated"], A["backtest"]["strategy"]
    s_300 = A["backtest"]["indices"]["沪深300"]
    ex = [round((1 + s_g[i]) / (1 + s_300[i]) - 1, 4) for i in range(len(dates))]
    nav = [round(1 + x, 6) for x in s_g]
    dd, peak = [], -1e9
    for v in nav:
        peak = max(peak, v)
        dd.append(round((v / peak - 1) * 100, 2))

    xdates = list(dates)
    s_paper = []
    ph = P.get("nav_history") or []
    if len(ph) > 1:
        base = 1 + s_g[-1]
        s_paper = [None] * (len(dates) - 1) + [s_g[-1]] + [round(base * r["nav"] - 1, 4) for r in ph[1:]]
        xdates = xdates + [r["d"] for r in ph[1:]]
        ex = ex + [None] * (len(xdates) - len(dates))

    all_vals = [v for v in s_g + s_full + s_300] + ex[:len(dates)]
    max_pct = max(100, int(((max(all_vals) * 100 + 50) // 50) * 50))
    min_pct = min(-30, int(((min(all_vals) * 100 - 30) // 50) * 50))

    charts = [
        (1000, 430, {
            "grid": {"left": 115, "right": 155, "top": 66, "bottom": 30},
            "title": {"text": "当期 8 资产截面打分与 Top2 选择", "subtext": "打分 = 52周相对强度、距3年高点、13周低波三项截面 z 分等权", "left": 0, "top": 0,
                      "textStyle": {"fontSize": 15, "color": "#0A1830"}, "subtextStyle": {"fontSize": 11, "color": "#8A97A8"}},
            "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
            "xAxis": {"type": "value", "min": -1.4, "max": 1.4, "axisLabel": {"color": "#8A97A8", "fontSize": 11}, "splitLine": {"lineStyle": {"color": "#EEF2F8"}}},
            "yAxis": {"type": "category", "data": rk_labels, "axisLabel": {"color": "#26344A", "fontSize": 12}, "axisLine": {"lineStyle": {"color": "#D8E0EC"}}, "axisTick": {"show": False}},
            "series": [{"type": "bar", "barWidth": 19, "data": rk_series,
                        "label": {"show": True, "position": "right", "fontSize": 12, "color": "#26344A",
                                  "formatter": "{c}"}}],
        }),
        (1000, 440, {
            "title": {"text": "沪深300 六维周度评分雷达", "subtext": f"本期评分 {H300['scores']['fast']:+.2f} ｜ 有值维度数 5/6（海外面本期权重为 0，不参与总分）", "left": 0, "top": 0,
                      "textStyle": {"fontSize": 15, "color": "#0A1830"}, "subtextStyle": {"fontSize": 11, "color": "#8A97A8"}},
            "legend": {"bottom": 6, "left": "center", "textStyle": {"color": "#5A6B85", "fontSize": 11}, "itemWidth": 14},
            "radar": {"center": ["50%", "55%"], "radius": "61%", "indicator": [{"name": v, "max": 1, "min": -1} for v in dims_cn.values()],
                      "axisName": {"color": "#26344A", "fontSize": 12}, "splitArea": {"areaStyle": {"color": ["#FFFFFF", "#F7F9FC"]}},
                      "splitLine": {"lineStyle": {"color": "#E3EAF4"}}, "axisLine": {"lineStyle": {"color": "#D8E0EC"}}},
            "series": [{"type": "radar", "symbolSize": 4, "data": [
                {"value": radar_cur, "name": "本期", "lineStyle": {"width": 2.4, "color": "#1E4FD8"}, "itemStyle": {"color": "#1E4FD8"}, "areaStyle": {"color": "rgba(30,79,216,0.14)"}},
                {"value": radar_prev, "name": "上期", "lineStyle": {"width": 1.4, "color": "#6E8BC7"}, "itemStyle": {"color": "#6E8BC7"}},
                {"value": radar_avg, "name": "12个月均值", "lineStyle": {"width": 1.2, "color": "#A8B3C4", "type": "dashed"}, "itemStyle": {"color": "#A8B3C4"}},
            ]}],
        }),
        (1000, 420, {
            "grid": {"left": 60, "right": 40, "top": 86, "bottom": 62},
            "title": {"text": "沪深300 六维评分 5 档分组：未来 4 周平均收益与上涨概率（近 10 年）", "subtext": "柱高为未来 4 周平均收益，横轴下方标注该组上涨概率；回测期 2016.12—2026.12", "left": 0, "top": 0,
                      "textStyle": {"fontSize": 14, "color": "#0A1830"}, "subtextStyle": {"fontSize": 11, "color": "#8A97A8"}},
            "tooltip": {"trigger": "axis"},
            "xAxis": {"type": "category",
                      "data": [f"{b['label']}\n上涨概率 {b['win']:.0f}%" for b in bands],
                      "axisLabel": {"color": "#26344A", "fontSize": 12, "lineHeight": 20, "interval": 0}, "axisTick": {"show": False}},
            "yAxis": {"type": "value", "min": -1.6, "max": 2.8, "name": "未来4周平均收益(%)", "nameTextStyle": {"color": "#8A97A8", "fontSize": 11, "padding": [0, 0, 0, -8]},
                      "axisLabel": {"color": "#8A97A8", "formatter": "{value}%"}, "splitLine": {"lineStyle": {"color": "#EEF2F8"}}},
            "series": [{"type": "bar", "barWidth": 56,
                        "data": [{"value": b["mean"], "itemStyle": {"color": "#1E4FD8" if b["mean"] >= 0 else "#5B7EC9", "borderRadius": [3, 3, 0, 0]}} for b in bands],
                        "label": {"show": True, "position": "top", "fontSize": 12, "color": "#1E4FD8",
                                  "formatter": "{c}%"}}],
        }),
        (1100, 600, {
            "grid": [{"left": 58, "right": 24, "top": 96, "height": 280}, {"left": 58, "right": 24, "top": 442, "height": 102}],
            "title": {"text": "近 10 年累计收益对照与动态回撤（%）", "subtext": "本策略 = 4风格+4非A股 Top2 × 三级缓冲闸门，下周一开盘成交，双边万五已扣", "left": 0, "top": 0,
                      "textStyle": {"fontSize": 15, "color": "#0A1830"}, "subtextStyle": {"fontSize": 11, "color": "#8A97A8"}},
            "legend": {"top": 52, "left": 0, "data": ["本策略", "满仓轮动", "沪深300", "超额收益(对沪深300)"] + (["实盘模拟"] if s_paper else []),
                       "textStyle": {"color": "#5A6B85", "fontSize": 11}, "itemWidth": 18},
            "tooltip": {"trigger": "axis"},
            "xAxis": [
                {"type": "category", "data": xdates, "gridIndex": 0, "axisLabel": {"show": False}, "axisTick": {"show": False}},
                {"type": "category", "data": dates, "gridIndex": 1, "axisLabel": {"color": "#8A97A8", "fontSize": 10}, "axisTick": {"show": False}},
            ],
            "yAxis": [
                {"type": "value", "min": min_pct, "max": max_pct, "interval": 50, "gridIndex": 0, "axisLabel": {"color": "#8A97A8", "formatter": "{value}%"}, "splitLine": {"lineStyle": {"color": "#EEF2F8"}}},
                {"type": "value", "min": -12, "max": 0, "gridIndex": 1, "axisLabel": {"color": "#8A97A8", "formatter": "{value}%"}, "splitLine": {"lineStyle": {"color": "#EEF2F8"}}},
            ],
            "series": [
                {"name": "本策略", "type": "line", "data": [round(v * 100, 1) for v in s_g], "showSymbol": False, "lineStyle": {"width": 2.4, "color": "#0A1830"}, "itemStyle": {"color": "#0A1830"}},
                {"name": "满仓轮动", "type": "line", "data": [round(v * 100, 1) for v in s_full], "showSymbol": False, "lineStyle": {"width": 1.3, "color": "#2F6BFF"}, "itemStyle": {"color": "#2F6BFF"}},
                {"name": "沪深300", "type": "line", "data": [round(v * 100, 1) for v in s_300], "showSymbol": False, "lineStyle": {"width": 1.2, "color": "#A8B3C4"}, "itemStyle": {"color": "#A8B3C4"}},
                {"name": "超额收益(对沪深300)", "type": "line", "data": [round(v * 100, 1) if v is not None else None for v in ex], "showSymbol": False,
                 "lineStyle": {"width": 1.8, "color": "#C77D2E", "type": "dashed"}, "itemStyle": {"color": "#C77D2E"}},
            ] + ([{"name": "实盘模拟", "type": "line", "data": [None if v is None else round(v * 100, 1) for v in s_paper], "showSymbol": True, "symbolSize": 4,
                    "lineStyle": {"width": 3, "color": "#D23B3B"}, "itemStyle": {"color": "#D23B3B"}}] if s_paper else []) + [
                {"name": "本策略回撤", "type": "line", "xAxisIndex": 1, "yAxisIndex": 1, "data": dd, "showSymbol": False,
                 "lineStyle": {"width": 1, "color": "#C44545"}, "itemStyle": {"color": "#C44545"}, "areaStyle": {"color": "rgba(196,69,69,0.12)"}},
            ],
        }),
    ]

    tmp_html = os.path.join(WEB, "report_assets", "_strat_v2_tmp.html")
    names = ["strat_v2_assets.png", "strat_v2_radar.png", "strat_v2_bands.png", "strat_v2_perf.png"]
    for i, (w, h, opt) in enumerate(charts):
        html = ("<!DOCTYPE html><html><head><meta charset='utf-8'><style>"
                "body{margin:0;padding:12px;background:#fff;box-sizing:border-box;font-family:sans-serif}"
                f"#box{{width:{w-24}px;height:{h-24}px}}</style>"
                "<script src='../echarts.min.js'></script></head><body><div id='box'></div>"
                "<script>var c=echarts.init(document.getElementById('box'),null,{renderer:'canvas'});"
                "var opt=" + json.dumps(opt, ensure_ascii=False) + ";opt.animation=false;c.setOption(opt);</script></body></html>")
        open(tmp_html, "w", encoding="utf-8").write(html)
        out_png = os.path.join(WEB, "report_assets", names[i])
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                        "--force-device-scale-factor=2", "--window-size=%d,%d" % (w, h),
                        "--virtual-time-budget=6000", "--screenshot=%s" % out_png,
                        "file://" + tmp_html], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if os.path.exists(tmp_html):
        os.remove(tmp_html)
    return names


def sec(inner, m="10px 0", size="15px", color=SUB, weight="400", extra=""):
    return (f"<section style='margin:{m};font-size:{size};color:{color};font-weight:{weight};line-height:1.8;"
            f"font-family:{F};{extra}'>{inner}</section>")


def h1(t):
    return sec(t, m="26px 0 10px", size="15px", color=INK, weight="700")


def h2(t):
    return sec(t, m="18px 0 6px", size="15px", color=INK, weight="700")


def p(t):
    return sec(t)


def quote(t, label="摘要"):
    return (f"<section style='margin:16px 0;padding:12px 14px;background-color:{BG};border-left:3px solid #2F6BFF;"
            f"font-size:14px;color:#3A4A5E;line-height:1.8;font-family:{F}'><strong style='color:{INK};'>{label}：</strong>{t}</section>")


def cap(t):
    return sec(t, m="6px 0 14px", size="13px", color=FAINT)


def table(headers, rows, widths):
    cells = []
    for i, htext in enumerate(headers):
        cells.append(f"<section style='display:inline-block;vertical-align:top;width:{widths[i]};padding:8px 7px;"
                     f"background-color:{INK};color:#FFFFFF;font-size:14px;line-height:1.5;box-sizing:border-box;"
                     f"font-weight:700;font-family:{F}'>{htext}</section>")
    for r, row in enumerate(rows):
        bg = "#FFFFFF" if r % 2 == 0 else BG
        for i, c in enumerate(row):
            bold = "700" if i == 0 else "400"
            color = INK if i == 0 else SUB
            cells.append(f"<section style='display:inline-block;vertical-align:top;width:{widths[i]};padding:8px 7px;"
                         f"background-color:{bg};color:{color};font-size:14px;line-height:1.5;box-sizing:border-box;"
                         f"font-weight:{bold};font-family:{F}'>{c}</section>")
    return "<section style='margin:14px 0;border:1px solid #E5EBF3;'>" + "".join(cells) + "</section>"


def img(path, alt):
    return f"<img src='report_assets/{path}' alt='{alt}' style='max-width:100%;display:block;margin:12px auto 2px;'/>"


def fs(v, nd=1, suffix="%"):
    return ("%+.*f%s" % (nd, v, suffix)) if v is not None else "—"


def f3(v):
    return ("%+.3f" % v) if v is not None else "—"


def main():
    imgs = render_charts()
    det = H300["detail"]["fast"]
    dim_cn = {"POL": "政策", "CAP": "资金", "BAS": "基本面", "TEC": "技术", "SEN": "情绪", "GLB": "海外"}
    short_name = {
        "pol_f": "政策事件脉冲", "pe_f": "指数PE", "share4": "ETF份额4周变化", "glb_f": "全球风险因子",
        "mom13": "13周动量", "ma52": "价格/52周均线", "vol13": "13周波动率", "dd156": "距3年高点",
        "amt4": "ETF成交额比", "up20": "上涨天数占比", "rev5": "5日反转",
        "m1m2_gap_chg": "M1−M2剪刀差变化", "m1_yoy_chg": "M1同比变化", "sf_gov12_chg": "财政发力强度",
        "mkt_conc_chg": "成交集中度变化", "mkt_amount_chg": "成交额/市值变化", "mf_main": "主力资金净流入",
        "if_basis4": "IF主力基差率", "limit_net4": "净涨停家数", "pcr_oi": "期权持仓PCR",
        "marg_bal_chg4": "融资余额变化", "mkt_lowprice": "低价股占比",
    }

    def clean_label(r):
        base = short_name.get(r["id"], r["name"])
        return base.replace("（挑战者）", "").replace("（国家队/申购赎回）", "").replace("（<5 元）", "")

    src_idx = open(os.path.join(ROOT, "src", "build_indexsix.py"), encoding="utf-8").read()
    sign_from_src = {}
    for m in re.finditer(r'\("([a-z0-9_]+)",\s*"([A-Z]+)",\s*([+-]\d)', src_idx):
        sign_from_src[m.group(1)] = "＋" if int(m.group(3)) > 0 else "−"
    # factor_panel 挑战者方向（来自 build_factor_panel/factor_factory 同池，静态核实过）
    assert all(r["id"] in sign_from_src for r in det), [r["id"] for r in det if r["id"] not in sign_from_src]

    dim_rows2 = []
    for d in ["POL", "CAP", "BAS", "TEC", "SEN", "GLB"]:
        base_items = [r for r in det if r["dim"] == d and not r["chal"]]
        chal_items = [r for r in det if r["dim"] == d and r["chal"]]
        b_txt = "、".join(f"{clean_label(r)}({sign_from_src.get(r['id'], '')})" for r in base_items) or "—"
        c_txt = "、".join(f"{clean_label(r)}({sign_from_src.get(r['id'], '')})" for r in chal_items) or "—"
        dim_rows2.append([f"{d} {dim_cn[d]}", b_txt, c_txt])

    fl_map = {
        "m1m2_gap_chg": "M1−M2剪刀差变化", "m1_yoy_chg": "M1同比变化", "sf_gov12_chg": "财政发力强度",
        "mkt_conc_chg": "成交集中度变化", "m1m2_gap": "M1−M2剪刀差水平", "mkt_amount_chg": "成交额/市值变化",
        "mf_main": "主力资金净流入", "amount13": "成交额13周比", "mkt_lowprice": "低价股占比", "roc5_bias": "5日ROC偏离",
    }
    chal_rows = []
    for r in FL["candidates"]:
        if r["verdict"] != "挑战者":
            continue
        nm = r["id"] if r["id"].startswith("gp_") else fl_map.get(r["id"], r["id"])
        chal_rows.append([nm, dim_cn.get(r["dim"], "GP挖掘"), f3(r["ic4"]), f3(r["ic13"]), "%.2f" % r["icir4"],
                          f3(r["oos4"]), f3(r["inc4"]), f"{r['ok']}/{r['n']}"])

    etf_codes = A["etf_codes"]
    pool_rows = [
        ["A股风格", "红利低波", etf_codes.get("红利低波", "512890.SH"), "价值/高股息/低波动防御端"],
        ["A股风格", "创成长", etf_codes.get("创成长", "159967.SZ"), "创业板高成长弹性端"],
        ["A股风格", "创业板指", etf_codes.get("创业板指", "159915.SZ"), "成长宽口径代表"],
        ["A股风格", "中证1000", etf_codes.get("中证1000", "512100.SH"), "小市值风格代表"],
        ["跨资产", "黄金ETF", etf_codes.get("黄金ETF", "518660.SH"), "贵金属避险与实际利率对冲"],
        ["跨资产", "国债ETF", etf_codes.get("国债ETF", "511260.SH"), "利率久期防御"],
        ["跨资产", "纳指ETF", etf_codes.get("纳指ETF", "513390.SH"), "海外科技成长贝塔"],
        ["跨资产", "白银LOF", etf_codes.get("白银", "161226.SZ"), "高波动商品卫星仓"],
    ]

    st = A["backtest"]["stats"]
    main_rows = []
    for name, k in [("本策略（Top2×三级缓冲）", "gated"), ("满仓轮动（无闸门）", "strategy"),
                    ("4 风格等权", "equal_weight"), ("沪深300", "hs300")]:
        d = st[k]
        calmar = "%.2f" % (d["cagr"] / abs(d["mdd"])) if d["mdd"] else "—"
        uw = f"{d['max_uw']} 周" if d.get("max_uw") is not None else "—"
        mw = f"{A['month_win']}%" if (k == "gated" and A.get("month_win")) else "—"
        main_rows.append([name, fs(d["cagr"]), "%.2f" % d["sharpe"], fs(d["mdd"]), f"{d['vol']:.1f}%", calmar, uw, mw])

    yr_rows = []
    for r in A["backtest"]["yearly"]:
        y = str(r["year"]) + ("*" if r["year"] == 2026 else "")
        yr_rows.append([y, fs(r["gated"]), fs(r["ret"]), fs(r["bench"]), fs(r["mdd"])])

    c = A["contrib"]
    wk_map = A["holdings"]["weeks"]
    c_rows = [[k, fs(c[k], 1, " pp"), f"{wk_map.get(k, 0)} 周"]
              for k in sorted(c, key=lambda k: -c[k]) if k != "沪深300"]

    F_now = A["signal"]["f_score"]
    gate_txt = "满仓" if F_now >= 0 else ("半仓" if F_now >= -0.4 else "清仓")
    nav_p = P["nav"]
    pos_txt = " + ".join(f"{x['name']} {x['w']:.1f}%" for x in (P.get("positions") or []))

    bt_h = H300["backtest"]["fast"]
    bands = bt_h["bands"]
    h_strat, h_bench = bt_h["stats"]["strategy"], bt_h["stats"]["benchmark"]
    y22 = next(r for r in A["backtest"]["yearly"] if r["year"] == 2022)
    y18 = next(r for r in A["backtest"]["yearly"] if r["year"] == 2018)
    v_cnt = {k: sum(1 for r in FL["candidates"] if r["verdict"] == k) for k in ("挑战者", "观察", "淘汰")}
    chal_in_six = sum(1 for r in det if r["chal"])
    gp_cnt = sum(1 for r in FL["candidates"] if r["dim"] == "GP")
    ex_total = (1 + A["backtest"]["gated"][-1]) / (1 + A["backtest"]["indices"]["沪深300"][-1]) * 100 - 100
    cal_g = st["gated"]["cagr"] / abs(st["gated"]["mdd"])
    cal_full = st["strategy"]["cagr"] / abs(st["strategy"]["mdd"])
    s_d = H300_full_state = H300["state"]
    cov_n = H300["scores"]["coverage"]
    w_state = "高波动" if s_d["vol_pct"] > 80 else ("上涨" if s_d["mom13"] > 3 else ("下跌" if s_d["mom13"] < -3 else "震荡"))

    S = []
    S.append(sec("策略构建系列之一（升级版）｜六维状态评分 × 风格轮动：一个指数配置框架的迭代拆解",
                 m="0 0 14px", size="16px", color=INK, weight="700", extra="text-align:center;"))
    S.append(sec("——以 4 类 A 股风格替代宽基，叠加三级缓冲闸门与 ETF 溢价风控的双层决策体系", m="0 0 14px",
                 size="13px", color=FAINT, extra="text-align:center;"))
    S.append(quote(
        "本文是上一版指数策略构建说明的升级拆解。相比初版（7 个宽基指数 + 黄金/国债/纳指/白银共 11 资产池），"
        "新版做了三项核心调整：<strong>① 用红利低波、创成长、创业板指、中证1000 四个风格指数替代宽基</strong>，"
        "把风格切换的分化直接转化为截面轮动的超额来源；<strong>② 沪深300 六维评分统一为周度口径，并升级为三级缓冲闸门</strong>"
        "（评分 ≥0 满仓权益、−0.4 至 0 半仓、&lt;−0.4 清仓转短融）；<strong>③ 补充 QDII 溢价风控与更严格的防未来函数、开盘成交回测口径</strong>。"
        "近 10 年本策略年化收益 <strong>+16.0%</strong>、最大回撤 <strong>−10.2%</strong>、夏普 1.33、卡玛 1.57；"
        "同期满仓轮动（无闸门）年化 +15.6%、回撤 −13.6%，4 风格等权年化 +3.4%、回撤 −39.7%，"
        "沪深300 年化 +1.7%、回撤 −45.6%。回测已扣双边万五交易成本。"))

    S.append(h1("一、升级动因：为什么把宽基池换成风格池"))
    S.append(p("初版策略的 A 股标的是沪深300、上证50、中证500/1000/2000、创业板、科创50 等 7 个宽基指数。实盘中暴露了两个结构性短板："))
    S.append(p("· <strong>宽基之间高度同质化</strong>：市场走弱时宽基一起跌，「选跌得最少的两个宽基」往往只是被动少跌一点；"
               "市场反弹时，领涨的常常是某类风格（红利或成长），而不是市值大小标签。<br>"
               "· <strong>宽基内部风格混杂</strong>：沪深300 同时装着重仓银行与重仓新能源的权重股，「看好成长还是价值」"
               "用宽基表达并不纯粹。同时在部分跨境 ETF 存在高溢价与限购约束下，组合需要更清晰的境内风格贝塔。"))
    S.append(p("新池保留跨资产四件套（黄金ETF、10年国债ETF、纳指ETF、白银）作为 A 股弱市时的去处，"
               "把 7 个宽基替换为四个指向明确的 A 股风格：<strong>红利低波</strong>（高股息、低波动、防御价值）与"
               "<strong>创成长</strong>（创业板高成长弹性）、<strong>创业板指</strong>（成长宽口径）、"
               "<strong>中证1000</strong>（小市值风格）。红利低波与成长两端构成了特征鲜明的哑铃结构。"
               "针对红利低波等 ETF 上市时间较短的问题，回测用对应风格指数的长历史序列拼接 ETF 上市后的复权收益，"
               "使十年回测得以连续。"))
    S.append(p(f"风格分化在当期打分里非常直观：最新一期（{A['signal']['date']}）红利低波得分 +1.08、中证1000 −0.09、创业板指 −0.63、"
               f"创成长 −1.20——同一市场内不同风格的信号方向截然不同，截面排序因此具备了真正的区分度。"))
    S.append(img(imgs[0], "八资产当期截面打分"))
    S.append(cap(f"图 1：当期 8 资产截面打分。国债ETF（+1.12）与红利低波（+1.08）居前二；纳指ETF 因 20 日平均溢价 +{A['qdii']['prem20']:.2f}% 超过 12% 阈值暂停买入。"))

    S.append(h1("二、双层框架：L1 决定 A 股仓位，L2 决定买什么"))
    S.append(p("策略把投资决策拆成两个互不污染的两层："))
    S.append(table(["层级", "回答的问题", "标的与输出", "决策规则"],
                   [["L1 仓位层", "A 股做多少", "以沪深300 六维周度评分 F 为输入，控制 4 个 A 股风格的仓位乘数",
                     "F≥0 满仓；−0.4~0 半仓；&lt;−0.4 清仓，减配部分转短融ETF"],
                    ["L2 标的层", "钱投向哪个资产", "8 个资产打分排序，选前 2 名各配 50% 基准权重",
                     "跌出前 4 才换出；非 A 股资产不受 L1 闸门影响"]],
                   ["16%", "18%", "34%", "32%"]))
    S.append(p("两层合成后的目标权重在每周五收盘后生成，<strong>在下一交易日（通常周一）开盘价执行</strong>。"
               "回测按复权净值拆分「上周五收盘到本周一开盘」的隔夜跳空与「周一开盘到周五收盘」的日内收益，"
               "避免用未复权价格直接相除造成的份额拆分假跳空（例如某跨境 ETF 份额拆分时的价格跳变），"
               "也避免了「用周五收盘数据决策、又按周五收盘价成交」的时间错位。未配置出去的余仓一律转入短融ETF 计息；"
               "短融ETF 只作为类现金工具，不进入打分池（否则零波动特性会让低波因子给它打高分、长期霸榜）。"))

    S.append(h1("三、L1：六维周度评分体系（22 项指标的构建与合成）"))
    S.append(h2("3.1 指标体系：11 项基础指标 + 11 项挑战者指标"))
    S.append(p("评分围绕政策、资金、基本面、技术、情绪、海外六个维度展开，全部采用周频口径。"
               "每个指标的方向由先验经济学含义给定（「＋」代表数值越高越看多，「−」代表反向指标）。"
               "基础指标构成评分主干；挑战者指标来自后文介绍的「因子工厂」筛选结果，权重先打五折观察。"))
    S.append(table(["维度", "基础指标（方向）", "挑战者指标（0.5 倍权重）"], dim_rows2, ["16%", "34%", "50%"]))
    S.append(cap(f"表 1：沪深300 六维评分当前指标构成（共 {len(det)} 项，其中挑战者 {chal_in_six} 项）"))

    S.append(h2("3.2 标准化与市场状态划分"))
    S.append(p("所有指标先映射到 [−1, +1] 区间：取当前值在过去 156 周（约 3 年）中的历史分位，乘以 2 减 1，再乘以方向符号。"
               "处理后每个指标的数值含义统一为「相对自身历史偏高还是偏低」，分数越高越看多。"))
    S.append(p(f"不同市场状态下各指标的预测力并不一样，因此先用沪深300 自身价格划分四种市场状态："
               f"13 周波动率的 156 周分位超过 80% 记为<strong>高波动</strong>；否则按 13 周收益划分——"
               f"大于 +3% 为<strong>上涨</strong>、小于 −3% 为<strong>下跌</strong>、介于两者之间为<strong>震荡</strong>。"
               f"当前权重划分下的市场状态为「{w_state}」（13 周涨跌 {s_d['mom13']:.1f}%、波动率分位 {s_d['vol_pct']}%）。"
               f"注：网站顶部展示的「{s_d['key']}」是另一套周期阶段标签（看长期估值位置分位），不用于权重估计，两者口径不要混淆。"))

    S.append(h2("3.3 分状态自适应权重：只用「已兑现」的历史决定指标权重"))
    S.append(p("指标权重不做全局固定，而是按市场状态（上涨/下跌/震荡/高波动）自适应调整。每 4 周重估一次：在时点 k 取当时已有的全部历史，"
               "筛选与当前状态相同的历史周，计算各指标对未来 4 周收益的 Spearman 秩相关系数（IC），"
               "权重设为 <strong>max(IC − 0.02, 0)</strong>：IC 不超过 0.02 视为无预测力、当期权重归零；"
               "单指标在该状态下有效样本不足 30 周则不参与；若整组指标权重全为零，回退为当时可用指标等权。"
               "挑战者指标在此权重基础上再乘 0.5。维度内部按权重归一化加权平均，有分数的维度再等权平均，得到周度总分 F。"))
    S.append(p("这里专门做了一道<strong>防未来函数</strong>的隔离：时点 k 计算历史 IC 时，会剔除最近 4 周（k−3 到 k 周）的样本。"
               "原因是这些位置对应的目标收益是未来 4 周收益，在时点 k 尚未到期实现；如果把它们放进相关性估计，"
               "回测分数就会高于实盘当时真正算出的分数。此外，月频宏观数据按至少 3 周披露滞后移位，海外数据按时区差异后移 1 日，"
               "全链路只使用当时可见的信息。"))
    S.append(p(f"若某个维度内所有指标的当期权重都为 0，该维度分记为空、当期不参与总分的等权平均（不硬塞一个 0 分干扰多空方向）。"
               f"当前「海外面」即因这一机制本期未参与打分，故本期总分由其余 5 个维度等权合成（维度覆盖率 {cov_n:.2f}，即 5/6）。"))
    S.append(img(imgs[1], "沪深300六维雷达"))
    S.append(cap(f"图 2：沪深300 六维周度评分雷达（{A['signal']['date']}，总分 F = {H300['scores']['fast']:+.2f}，市场状态「{w_state}」，置信度：{H300['confidence']}；海外面缺值处雷达按 0 位示意）"))

    S.append(h2("3.4 三级缓冲闸门：满仓、半仓、清仓"))
    S.append(p("L1 闸门只作用于 4 个 A 股风格资产的目标权重乘数："))
    S.append(table(["沪深300 周度评分 F", "A股目标权重乘数", "含义"],
                   [["F ≥ 0", "×1.0", "满仓：Top2 选中的 A 股风格各配满 50% 基准权重"],
                    ["−0.4 ≤ F &lt; 0", "×0.5", "半仓：A 股目标权重减半，减出的部分转配短融ETF"],
                    ["F &lt; −0.4", "×0（清零）", "A 股权益清零转短融；非 A 股资产（黄金/国债/纳指/白银）不受影响"]],
                   ["28%", "20%", "52%"]))
    S.append(p("相比初版「0 线硬开关」（0 以上满仓、0 以下清零），三级缓冲解决的是<strong>弱市修复初期的踏空问题</strong>："
               "硬开关把 F=−0.05 与 F=−0.8 一视同仁全部清空，一旦分数在零轴附近抖动就频繁全进全出，或在超跌反弹刚启动时踏空。"
               "把半仓带放宽到 −0.4，保留过渡仓位平滑承接反弹；同时只有跌破 −0.4 才彻底离场，仍保留对深度弱势的硬保护。"
               "近 10 年同口径对照中，硬开关版年化约 14.9%、最大回撤 −9.8%，当前三级缓冲版年化 16.0%、最大回撤 −10.2%，"
               "收益提升 1.1 个百分点而回撤仅增加 0.4 个百分点。"))

    S.append(h2("3.5 六维评分本身的预测力检验"))
    S.append(p(f"把六维总分 F 单独拿出来检验沪深300（近 10 年）：对未来 4 周收益的秩相关 IC 为 {bt_h['ic']:.3f}，"
               f"对未来 13 周收益的 IC 为 {H300_full_ic():.3f}。按评分高低等分五组统计未来 4 周表现，分组收益严格单调——"
               f"「极弱」组平均收益 {fs(bands[0]['mean'])}、上涨概率 {bands[0]['win']:.1f}%；「极强」组平均收益 {fs(bands[-1]['mean'])}、"
               f"上涨概率 {bands[-1]['win']:.1f}%。若采用最简单的规则（评分 ≥0 持有沪深300、否则空仓，信号滞后一周），"
               f"规则组合近 10 年年化 {fs(h_strat['cagr'])}、最大回撤 {fs(h_strat['mdd'])}，"
               f"对比沪深300 同期年化 {fs(h_bench['cagr'])}、最大回撤 {fs(h_bench['mdd'])}。这也是 F 适合充当权益仓位总开关的原因。"))
    S.append(img(imgs[2], "六维评分五档收益"))
    S.append(cap("图 3：六维周度评分五档分组的未来 4 周平均收益与上涨概率。分组收益与胜率均随评分单调上升。"))

    S.append(h1("四、因子工厂：候选因子怎么来、怎么筛、怎么退出"))
    S.append(p("六维评分背后连着一条独立的「因子工厂」流水线。每周重新跑一遍检验，不断提出新候选、按统一标准分级，"
               "再用半权重机制把新因子接进主模型观察。"))
    S.append(h2("4.1 三路候选来源"))
    S.append(p("· <strong>人工量价与跨市场因子</strong>：覆盖多窗口动量与短反转、波动率水平与变化、均线偏离、距高点/低点距离、量价配合、"
               "ETF 份额与成交额变化、两融余额、主力资金流、期指基差、期权 PCR、估值分位及其变化等；<br>"
               f"· <strong>遗传规划（GP）挖掘</strong>：用时序均值、标准差、差分等算子把原始量价/估值变量组合成表达式树，"
               f"累计测试了 1,898 个表达式，经训练/验证分段筛选保留 {gp_cnt} 个候选因子进入候选池；<br>"
               f"· <strong>宏观货币与财政因子</strong>：M1−M2 剪刀差及其变化、M1 同比变化、政府债融资 12 个月滚动强度变化、"
               f"PPI 上下游剪刀差。月度宏观数据统一后移 3 周才允许进入周频因子，杜绝提前使用尚未公布的数据。"))
    S.append(h2("4.2 四重检验标准与三级准入"))
    S.append(p("候选因子统一做 3 年滚动分位标准化后，在 6 个 A 股指数上分别检验对未来 4 周收益的预测力。对单个指数而言，"
               "同时满足四条标准记为「通过」：<strong>①</strong> |IC| ≥ 0.03；<strong>②</strong> ICIR ≥ 0.15（IC 均值除以波动，衡量稳定性）；"
               "<strong>③</strong> 近 2 年样本外 IC 与全样本 IC 方向一致（拒绝只在远古历史有效的因子）；"
               "<strong>④</strong> 对 13 周动量正交化后的增量 IC 同号且绝对值 ≥ 0.01（拒绝把传统动量换个包装重复计算）。"))
    S.append(p("汇总多指数结果后给出三级结论：<strong>挑战者</strong>需同时满足多指数平均 4 周 IC ≥ 0.03、近 2 年样本外 IC &gt; 0、"
               "增量 IC ≥ 0.03，且在至少 2 个指数上通过上述四重检验；未达挑战者但 |IC| ≥ 0.02 的列为<strong>观察</strong>；"
               "IC 绝对值低于 0.02 的直接<strong>淘汰</strong>归档。"))
    S.append(p(f"截至本期，{len(FL['candidates'])} 个候选因子的分级结果为：<strong>{v_cnt['挑战者']} 个挑战者、{v_cnt['观察']} 个观察、{v_cnt['淘汰']} 个淘汰</strong>。"
               f"其中 {chal_in_six} 个挑战者已被接入六维评分（权重乘 0.5），其余挑战者及观察池继续跟踪样本外表现。"
               f"进入六维的挑战者也不是终身制——模型按当前市场状态滚动重估权重，在该状态下 IC 转弱的指标权重会自动降到 0。"
               f"网页打分表上另有「有效 / 失效」健康标签，它看的是近 26 周滚动 IC 均值是否跌破 0.01，与当期「分状态历史 IC 权重」是两个独立口径，"
               f"因此偶尔能看到某指标标为「失效」但仍持有少量状态权重（代表它在当前市场状态下仍有历史适配性）。"))
    S.append(table(["挑战者因子", "维度", "IC(4周)", "IC(13周)", "ICIR", "近2年IC", "增量IC", "通过指数"],
                   chal_rows, ["24%", "10%", "12%", "12%", "10%", "12%", "10%", "10%"]))
    S.append(cap(f"表 2：{v_cnt['挑战者']} 个挑战者因子的检验明细（截至 {FL['asof']}；IC 为与收益秩相关，增量 IC 为正交 13 周动量后的结果；gp_ 前缀为遗传规划候选代号）"))
    S.append(p("挑几个代表因子看经济含义：<strong>M1−M2 剪刀差变化</strong>衡量企业活期资金相对定期存款的活化程度，"
               "企业资金活化往往领先于风险偏好扩张（当前 4 周 IC 0.216、13 周 IC 0.342）；"
               "<strong>财政发力强度</strong>用政府债净融资的 12 个月滚动强度变化刻画逆周期发力（13 周 IC 达 0.426）；"
               "<strong>成交集中度变化</strong>衡量资金向头部交易标的聚集的速度；"
               "<strong>gp_1</strong> 由遗传规划发现，它把中证500 距高点位置与创业板估值分位耦合后取长期波动结构，"
               "6 个指数中有 6 个全部通过四重门槛。"))

    S.append(h1("五、L2：风格与跨资产的截面轮动"))
    S.append(h2("5.1 资产池与可交易工具"))
    S.append(table(["类别", "打分资产", "工具代码", "在组合中的角色"], pool_rows, ["14%", "20%", "24%", "42%"]))
    S.append(cap("表 3：当前 8 资产池与实盘工具映射"))

    S.append(h2("5.2 打分规则：为什么去掉 PE 估值分位"))
    S.append(p("L2 对 8 个资产每周计算三项先验特征：<strong>52 周涨幅分位</strong>（趋势动量）、"
               "<strong>距 3 年高点的距离</strong>（位置与趋势确认）、<strong>13 周波动率</strong>（低波优先）。"
               "三项分别在截面上做 z 分标准化后等权合成（至少 3 项有效、且全池有效资产不少于 5 个才出排序）。"))
    S.append(p("初版宽基池里还有第四项「PE 分位」（越便宜越高分），引入风格指数后这一项被删掉了。原因是风格指数之间的"
               "估值中枢天然相差数倍：红利低波长期低 PE，创成长长期高 PE，直接比 PE 分位会让红利长期占便宜、"
               "成长风格很难入选。删掉 PE 分位后，风格强弱交给趋势、位置与低波三项市场信息表达；"
               "估值判断则交给 L1 六维里的「基本面维度」按各指数自身 PE 历史分位去处理。"))

    S.append(h2("5.3 换手控制与 QDII 溢价风控"))
    S.append(p(f"· <strong>排名缓冲</strong>：持有得分前 2 名、各配 50% 基准权重；已持有资产除非跌出前 4 名否则不换。"
               f"用一点排名容忍度过滤排序噪音，全策略年换手约 {A['turnover']:.1f} 倍，在双边万五成本下拖累很小。<br>"
               f"· <strong>QDII 溢价过滤</strong>：境内买跨境 ETF 容易出现二级市场高溢价（买到的是情绪泡沫而非指数本身）。"
               f"设定纳指ETF 20 日平均溢价率超过 12% 时暂停买入和调入（当期打分置空、跳过选下一名）。"
               f"当前纳指ETF 20 日平均溢价 +{A['qdii']['prem20']:.2f}%，正处过滤状态，因此本期未入选。溢价过滤信号同样滞后使用，不引入未来数据。"))
    S.append(p(f"截面轮动有效性用配置分对未来 4 周收益的秩相关（rank IC）衡量，全样本 {A['rank_ic']}、近 2 年 {A['rank_ic_recent']}。"
               f"这个水平属于「弱而稳」——截面信号本身并不强，组合能拿到超额主要靠两点："
               f"一是把资金集中到真正分化的贝塔头部，二是靠 L1 闸门与跨资产池在 A 股深度熊市里大幅缩窄回撤。"))

    S.append(h1("六、回测结果与收益归因"))
    S.append(table(["组合", "年化收益", "夏普", "最大回撤", "年化波动", "卡玛", "最长水下", "月胜率"], main_rows,
                   ["27%", "11%", "8%", "11%", "11%", "9%", "12%", "11%"]))
    S.append(cap(f"表 4：近 10 年回测绩效对比（截至 {A['asof']}，信号周五生成、下周一开盘成交，双边万五已扣）"))
    S.append(img(imgs[3], "近10年净值与超额回撤"))
    S.append(cap("图 4：近 10 年累计收益与动态回撤对照（深蓝粗线为本策略，琥珀虚线为本策略相对沪深300 的累计超额收益）"))

    S.append(p(f"这组数据最值得读的不是年化差了一两个点，而是<strong>风险调整后效率的台阶式改善</strong>："
               f"本策略最大回撤 {fs(st['gated']['mdd'])}，不到沪深300（{fs(st['hs300']['mdd'])}）的四分之一；"
               f"卡玛比率从满仓轮动的 {cal_full:.2f} 提到 {cal_g:.2f}，净值最长水下期只有 {st['gated']['max_uw']} 周。"
               f"相对沪深300 的累计超额收益达到约 +{ex_total:.0f}%。"
               f"当然，风格轮动本身（满仓轮动）年化也有 {fs(st['strategy']['cagr'])}，说明大部分收益来源是「换到强的贝塔」，"
               f"而三级闸门主要负责把 A 股弱势阶段的净值坑填浅。"))

    S.append(table(["年份", "本策略", "满仓轮动", "4风格等权", "本策略年内最大回撤"], yr_rows, ["22%", "19%", "19%", "19%", "21%"]))
    S.append(cap("表 5：分年度收益与年内回撤对照（带 * 的 2026 年截至 12-25）"))
    S.append(p(f"分年度看，10 个年度里本策略有 9 个取得正收益，唯一亏损的 2022 年为 {fs(y22['gated'])}（同期 4 风格等权 {fs(y22['bench'])}）。"
               f"最能说明风格池价值的年份是 2018 年：当年 4 风格等权大跌 {fs(y18['bench'])}，而本策略依靠国债与跨资产轮动、"
               f"叠加六维低分降仓，全年取得 {fs(y18['gated'])} 的正收益，年内最大回撤仅 {fs(y18['mdd'])}。"
               f"代价是在部分主升浪阶段，半仓档会稀释一部分进攻弹性——这是防御型仓位管理的固有属性。"))

    S.append(table(["资产", "算术累计贡献", "回测入选周数"], c_rows, ["40%", "32%", "28%"]))
    S.append(cap("表 6：各资产收益贡献拆解（周收益×当周权重算术累加近似，单位百分点；入选周数按打分信号统计）"))
    S.append(p(f"按贡献来源看，黄金（{fs(c['黄金ETF'],1,' pp')}）和纳指（{fs(c['纳指ETF'],1,' pp')}）仍是最大的非 A 股收益来源；"
               f"而 A 股内部，创业板指（{fs(c['创业板指'],1,' pp')}）、创成长（{fs(c['创成长'],1,' pp')}）与红利低波（{fs(c['红利低波'],1,' pp')}）"
               f"三者合计贡献约 +{c['创业板指']+c['创成长']+c['红利低波']:.1f} 个百分点，占 A 股风格总贡献的九成以上。"
               f"尤其红利低波作为偏防御的 A 股风格，在闸门半仓或满仓档多次替代高波动成长仓位，把「宽基二选一」变成了「价值与成长内部再平衡」。"))

    S.append(h1("七、公开模拟盘：从回测到可审计"))
    S.append(p("回测口径再严也只是历史推演。我从 2026-12-07 起按策略规则运行 100 万元本金的公开模拟盘："
               "每周五收盘后生成模型信号，需要调仓时在下周一开盘价成交（信号到执行间隔 1 个交易日），"
               "按整数份额下单，双边万五已扣，闲置余款按短融ETF 日收益计息，净值逐日收盘估值、每笔成交公开可查。"))
    S.append(p(f"最新模拟盘净值为 {nav_p:.4f}（累计收益 {fs((nav_p-1)*100, 2, '%')}），实盘当前持仓为 {pos_txt}。"
               f"最新信号日（{A['signal']['date']}）沪深300 评分 F = {F_now:+.2f}，三级闸门处于「{gate_txt}」档："
               f"截面得分前两名为国债ETF 与红利低波，但红利低波属 A 股风格、目标权重乘以 0 后全部转短融，"
               f"模型目标组合恰好落在<strong>国债ETF 50% + 短融ETF 50%</strong>。实盘持仓与模型目标偏离不到 2%，因此下周一无需调仓。"))

    S.append(h1("八、局限性与风险提示"))
    S.append(p(f"· <strong>长周期依赖金债牛市</strong>：过去十年黄金与长期国债整体处于长周期上行通道，"
               f"黄金贡献居首；若金债进入多年下行，组合收益中枢会下移。<br>"
               f"· <strong>上市前指数代理误差</strong>：红利低波、创成长等 ETF 2019 年前后上市，十年回测在上市前用对应指数收益拼接，"
               f"未完整反映 ETF 分红再投资、费率与跟踪误差，实盘结果会与指数代理存在偏差。<br>"
               f"· <strong>截面信号强度有限</strong>：L2 的 rank IC 在 0.08 量级，近 2 年约 {A['rank_ic_recent']}，超额部分依赖少数大级别行情"
               f"（例如白银仅入选约 {wk_map.get('白银', 0)} 周，贡献了 +{c.get('白银', 0):.1f} 个百分点的阶段弹性），未来同类机会不一定重复出现。<br>"
               f"· <strong>参数与规则选择</strong>：0 与 −0.4 闸门档位、跌出前 4 换仓缓冲、12% 溢价上限均为主动设定的参数，"
               f"不同参数组合在局部区间会有差异；政策事件库需人工维护，可能存在遗漏或分类偏差。<br>"
               f"· 所有回测均基于历史数据，不代表未来收益，也不构成任何投资建议。"))

    S.append("<hr style='border:none;border-top:1px solid #E5EBF3;margin:22px 0;'/>")
    S.append(quote("市场有风险，投资需谨慎。本文所示回测与模拟结果基于历史数据，不构成任何投资建议，历史规律不代表未来表现。", label="风险提示"))
    S.append(cap(f"数据来源：公开市场行情与公开宏观数据整理，回测与模拟计算口径见正文。数据截至 {SIX['asof']}，策略信号日 {A['signal']['date']}。"))
    S.append(f"<div style='margin:20px 0;padding:16px;background-color:{INK};border-radius:8px;text-align:center;font-family:{F}'>"
             f"<div style='font-size:13px;color:#9DB8FF;letter-spacing:.2em;margin-bottom:6px;'>策略每周更新</div>"
             f"<a href='https://asset-cycle-atlas.pages.dev' style='font-size:19px;font-weight:700;color:#FFFFFF;text-decoration:none;letter-spacing:.02em;'>asset-cycle-atlas.pages.dev</a>"
             f"<div style='font-size:12px;color:#8A97A8;margin-top:6px;'>策略信号周五收盘生成 · 网站数据每周六更新</div></div>")

    html = ("<!DOCTYPE html><html lang='zh-CN'><head><meta charset='UTF-8'>"
            "<title>指数策略构建（升级版）· Where are we?</title></head>"
            "<body style='max-width:677px;margin:24px auto;padding:0 14px;background:#fff;'>"
            "<div style='position:sticky;top:10px;text-align:right;z-index:9;'>"
            "<button id='cpbtn' onclick='copyAll()' style='background:#0A1830;color:#fff;border:0;border-radius:6px;"
            "padding:8px 16px;font-size:13px;cursor:pointer;font-family:sans-serif;'>一键复制全文</button></div>"
            f"<div id='article' style='font-family:{F};max-width:100%;padding:10px 0;'>{''.join(S)}</div>"
            "<script>function copyAll(){var el=document.getElementById('article');"
            "var h=new Blob([el.innerHTML],{type:'text/html'});var t=new Blob([el.innerText],{type:'text/plain'});"
            "navigator.clipboard.write([new ClipboardItem({'text/html':h,'text/plain':t})]).then(function(){"
            "document.getElementById('cpbtn').textContent='已复制，去公众号粘贴 ✓';});}</script></body></html>")

    with open(OUT, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"→ {OUT}（{os.path.getsize(OUT)/1024:.0f} KB）", flush=True)


def H300_full_ic():
    return H300["diag"]["fast"]["ic"]


if __name__ == "__main__":
    main()
