# -*- coding: utf-8 -*-
"""网站介绍公众号文章 · 首篇 V3（2026-12-07 重写）
定位：介绍网站用途 + 每周更新内容预告；投资策略细节留给下一篇（只留钩子）。
风格：站点配色（navy #0A1830 / 电光蓝 #2F6BFF），简洁 + 科技 + 数据高级感。
配图：3 张站点实截图（首页地图 / A股定位页 / 策略页），无自绘图表。
输出：web/report_intro.html（全内联，复制粘贴进公众号编辑器）
依赖 8765 静态服务器，手动运行，不进 run.py。
"""
import json
import os
import re
import subprocess

ROOT = "/Users/kunrongcai/Desktop/LLM-AI Agent/Deepseek/Skill研究/ashare-fupan"
WEB = os.path.join(ROOT, "web")
ASSETS = os.path.join(WEB, "report_assets")
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

INK, MUTED, FAINT = "#0A1220", "#5B6979", "#8A97A8"
NAVY, BLUE, BLUE2 = "#0A1830", "#2F6BFF", "#1E4FD8"
LINE, BG2 = "#E5EBF3", "#F5F8FC"
FF = "'PingFang SC','Hiragino Sans GB','Microsoft YaHei',sans-serif"


def load_js(name, var):
    s = open(os.path.join(WEB, name), encoding="utf-8").read()
    return json.loads(re.search(r"window\.WAW\.%s=(\{.*\});" % var, s, re.S).group(1))


def main():
    A = load_js("alloc.js", "alloc")
    S = load_js("sixdim.js", "sixdim")
    F = load_js("factorlab.js", "factorlab")
    g = A["backtest"]["stats"]["gated"]
    n_cand = len(F["candidates"])
    n_gp = sum(1 for c in F["candidates"] if c["id"].startswith("gp_"))
    asof = S["asof"]

    os.makedirs(ASSETS, exist_ok=True)
    # 三张站点实截图（--force-prefers-reduced-motion 防数字滚动动画截到中间值）
    for cid, url, w, h in [
            ("ir_site_home", "http://127.0.0.1:8765/web/index.html#home", 1280, 760),
            ("ir_site_pos", "http://127.0.0.1:8765/web/index.html#a-share", 1280, 860),
            ("ir_site_alloc", "http://127.0.0.1:8765/web/index.html#a-share/alloc", 1280, 860)]:
        out = os.path.join(ASSETS, cid + ".png")
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                        "--force-device-scale-factor=2", "--force-prefers-reduced-motion",
                        "--window-size=%d,%d" % (w, h), "--virtual-time-budget=14000",
                        "--screenshot=" + out, url], capture_output=True)
        print("  图 %s.png %.0f KB" % (cid, os.path.getsize(out) / 1024))

    # ---------- 内联组件（站点配色） ----------
    def h1(t):
        return ("<section style='margin:0 0 20px;font-size:20px;font-weight:700;color:%s;text-align:center;"
                "line-height:1.5;font-family:%s;'>%s</section>" % (NAVY, FF, t))

    def h2(t):
        return ("<section style='margin:28px 0 12px;font-size:18px;font-weight:700;color:%s;line-height:1.4;"
                "font-family:%s;'>%s</section>" % (NAVY, FF, t))

    def para(t):
        return ("<section style='margin:10px 0;font-size:15px;color:#26344A;line-height:1.8;text-indent:2em;"
                "font-family:%s;'>%s</section>" % (FF, t))

    def emph(t):
        return "<strong style='color:%s;font-weight:700;'>%s</strong>" % (BLUE2, t)

    def src(t):
        return ("<section style='margin:6px 0 0;font-size:13px;color:%s;line-height:1.6;font-family:%s;'>%s</section>"
                % (FAINT, FF, t))

    def box(t):
        return ("<section style='margin:16px 0;padding:12px 14px;background-color:%s;border-left:3px solid %s;"
                "font-size:14px;color:#3A4A5E;line-height:1.7;font-family:%s;'>%s</section>" % (BG2, BLUE, FF, t))

    def cta():
        return ("<div style='margin:20px 0;padding:16px;background-color:%s;border-radius:8px;text-align:center;"
                "font-family:%s;'><div style='font-size:13px;color:#9DB8FF;letter-spacing:.2em;margin-bottom:6px;'>"
                "立即体验</div><a href='https://asset-cycle-atlas.pages.dev' style='font-size:19px;font-weight:700;"
                "color:#FFFFFF;text-decoration:none;letter-spacing:.02em;'>asset-cycle-atlas.pages.dev</a>"
                "<div style='font-size:12px;color:#8A97A8;margin-top:6px;'>每周五收盘后更新数据与评分</div></div>"
                % (NAVY, FF))

    def img(cid):
        return "<img src='report_assets/%s.png' style='max-width:100%%;display:block;margin:10px 0;'/>" % cid

    def table(headers, rows):
        """公众号兼容：不用 <table>，改为 section 行（首行 navy 表头，之后斑马纹）。"""
        def cell(t, w, bg, fg, bold=False):
            return ("<section style='display:inline-block;vertical-align:top;width:%s;padding:8px 10px;"
                    "background-color:%s;color:%s;font-size:14px;line-height:1.6;box-sizing:border-box;"
                    "font-weight:%s;font-family:%s;'>%s</section>"
                    % (w, bg, fg, "700" if bold else "400", FF, t))
        w0 = "26%"
        w1 = "%d%%" % round(74 / max(1, len(headers) - 1))
        out_t = ["<section style='margin:14px 0;border:1px solid %s;'>%s" % (LINE, "")]
        out_t.append(cell(headers[0], w0, NAVY, "#FFFFFF", True))
        for h in headers[1:]:
            out_t.append(cell(h, w1, NAVY, "#FFFFFF", True))
        for i, row in enumerate(rows):
            bgc = "#FFFFFF" if i % 2 == 0 else BG2
            out_t.append(cell(row[0], w0, bgc, "#26344A"))
            for c in row[1:]:
                out_t.append(cell(c, w1, bgc, "#26344A"))
        out_t.append("</section>")
        return "".join(out_t)

    def hr():
        return "<hr style='border:none;border-top:1px solid %s;margin:22px 0;'/>" % LINE

    # ---------- 正文 ----------
    out = [h1("Where are we?｜把「我们现在在哪」变成一道可以计算的问题")]
    out.append(box("<strong style='color:%s;'>开篇：</strong>这是一个纯数据驱动的金融资产研究网站。"
                   "它背后是 <strong>51 年</strong>的跨资产历史数据库、每周末全量重算的 <strong>60 余项指标</strong>、"
                   "以及一套用机器学习挖掘和检验因子的研究流水线。本篇讲清楚它是什么、每周更新什么；"
                   "投资策略的完整拆解，留给下一篇。" % NAVY))

    out.append(h2("一、投资里最难的问题，不是预测"))
    out.append(para("「明天涨还是跌」没有人能持续答对。但另一个问题可以："
                    "%s——现在是牛市还是熊市？趋势在修复还是在恶化？历史上同样的处境，后来都怎么走。"
                    "Where are we? 只做这一件事：把市场定位从主观感觉，变成可以量化、可以验证的数据。" % emph("「我们现在在哪」")))
    out.append(img("ir_site_home"))
    out.append(src("网站首页：世界地图呈现全球主要资产的周期位置（点击可跳转）"))
    out.append(para("网站目前有三个模块："))
    out.append(table(["模块", "回答的问题"], [
        ["当前观察", "A 股、黄金、白银现在处于什么市场状态？"],
        ["投资策略", "现在该持有什么资产？（指数策略已上线）"],
        ["每周观察", "本周全球市场发生了什么？"],
    ]))

    out.append(h2("二、页面背后，有多少数据在工作"))
    out.append(para("定位页上每一个结论，都不是拍脑袋的判断。以 A 股为例：系统每周对 6 大指数输出牛熊阶段、"
                    "趋势状态和各指标的历史分位——「趋势下行，已持续 9 周，历史平均 15.2 周」，"
                    "每一个数字都来自历史统计："))
    out.append(img("ir_site_pos"))
    out.append(src("A 股当前定位页：阶段判定、指标历史分位、历史相似走势对比"))
    out.append(para("支撑这些页面的是一套研究流水线，几个数字可以说明它的分量："))
    out.append(para("· <strong>51 年跨资产数据库</strong>：黄金、白银现货自 1975 年起，A 股全市场 5000 余只个股自 2005 年起，"
                    "覆盖三轮完整的牛熊周期；框架设计交叉参考了 10 份头部券商金工研报的定价体系。"))
    out.append(para("· <strong>每周全量重算</strong>：每周末收盘后，60 余项候选因子逐一重算对未来收益的预测力（IC），"
                    "通过样本外检验的才能进入评分体系——%s。" % emph("没有通过历史检验的指标，不配参与打分")))
    out.append(para("· <strong>机器学习负责「提出假设」</strong>：系统用在线学习动态评估每个指标在不同市场状态下的有效性"
                    "（失效自动降权），并用遗传规划（GP）算法自动挖掘了 %d 个新因子进入观察名单。"
                    "但机器只负责提出，统计负责否决——所有因子必须通过同一套样本外检验。" % n_gp))
    out.append(para("· <strong>纪律</strong>：全部检验无未来函数、参数先验设定、交易成本已扣除。"
                    "回测好看的策略很多，经得起样本外检验的很少，这个网站只展示后者。"))

    out.append(h2("三、每周更新什么"))
    out.append(para("每周五收盘后，网站固定更新三类内容："))
    out.append(para("· <strong>当前定位</strong>：A 股、黄金、白银的牛熊阶段与趋势状态刷新，指标历史分位更新；"))
    out.append(para("· <strong>策略信号与实盘模拟</strong>：大类资产组合的本周持仓，以及一个按「周五评分、下周一开盘价成交」"
                    "运行的模拟盘——净值逐日更新、成交记录公开，%s；" % emph("真实、可审计、无法修饰")))
    out.append(para("· <strong>《每周观察》</strong>：全球主要资产周度回顾与涨跌归因。"))
    out.append(img("ir_site_alloc"))
    out.append(src("投资策略页：决策信号、回测与实盘净值、六维评分构建"))
    out.append(para("至于策略本身：一套六维评分体系（政策、资金、基本面、技术、情绪、海外）加跨资产轮动，"
                    "十年回测年化 %.1f%%、夏普 %.2f、最大回撤 %.1f%%。"
                    "%s。" % (g["cagr"], g["sharpe"], g["mdd"],
                    emph("它是怎么构建的、历史统计和机器学习各自扮演什么角色，下一篇完整拆解"))))

    out.append(h2("四、写在最后"))
    out.append(para("这个网站不预测明天。它做的是另一件事：用 51 年的历史数据告诉你现在站在哪里、"
                    "历史上同样的位置后来发生了什么——然后每周五收盘后，把最新的答案更新给你。"))
    out.append(cta())
    out.append(hr())
    out.append(box("<strong style='color:%s;'>风险提示：</strong>市场有风险，投资需谨慎。网站所示回测与模拟结果基于历史数据，"
                   "不构成任何投资建议，历史规律不代表未来表现。" % NAVY))
    out.append(src("数据来源：公开行情数据，Where are we? 整理。数据截至 %s。" % asof))

    page = ("<!DOCTYPE html><html lang='zh-CN'><head><meta charset='UTF-8'>"
            "<title>网站介绍 · Where are we?</title></head>"
            "<body style='max-width:677px;margin:24px auto;padding:0 14px;background:#fff;'>"
            "<div style='position:sticky;top:10px;text-align:right;z-index:9;'>"
            "<button id='cpbtn' onclick='copyAll()' style='background:#0A1830;color:#fff;border:0;border-radius:6px;"
            "padding:8px 16px;font-size:13px;cursor:pointer;font-family:%s;'>一键复制全文</button></div>"
            "<div id='article' style='font-family:%s;max-width:100%%;padding:10px 0;'>%s</div>"
            "<script>function copyAll(){var el=document.getElementById('article');"
            "var h=new Blob([el.innerHTML],{type:'text/html'});"
            "var t=new Blob([el.innerText],{type:'text/plain'});"
            "navigator.clipboard.write([new ClipboardItem({'text/html':h,'text/plain':t})]).then(function(){"
            "document.getElementById('cpbtn').textContent='已复制，去公众号粘贴 ✓';});}</script>"
            "</body></html>" % (FF, FF, "".join(out)))
    open(os.path.join(WEB, "report_intro.html"), "w", encoding="utf-8").write(page)
    print("介绍文章 V3 → web/report_intro.html（%.1f KB）" % (len(page) / 1024))


if __name__ == "__main__":
    main()
