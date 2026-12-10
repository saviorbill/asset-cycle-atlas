# -*- coding: utf-8 -*-
"""生成《指数策略全拆解》公众号文章 → web/report_strategy.html
排版规则：大标题 16、标题/正文 15、表格 14、无首行缩进、全 section 标签、一键复制。
数字口径：web/alloc.js（asof 2026-12-11），与 src/build_alloc.py 一致。
"""
import os

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "report_strategy.html")
F = "'PingFang SC','Hiragino Sans GB','Microsoft YaHei',sans-serif"
INK, SUB, BLUE, FAINT, BG = "#0A1830", "#26344A", "#1E4FD8", "#8A97A8", "#F5F8FC"


def sec(inner, m="10px 0", size="15px", color=SUB, weight="400", extra=""):
    return ("<section style='margin:%s;font-size:%s;color:%s;font-weight:%s;line-height:1.8;"
            "font-family:%s;%s'>%s</section>" % (m, size, color, weight, F, extra, inner))


def h2(t):
    return sec(t, m="26px 0 10px", size="15px", color=INK, weight="700")


def p(t):
    return sec(t)


def quote(t):
    return ("<section style='margin:16px 0;padding:12px 14px;background-color:%s;border-left:3px solid #2F6BFF;"
            "font-size:14px;color:#3A4A5E;line-height:1.7;font-family:%s'><strong style='color:%s;'>导语：</strong>%s</section>"
            % (BG, F, INK, t))


def cap(t):
    return sec(t, m="6px 0 0", size="13px", color=FAINT)


def table(headers, rows, widths):
    cells = []
    for i, htext in enumerate(headers):
        cells.append("<section style='display:inline-block;vertical-align:top;width:%s;padding:8px 10px;"
                     "background-color:%s;color:#FFFFFF;font-size:14px;line-height:1.6;box-sizing:border-box;"
                     "font-weight:700;font-family:%s'>%s</section>" % (widths[i], INK, F, htext))
    for r, row in enumerate(rows):
        bg = "#FFFFFF" if r % 2 == 0 else BG
        for i, c in enumerate(row):
            bold = "700" if i == 0 else "400"
            color = INK if i == 0 else SUB
            cells.append("<section style='display:inline-block;vertical-align:top;width:%s;padding:8px 10px;"
                         "background-color:%s;color:%s;font-size:14px;line-height:1.6;box-sizing:border-box;"
                         "font-weight:%s;font-family:%s'>%s</section>" % (widths[i], bg, color, bold, F, c))
    return ("<section style='margin:14px 0;border:1px solid #E5EBF3;'>" + "".join(cells) + "</section>")


S = []
S.append(sec("Where are we?｜指数策略全拆解：11 个资产、4 个因子、一道闸门",
             m="0 0 20px", size="16px", color=INK, weight="700", extra="text-align:center;"))
S.append(quote("上一篇介绍了这个网站在做什么。本篇把「指数策略」完整拆开：它买什么、怎么打分、"
               "什么时候空仓、回测数字可不可信。先给结论——近 10 年年化 <strong>15.4%</strong>、"
               "夏普 <strong>1.41</strong>、最大回撤 <strong>−12.9%</strong>"
               "（同期沪深300 年化 1.3%、回撤 −45.6%）。所有参数先验设定、无样本内拟合、双边万五成本已扣。"))

S.append(h2("一、这套策略解决什么问题"))
S.append(p("它不预测任何一个指数的涨跌，只回答两个更简单的问题：<strong style='color:%s;'>股票仓位做多少</strong>"
           "（A股闸门），和<strong style='color:%s;'>资金具体买什么</strong>（11 个资产里选 2 个）。"
           "前者叫择时，后者叫截面轮动——后者比前者稳定得多，因为「谁相对更强」比「明天涨不涨」容易回答。"
           % (BLUE, BLUE)))
S.append(p("这条截面排序链路的有效性用 rank IC 检验：配置分与未来 4 周收益的秩相关系数，全样本 "
           "<strong>0.106</strong>，近 2 年 <strong>0.124</strong>。不是惊人的数字，但它是「弱而稳」——"
           "单周预测力有限，靠分散和纪律赚期望。"))

S.append(h2("二、资产池：11 个候选资产"))
S.append(p("股票只占池子的一部分。这是设计意图：<strong>A 股不是永远值得持有的资产</strong>，"
           "当股票全线走弱时，资金要去的是与 A 股低相关、自身又有趋势的地方。"))
S.append(table(
    ["类别", "资产", "池内角色"],
    [["A 股宽基（7 个）", "沪深300 / 上证50 / 创业板指 / 科创50 / 中证500 / 1000 / 2000", "权益主力，互相轮动"],
     ["商品", "黄金ETF（518880）、白银现货", "避险与通胀敞口，与 A 股低相关"],
     ["债券", "10 年国债ETF（511260）", "利率久期≈8 年，股票熊市的主要承接"],
     ["海外权益", "纳指ETF（513100）", "唯一纳入的海外股指，全球科技动量"],
     ["现金工具", "短融ETF（511360）", "只做现金替代，不进打分池，避免零波动霸榜"]],
    ["22%", "53%", "25%"]))
S.append(p("池子不是拍脑袋定的：标普500、白银等候选资产都做过增量评估——标普与纳指高度重叠、"
           "增量为零故未纳入；白银经 2026-12-06 对比回测（夏普 +0.11）后入池。"))

S.append(h2("三、打分：4 个因子，全部来自先验"))
S.append(p("每周五收盘后，对 11 个资产逐一计算 4 个特征，方向全部来自经典理论，<strong>一个参数都不拟合</strong>："))
S.append(p("· <strong>52 周相对强度</strong>：12 个月涨幅在池内的分位（动量因子，权重最高的事实贡献者）；<br>"
           "· <strong>距 3 年高点</strong>：越接近历史高点分越高（趋势位置）；<br>"
           "· <strong>13 周波动</strong>：波动越低分越高（低波异象）；<br>"
           "· <strong>PE 分位</strong>：越便宜分越高（仅股指适用；债/金无 PE 自动剔除）。"))
S.append(p("四个特征每周做截面 z 分标准化后等权合成，至少 3 个特征有效才参与排序。"))
S.append(p("参数怎么定的？以动量窗口为例：39—52 周是「平台区」（夏普 0.81—0.83，怎么取都差不多），"
           "13 周短窗口和 RSI 明显更差——<strong style='color:%s;'>选先验理论 + 检验平台区，"
           "而不是网格搜索最大值</strong>。这是整条回测没有样本内成分的原因。" % BLUE))

S.append(h2("四、组合构建：Top2 等权 + 缓冲带"))
S.append(p("每周得分最高的 2 个资产各持 50%。为避免排名噪声带来的过度交易，加了「缓冲带」："
           "<strong>已持有的资产跌出前 4 名才换出</strong>。这个设计把年化换手压到 "
           "<strong>1.9 倍</strong>，双边万五成本下年化拖累仅约 0.19%。信号滞后 1 周执行，杜绝未来函数。"))

S.append(h2("五、A股闸门：六维评分决定股票仓位"))
S.append(p("第二个子问题「做多少」由网站的六维评分体系回答：政策、资金、基本面、技术、情绪、海外六个维度，"
           "156 周滚动分位标准化，并按市场状态（上涨/下跌/震荡/高波动）对指标自适应加权——"
           "<strong>历史上在哪个状态失效的指标，权重自动归零</strong>。"))
S.append(p("闸门是分级而非硬开关：沪深300 快频评分 <strong>≥0 满仓权益；−0.5~0 减半；&lt;−0.5 清零</strong>。"
           "清出的权益仓位转短融ETF（类现金），黄金、国债、纳指<strong>不受闸门影响</strong>——"
           "组合始终作为一个整体运作，而不是简单的「全仓/空仓」。"))
S.append(p("这套闸门 10 年只转空 2 次、累计 85 周：转空后 13 周沪深300 中位 "
           "<strong>−2.5%%</strong>（55%% 概率下跌），转多后中位 <strong>+2.9%%</strong>（64%% 概率上涨），"
           "空仓期累计避开 <strong>16.6%%</strong> 的下跌。截至本周（12-11），A股评分 −0.34、本期未入选，"
           "组合持有<strong style='color:%s;'>国债ETF + 纳指ETF 各半</strong>。" % BLUE))
S.append("<img src='report_assets/ir_strat_hero.png' style='max-width:100%;display:block;margin:10px 0;'/>")
S.append(cap("策略页结论区：当前持仓、A股信号与回测核心指标"))

S.append(h2("六、十年回测：数字说话"))
S.append(table(
    ["组合", "年化", "夏普", "最大回撤", "年化波动", "Sortino"],
    [["本建议（带A股闸门）", "+15.4%", "1.41", "−12.9%", "10.5%", "2.03"],
     ["满仓轮动（无闸门）", "+15.3%", "1.32", "−13.6%", "11.3%", "1.95"],
     ["7 股指等权", "+0.6%", "0.13", "−42.6%", "20.3%", "0.20"],
     ["沪深300", "+1.3%", "0.16", "−45.6%", "17.5%", "0.25"]],
    ["30%", "14%", "14%", "16%", "13%", "13%"]))
S.append(p("月度胜率 <strong>73%</strong>；最长水下期 60 周（同期 7 股指等权 198 周、沪深300 304 周）。"
           "同样的十年，等权基准几乎没赚钱，而策略把回撤控制在 −13% 以内——差距主要来自两件事："
           "不抱单一资产，以及熊市里真的空仓。"))
S.append("<img src='report_assets/ir_strat_perf.png' style='max-width:100%;display:block;margin:10px 0;'/>")
S.append(cap("近 10 年净值与基准对照；灰线为 7 股指等权，下方为回撤曲线"))
S.append(p("把十年累计收益拆开看更有意思：黄金贡献 +46.7%、纳指 +41.1%、创业板指 +18.6%、白银 +16.4%、"
           "国债 +12.7%。<strong>一半以上的收益来自非 A 股资产</strong>——这不是缺陷，正是设计意图："
           "A 股走弱时，池子里总有别的地方在涨。"))

S.append(h2("七、从回测到实盘：一个可审计的模拟盘"))
S.append(p("回测可以被修饰，实盘不能。2026-12-07 起，策略按「周五收盘后打分、下周一开盘价成交」"
           "运行一个公开模拟盘：本金 100 万，净值逐日更新，每笔成交记录可查。"
           "截至本周净值 0.9984（−0.16%），持仓国债ETF 50.1% + 纳指ETF 49.9%。"))

S.append(h2("八、诚实的局限清单"))
S.append(p("· 样本只有 10 年：覆盖 A 股三轮牛熊，但池内海外资产与白银的历史更短；<br>"
           "· rank IC 0.106 属于「弱而稳」，它赚的是纪律和分散的钱，不是预言的钱；<br>"
           "· 黄金贡献近半：过去十年是贵金属长牛，若黄金进入长期熊市，收益中枢会下移；<br>"
           "· 全部检验无未来函数、参数先验、成本已扣——但历史规律不代表未来表现。"))

S.append(sec("这个策略没有秘密武器。它只是把三件普通的事做到极致：用先验理论选股、用历史统计决定仓位、"
             "用公开记录约束自己。每周五收盘后，最新一期的打分和持仓会更新在网站上——答案公开，对错可查。",
             m="10px 0"))
S.append("<div style='margin:20px 0;padding:16px;background-color:%s;border-radius:8px;text-align:center;"
         "font-family:%s'><div style='font-size:13px;color:#9DB8FF;letter-spacing:.2em;margin-bottom:6px;'>立即体验</div>"
         "<a href='https://asset-cycle-atlas.pages.dev' style='font-size:19px;font-weight:700;color:#FFFFFF;"
         "text-decoration:none;letter-spacing:.02em;'>asset-cycle-atlas.pages.dev</a>"
         "<div style='font-size:12px;color:#8A97A8;margin-top:6px;'>每周五收盘后更新数据与评分</div></div>" % (INK, F))
S.append("<hr style='border:none;border-top:1px solid #E5EBF3;margin:22px 0;'/>")
S.append(quote("市场有风险，投资需谨慎。本文所示回测与模拟结果基于历史数据，不构成任何投资建议，"
               "历史规律不代表未来表现。".replace("导语：", "")))
S.append(cap("数据来源：公开行情数据，Where are we? 整理。回测区间 2016-12 至 2026-12，数据截至 2026-12-11。"))

html = ("<!DOCTYPE html><html lang='zh-CN'><head><meta charset='UTF-8'>"
        "<title>指数策略全拆解 · Where are we?</title></head>"
        "<body style='max-width:677px;margin:24px auto;padding:0 14px;background:#fff;'>"
        "<div style='position:sticky;top:10px;text-align:right;z-index:9;'>"
        "<button id='cpbtn' onclick='copyAll()' style='background:#0A1830;color:#fff;border:0;border-radius:6px;"
        "padding:8px 16px;font-size:13px;cursor:pointer;font-family:%s;'>一键复制全文</button></div>"
        "<div id='article' style='font-family:%s;max-width:100%%;padding:10px 0;'>%s</div>"
        "<script>function copyAll(){var el=document.getElementById('article');"
        "var h=new Blob([el.innerHTML],{type:'text/html'});var t=new Blob([el.innerText],{type:'text/plain'});"
        "navigator.clipboard.write([new ClipboardItem({'text/html':h,'text/plain':t})]).then(function(){"
        "document.getElementById('cpbtn').textContent='已复制，去公众号粘贴 ✓';});}</script></body></html>"
        % (F, F, "".join(S)))

# 风险提示块不应带"导语："前缀
html = html.replace("<strong style='color:#0A1830;'>导语：</strong>市场有风险", "<strong style='color:#0A1830;'>风险提示：</strong>市场有风险")

with open(OUT, "w", encoding="utf-8") as f:
    f.write(html)
print("→ %s（%.0f KB）" % (OUT, os.path.getsize(OUT) / 1024))
