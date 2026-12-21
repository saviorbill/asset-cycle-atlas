# -*- coding: utf-8 -*-
"""把 report_weekly.html（原版研报）转成公众号版：
- 4 张 ECharts 图 → 无头 Chrome 逐张截成 2x 高清 PNG（web/report_assets/）
- 版式原样保留（研报样式），全部内联化（公众号粘贴不丢样式）
输出：web/report_weekly_mp.html
"""
import json
import os
import re
import subprocess
import sys

ROOT = "/Users/kunrongcai/Desktop/LLM-AI Agent/Deepseek/Skill研究/ashare-fupan"
WEB = os.path.join(ROOT, "web")
ASSETS = os.path.join(WEB, "report_assets")
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

INK, INK2, MUTED, FAINT = "#0A1220", "#2A3646", "#5B6979", "#8A97A8"
LINE, LINE2, BLUE, NAVY, UP, DN = "#EEF2F8", "#E5EBF3", "#2F6BFF", "#0A1830", "#D23B3B", "#0E9F6E"
FF = "font-family:-apple-system,'PingFang SC','Microsoft YaHei',sans-serif;"

CHARTS = [("assets", 470), ("ytd", 470), ("gauge", 280), ("radar", 300), ("perf", 350), ("perf1y", 330)]


def main():
    html = open(os.path.join(WEB, "report_weekly.html"), encoding="utf-8").read()
    data_js = re.search(r"var D = (\{.*?\});\n", html, re.S).group(1)
    # 图表配置脚本（复用报告里的四段 setOption）
    script = re.search(r"<script src=\"echarts.min.js\"></script>\s*<script>(.*?)</script>", html, re.S).group(1)

    os.makedirs(ASSETS, exist_ok=True)
    # 单图渲染页：?c=<id> 只显示对应图
    shot = """<!DOCTYPE html><html><head><meta charset="UTF-8"><style>
body{margin:0;background:#fff;font-family:-apple-system,'PingFang SC',sans-serif;}
.chart{width:677px;background:#fff;}
</style></head><body>
<div id="c-assets" class="chart" style="height:470px"></div>
<div id="c-ytd" class="chart" style="height:470px"></div>
<div id="c-gauge" class="chart" style="height:280px"></div>
<div id="c-radar" class="chart" style="height:300px"></div>
<div id="c-perf" class="chart" style="height:350px"></div>
<div id="c-perf1y" class="chart" style="height:330px"></div>
<script src="../echarts.min.js"></script>
<script>
var D = __DATA__;
__SCRIPT__
if (document.getElementById('c-ytd') && D.assets_ytd) {
  var cy = echarts.init(document.getElementById('c-ytd'));
  cy.setOption({ animation: false,
    grid: { left: 90, right: 60, top: 10, bottom: 24 },
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    xAxis: { type: 'value', axisLabel: { color: FAINT, fontSize: 10, formatter: '{value}%' },
      splitLine: { lineStyle: { color: GRID } } },
    yAxis: { type: 'category', inverse: true, data: D.assets_ytd.map(function(a){return a.name;}),
      axisLabel: { color: '#2A3646', fontSize: 11.5 }, axisTick: { show: false },
      axisLine: { lineStyle: { color: GRID } } },
    series: [{ type: 'bar', barWidth: '58%',
      data: D.assets_ytd.map(function(a){ return { value: a.ytd, itemStyle: { color: a.ytd >= 0 ? UP : DOWN } }; }),
      label: { show: true, position: 'right', fontSize: 10.5, color: MUTED,
        formatter: function(p){ return (p.value>0?'+':'') + p.value.toFixed(1) + '%'; } } }] });
}
if (document.getElementById('c-perf1y') && D.perf) {
  var NN = 53;
  var sl = function(a){ return a.slice(-NN); };
  var c5 = echarts.init(document.getElementById('c-perf1y'));
  var mk1 = function(nm, arr, color, w) { var a = sl(arr), b = a[0]; return { name: nm, type: 'line',
    data: a.map(function(v){return (1+v)/(1+b);}), showSymbol: false, smooth: true,
    lineStyle: { width: w, color: color }, itemStyle: { color: color } }; };
  c5.setOption({ animation: false,
    grid: { left: 46, right: 16, top: 28, bottom: 24 },
    legend: { top: 0, left: 0, itemWidth: 10, itemHeight: 2, textStyle: { color: MUTED, fontSize: 10.5 } },
    tooltip: { trigger: 'axis', valueFormatter: function(v){ return v==null?'—':((v-1)*100).toFixed(1)+'%'; } },
    xAxis: { type: 'category', data: sl(D.perf.dates), axisLabel: { color: FAINT, fontSize: 10, hideOverlap: true },
      axisTick: { show: false }, axisLine: { lineStyle: { color: GRID } } },
    yAxis: { type: 'value', min: 'dataMin', max: 'dataMax', axisLabel: { color: FAINT, fontSize: 10,
        formatter: function(v){ return ((v-1)*100).toFixed(0)+'%'; } },
      splitLine: { lineStyle: { color: GRID } }, axisLine: { show: false } },
    series: [ mk1('本策略', D.perf.g, '#0A1830', 2.2), mk1('沪深300', D.perf.n300, 'rgba(10,24,48,.4)', 1.1),
      mk1('10年国债ETF', D.perf.nbond, '#5B8C7A', 1.1), mk1('黄金ETF', D.perf.ngold, '#B08D57', 1.1) ] });
}
var q = new URLSearchParams(location.search).get('c');
['assets','ytd','gauge','radar','perf','perf1y'].forEach(function(k){
  var el = document.getElementById('c-'+k);
  if (k !== q) el.style.display = 'none';
});
</script></body></html>"""
    D0 = json.loads(data_js)
    keep = [a for a in D0["assets"] if a["grp"] != "债券"]
    D0["assets"] = keep
    D0["assets_ytd"] = sorted([a for a in keep if a.get("ytd") is not None], key=lambda x: -x["ytd"])
    script_clean = re.sub(r"var D = \{.*?\};\n", "", script, count=1, flags=re.S)
    shot = (shot.replace("__DATA__", json.dumps(D0, ensure_ascii=False))
                .replace("__SCRIPT__", script_clean))
    open(os.path.join(ASSETS, "chartshot.html"), "w", encoding="utf-8").write(shot)

    for cid, h in CHARTS:
        out = os.path.join(ASSETS, cid + ".png")
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                        "--force-device-scale-factor=2",
                        "--window-size=677,%d" % (h + 6),
                        "--virtual-time-budget=8000",
                        "--screenshot=" + out,
                        "file://" + os.path.join(ASSETS, "chartshot.html") + "?c=" + cid],
                       capture_output=True)
        print("  图 %s.png %.0f KB" % (cid, os.path.getsize(out) / 1024))

    D = json.loads(data_js)
    P = json.loads(re.search(r"window\.WAW\.phase=(\{.*\});",
                   open(os.path.join(WEB, "phase.js"), encoding="utf-8").read(), re.S).group(1))
    S = json.loads(re.search(r"window\.WAW\.sixdim=(\{.*\});",
                   open(os.path.join(WEB, "sixdim.js"), encoding="utf-8").read(), re.S).group(1))
    A = json.loads(re.search(r"window\.WAW\.alloc=(\{.*\});",
                   open(os.path.join(WEB, "alloc.js"), encoding="utf-8").read(), re.S).group(1))
    item300 = next(x for x in S["indices"] if x["key"] == "沪深300")
    sc = item300["scores"]
    hold = sc["fast"] is not None and sc["fast"] >= 0
    picks = [r["name"] for r in A["ranking"] if r["pick"]]
    ALTS = ["黄金ETF", "国债ETF", "纳指ETF"]
    g = A["backtest"]["stats"]["gated"]
    asof = json.loads(re.search(r"window\.WAW\.home=(\{.*\});",
                      open(os.path.join(WEB, "home.js"), encoding="utf-8").read(), re.S).group(1))["asof"]

    # ---------- 内联组件（复刻研报样式） ----------
    def h2(t, first=False):
        bt = "" if first else "border-top:1px solid %s;padding-top:22px;" % LINE
        return ("<section style='margin:%s 0 4px;font-size:15px;font-weight:700;color:%s;letter-spacing:-.01em;"
                "line-height:1.4;%s%s'>%s</section>" % ("0" if first else "34px", INK, bt, FF, t))

    def h2sub(t):
        return "<section style='margin:0 0 12px;font-size:12px;color:%s;%s'>%s</section>" % (FAINT, FF, t)

    def h3(t):
        return "<section style='margin:20px 0 6px;font-size:15px;font-weight:700;color:%s;%s'>%s</section>" % (INK, FF, t)

    def para(t, size=15):
        return ("<section style='margin:8px 0;font-size:%dpx;color:%s;line-height:1.8;%s'>%s</section>"
                % (size, INK2, FF, t))

    def note(t):
        return "<section style='margin:8px 0;font-size:12px;color:%s;line-height:1.7;%s'>%s</section>" % (FAINT, FF, t)

    def img(cid, h):
        return ("<img src='report_assets/%s.png' style='width:100%%;display:block;margin:6px 0;'/>" % cid)

    def table(headers, rows):
        ths = "".join("<th style='padding:7px 6px;font-size:14px;font-weight:500;color:%s;"
                      "border-bottom:1px solid %s;text-align:%s;%s'>%s</th>"
                      % (FAINT, LINE2, "left" if i == 0 else "right", FF, h)
                      for i, h in enumerate(headers))
        trs = []
        for row in rows:
            tds = "".join("<td style='padding:7px 6px;font-size:14px;color:%s;border-bottom:1px dashed %s;"
                          "text-align:%s;font-variant-numeric:tabular-nums;%s'>%s</td>"
                          % (c[1] or INK2, LINE, "left" if ci == 0 else "right", FF, c[0])
                          for ci, c in enumerate(row))
            trs.append("<tr>%s</tr>" % tds)
        return ("<table style='width:100%%;border-collapse:collapse;margin:8px 0;line-height:1.6;'>"
                "<thead><tr>%s</tr></thead><tbody>%s</tbody></table>" % (ths, "".join(trs)))

    def cnum(v, fmt="%+.1f%%"):
        if v is None:
            return ("—", None)
        return (fmt % v, UP if v >= 0 else DN)

    WCOLORS = {"黄金ETF": "#B08D57", "国债ETF": "#5B8C7A", "纳指ETF": "#0E7C86",
               "短融ETF": "#9AA5B1"}
    pos_color = {"牛市": UP, "熊市": DN, "震荡市": "#8A97A8"}

    out = []
    out.append("<section style='margin:0;font-size:11px;letter-spacing:.18em;color:%s;font-weight:700;%s'>"
               "WHERE ARE WE? · WEEKLY</section>" % (BLUE, FF))
    out.append("<section style='margin:6px 0 2px;font-size:16px;font-weight:700;color:%s;letter-spacing:-.02em;%s'>"
               "每周观察</section>" % (INK, FF))
    out.append("<section style='margin:0 0 20px;font-size:12px;color:%s;%s'>Where are we? · 每周量化观察</section>"
               % (MUTED, FF))

    # 一（只保留股指与商品；债券类不展示）
    D["assets"] = [a for a in D["assets"] if a["grp"] != "债券"]
    ytd_sorted = sorted([a for a in D["assets"] if a.get("ytd") is not None], key=lambda x: -x["ytd"])
    NOTES = {}
    np_ = os.path.join(ASSETS, "notes.json")
    if os.path.exists(np_):
        NOTES = json.load(open(np_, encoding="utf-8")).get(asof, {})
    out.append(h2("一、本周全球市场回顾", first=True))
    out.append(h2sub("主要股指与商品 · 按本周涨跌排序"))
    out.append(img("assets", 470))
    ups = [a for a in D["assets"] if abs(a["wk"]) >= 2]
    for a in ups:
        t = NOTES.get(a["name"])
        if not t:
            if a["pct"] <= 5:
                t = "为近一年最大单周跌幅之一"
            elif a["pct"] >= 95:
                t = "为近一年最大单周涨幅之一"
            elif a["pct"] >= 80:
                t = "处于近一年周涨幅前 20%"
            elif a["pct"] <= 20:
                t = "处于近一年周跌幅前 20%"
        out.append(para("<span style='color:%s;font-weight:700;'>%s %+.1f%%</span>%s" % (
            UP if a["wk"] >= 0 else DN, a["name"], a["wk"],
            ("：" + t) if t else "")))
    out.append(h3("年初至今收益对比"))
    out.append(img("ytd", 470))
    out.append(note("海外指数与商品同时给出场内 ETF 口径，以便与组合对照。"))

    # 二
    out.append(h2("二、当前定位"))
    rows = []
    for it in P["indices"]:
        hs = it.get("hist_sub") or {}
        pe = next((gg for gg in it["gauges"] if gg["name"].startswith("估值")), None)
        tag = ("<span style='display:inline-block;padding:1px 8px;border-radius:999px;color:#fff;"
               "font-size:11px;font-weight:600;background:%s;'>%s</span>"
               % (pos_color.get(it["main"], "#8A97A8"), it["main"]))
        rows.append([(it["name"], None), (tag, None), (it["sub"], None),
                     ("%d 周" % it["weeks"], None),
                     (("%.1f 周" % hs["avg_w"]) if hs.get("avg_w") else "—", None),
                     (("%d%%" % pe["pct"]) if pe else "—", None)])
    out.append(table(["指数", "大类", "子状态", "已持续", "历史平均", "PE 分位"], rows))
    out.append(img("gauge", 280))
    m = re.search(r"沪深300 · 关键指标本周变动与解读</h3>.*?(<table.*?</table>)", html, re.S)
    gtbl = m.group(1)
    grows = re.findall(r"<tr><td class='l'>([^<]+)</td><td>([^<]*)</td><td>(\d+)%</td>"
                       r"<td class='(up|dn)'>([^<]+)</td><td class='l muted'>([^<]+)</td></tr>", gtbl)
    rows = [[(a, None), (b or "—", None), (c + "%", None),
             (d, UP if e == "up" else DN), (f, FAINT)] for a, b, c, e, d, f in grows]
    out.append(table(["指标", "当前值", "10年分位", "周变动", "解读"], rows))

    # 三
    out.append(h2("三、策略表现与配置"))
    out.append(h2sub("11 资产池 · Top2 各半仓轮动 + A股六维评分闸门 · 双边万五已扣"))
    out.append(h3("3.1 业绩：近 10 年净值（对数轴）与今年以来"))
    out.append(img("perf", 350))
    out.append(note("10年国债ETF 2017-08 上市，此前用 5年期国债ETF（511010）拼接。"))
    out.append(h3("近 1 年净值走势"))
    out.append(img("perf1y", 330))
    yt = re.search(r"今年以来（YTD）.*?</table>", html, re.S).group(0)
    yrows = re.findall(r"<td class='l'>([^<]+)</td><td class='(?:up|dn)'>([^<]+)</td>", yt)
    rows = [[(n, None), (v, UP if v.startswith("+") else DN)] for n, v in yrows]
    out.append(table(["今年以来（YTD）", "收益"], rows))
    mrow = [("年化收益", "%+.1f%%" % g["cagr"]), ("夏普", "%.2f" % g["sharpe"]),
            ("最大回撤", "%.1f%%" % g["mdd"]), ("年化波动", "%.1f%%" % g["vol"]),
            ("Sortino", "%.2f" % g["sortino"]), ("最长水下", "%d 周" % g["max_uw"]),
            ("月度胜率", "%d%%" % A["month_win"]), ("年化换手", "%.1f 倍" % A["turnover"])]
    cells = "".join("<td style='padding:8px 6px;border-bottom:1px dashed %s;text-align:left;%s'>"
                    "<div style='font-size:11px;color:%s;'>%s</div>"
                    "<div style='font-size:17px;font-weight:700;color:%s;font-variant-numeric:tabular-nums;'>%s</div></td>"
                    % (LINE, FF, MUTED, k, INK, v) for k, v in mrow[:4])
    cells2 = "".join("<td style='padding:8px 6px;text-align:left;%s'>"
                     "<div style='font-size:11px;color:%s;'>%s</div>"
                     "<div style='font-size:17px;font-weight:700;color:%s;font-variant-numeric:tabular-nums;'>%s</div></td>"
                     % (FF, MUTED, k, INK, v) for k, v in mrow[4:])
    out.append("<table style='width:100%%;border-collapse:collapse;'><tr>%s</tr><tr>%s</tr></table>"
               % (cells, cells2))

    out.append(h3("3.2 本周信号与持仓"))
    sig = ("周度评分 <b style='color:%s'>%+.2f</b> ≥ 0 → <b style='color:%s'>持有股票</b>（置信度 %s）"
           % (UP, sc["fast"], UP, item300["confidence"])) if hold else \
          ("周度评分 <b>%+.2f</b> &lt; 0 → <b>股票仓位换短融</b>" % sc["fast"])
    out.append(para("<span style='font-size:15px;'>%s</span>" % sig))
    wcells = "".join("<td style='width:50%%;background:%s;padding:9px 6px;text-align:center;color:#fff;"
                     "font-size:12px;font-weight:700;%s'>%s 50%%</td>"
                     % (WCOLORS.get(p, NAVY), FF, p) for p in picks)
    out.append("<table style='width:100%%;border-collapse:collapse;border-radius:8px;overflow:hidden;'>"
               "<tr>%s</tr></table>" % wcells)
    wk_start = "2026-12-01"
    sw = [x for x in (A.get("switches") or []) if x["d"] >= wk_start]
    adj = ("本周调仓：" + "；".join("%s 换出 %s、换入 %s" % (x["d"], "、".join(x["out"]) or "—",
           "、".join(x["inn"]) or "—") for x in sw)) if sw else \
          ("本周无调仓，维持 " + " + ".join(picks) + "（各 50%）")
    out.append(note(adj))

    out.append(h3("3.3 六维打分详解（沪深300 · 本周 vs 上周）"))
    out.append(img("radar", 300))
    DIMS = [("POL", "政策面"), ("CAP", "资金面"), ("BAS", "基本面"),
            ("TEC", "技术面"), ("SEN", "情绪面"), ("GLB", "海外面")]
    DIM_DESC = {"POL": "政策事件按方向与影响力打分（8 周半衰），乘以指数对政策的历史敏感度",
                "CAP": "ETF 份额（国家队/申赎）、融资余额与买入、期指基差",
                "BAS": "指数 PE 的 3 年滚动分位，越贵分越低",
                "TEC": "13 周动量、价格/52 周均线、13 周波动、距 3 年高点",
                "SEN": "上涨天数占比、5 日反转、低价股占比、拥挤度、净涨停、期权 PCR",
                "GLB": "美债利率/美元/VIX/Baa 利差合成，乘以指数敏感度"}
    radar = item300["radar"]["fast"]
    det = item300.get("detail", {}).get("fast") or []
    rows = []
    for k, nm in DIMS:
        cur = (radar["cur"] or {}).get(k)
        prv = (radar["prev"] or {}).get(k)
        dp = (cur - prv) if (cur is not None and prv is not None) else None
        inds = "、".join(r["name"].split("（")[0] for r in det if r["dim"] == k)[:36] or "—"
        desc = DIM_DESC[k]
        if cur is None:
            desc += "；该维度指标在当前市场状态下历史有效性不足、权重降为 0，本周未参与评分"
        rows.append([(nm, None),
                     (("%+.2f" % cur) if cur is not None else "未参与",
                      None if cur is not None else FAINT),
                     (("%+.2f" % dp) if dp is not None else "—",
                      (UP if dp > 0 else DN) if dp is not None else None),
                     (desc, FAINT)])
    out.append(table(["维度", "本周", "较上周", "说明"], rows))

    # 为什么是国债+纳指、没有 A 股（数据驱动解释）
    rk = A["ranking"]
    top2 = [r for r in rk if r["pick"]]
    cn_best = max((r for r in rk if r["name"] not in ALTS), key=lambda r: r["score"])
    def comp_of(r, key):
        return (r.get("comps") or {}).get(key)
    out.append(h3("3.4 为什么本周是 %s，没有中国股指？" % " + ".join(picks)))
    for r in top2:
        rs52 = comp_of(r, "52 周相对强度")
        reason = []
        if rs52 is not None and rs52 > 0:
            reason.append("52 周相对强度居前（%+.2f）" % rs52)
        if "国债" in r["name"]:
            reason.append("低波动、趋势向上，是 A 股调整期的避险底仓")
        if "纳指" in r["name"]:
            reason.append("与 A 股相关性低，提供海外权益分散")
        if "黄金" in r["name"]:
            reason.append("商品避险属性")
        out.append(para("· <b>%s</b>（得分 %+.2f）：%s" % (r["name"], r["score"], "，".join(reason) or "综合得分居前")))
    out.append(para("· <b>A 股未入选</b>：7 指数中得分最高的 %s 为 %+.2f，仍低于入选线；六维评分虽转「持有」（%+.2f），但截面排序认为当前 %s 的风险回报优于 A 股，故组合暂未纳入中国股指。"
                    % (cn_best["name"], cn_best["score"], sc["fast"], "、".join(r["name"] for r in top2))))

    out.append("<section style='margin:22px 0 0;padding-top:10px;border-top:1px solid %s;font-size:11px;"
               "color:%s;line-height:1.7;%s'>Where are we? · 每周观察 ｜ 指数/ETF 为交易所收盘，海外指数为公开行情；"
               "回测含双边万五成本、信号滞后 1 周；参数全部先验、无样本内拟合。历史规律不构成投资建议。</section>"
               % (LINE, FAINT, FF))

    page = ("<!DOCTYPE html><html lang='zh-CN'><head><meta charset='UTF-8'>"
            "<title>每周观察 · 公众号版 · %s</title></head>"
            "<body style='max-width:677px;margin:24px auto;padding:0 14px;background:#fff;'>%s</body></html>"
            % (asof, "".join(out)))
    open(os.path.join(WEB, "report_weekly_mp.html"), "w", encoding="utf-8").write(page)
    print("公众号版 → web/report_weekly_mp.html（%.1f KB，含 4 张图）" % (len(page) / 1024))


if __name__ == "__main__":
    main()
