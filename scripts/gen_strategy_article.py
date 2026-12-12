# -*- coding: utf-8 -*-
"""生成《指数策略构建》公众号文章（券商金工研报风格）→ web/report_strategy.html
排版规则：大标题 16、标题/正文 15、表格 14、无缩进、全 section 标签、一键复制。
数字口径：web/sixdim.js（asof 2026-12-09）、web/factorlab.js（asof 2026-12-08）、
web/alloc.js（asof 2026-12-11），与 src/build_indexsix.py / build_factor_factory.py / build_alloc.py 一致。
"""
import os

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "report_strategy.html")
F = "'PingFang SC','Hiragino Sans GB','Microsoft YaHei',sans-serif"
INK, SUB, BLUE, FAINT, BG = "#0A1830", "#26344A", "#1E4FD8", "#8A97A8", "#F5F8FC"


def sec(inner, m="10px 0", size="15px", color=SUB, weight="400", extra=""):
    return ("<section style='margin:%s;font-size:%s;color:%s;font-weight:%s;line-height:1.8;"
            "font-family:%s;%s'>%s</section>" % (m, size, color, weight, F, extra, inner))


def h1(t):
    return sec(t, m="26px 0 10px", size="15px", color=INK, weight="700")


def h2(t):
    return sec(t, m="18px 0 6px", size="15px", color=INK, weight="700")


def p(t):
    return sec(t)


def quote(t, label="摘要"):
    return ("<section style='margin:16px 0;padding:12px 14px;background-color:%s;border-left:3px solid #2F6BFF;"
            "font-size:14px;color:#3A4A5E;line-height:1.8;font-family:%s'><strong style='color:%s;'>%s：</strong>%s</section>"
            % (BG, F, INK, label, t))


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
# ===================== 标题与摘要 =====================
S.append(sec("策略构建系列之一｜六维状态评分 × 跨资产截面轮动：一个指数配置框架的完整拆解",
             m="0 0 16px", size="16px", color=INK, weight="700", extra="text-align:center;"))
S.append(sec("——基于 11 资产池、22 项快频指标与 66 个候选因子的双层决策体系", m="0 0 14px",
             size="13px", color=FAINT, extra="text-align:center;"))
S.append(quote(
    "本文完整拆解「Where are we?」指数策略的构建方案。<strong>框架层面</strong>，策略分为两层："
    "第一层（L1）由六维状态评分决定 A 股仓位，第二层（L2）在 11 个资产的池子里做截面轮动、持有得分最高的 2 个。"
    "<strong>结果层面</strong>，近 10 年回测年化收益 15.4%、夏普比率 1.41、最大回撤 −12.9%，"
    "同期沪深300 年化 1.3%、回撤 −45.6%；全部参数先验设定，无样本内拟合，双边万五成本已扣。"
    "<strong>机制层面</strong>，评分体系背后有一座「因子工厂」：66 个候选因子每周重新检验，"
    "通过四重标准的 14 个「挑战者」以半权重进入评分观察，失效指标自动降权至零——体系因此具备自我新陈代谢能力。"))

# ===================== 一、框架总览 =====================
S.append(h1("一、框架总览：一个仓位问题，一个标的问题"))
S.append(p("指数配置的决策可以解耦为两个相对独立的子问题：<strong>做多少</strong>与<strong>买什么</strong>。"
           "前者是仓位择时，后者是截面选择。我们的处理是："))
S.append(p("· <strong>L1 仓位层</strong>：以沪深300 为标的，用六维状态评分体系输出周度分数，"
           "经分级闸门映射为权益仓位（满仓 / 减半 / 清零三档）；清出的权益仓位转入短融ETF（类现金）；<br>"
           "· <strong>L2 标的层</strong>：对 7 个 A 股宽基指数 + 黄金 + 10 年国债 + 纳指 + 白银共 11 个资产做截面打分，"
           "每周持有得分最高的 2 个、各 50% 权重；A 股资产同时受 L1 闸门约束，池内其余资产不受影响。"))
S.append(p("决策链条为：每周五收盘后更新全部指标 → 六维评分与截面打分同步重算 → 生成目标持仓 → "
           "下周一开盘价执行。信号滞后 1 周，全流程无未来函数。"))

# ===================== 二、L1 六维评分 =====================
S.append(h1("二、L1：六维状态评分体系"))
S.append(h2("2.1 指标体系：22 项快频指标"))
S.append(p("评分体系覆盖政策、资金、基本面、技术、情绪、海外六个维度，共 22 项周频指标。"
           "指标选取原则有二：一是每个指标必须有清晰的经济学含义，二是方向必须由先验理论给定，不允许由数据反推。"
           "六个维度的指标构成如下（挑战者 = 经因子工厂检验、以半权重进入评分的候选因子）："))
S.append(p("<strong style='color:%s'>政策面 POL：</strong>政策事件脉冲 pol_f（+）。"
           "人工维护的政策事件库按方向赋值（资金面/国家队/高层定调/里程碑 +1.0，制度 +0.6，监管表态 +0.3，"
           "执法 −1.0），经 8 周半衰指数衰减成连续脉冲，再乘以指数对政策的滚动敏感度（beta）。" % INK))
S.append(p("<strong style='color:%s'>资金面 CAP：</strong>ETF 份额 4 周变化 share4（+）；"
           "成交额/市值 4 周变化（+，挑战者）；融资余额 4 周变化（−，挑战者）；主力资金净流入（+，挑战者）；"
           "IF 基差率（−，挑战者）；M1−M2 剪刀差 12 个月变化（+，挑战者）。"
           "份额变化是申购赎回与国家队行为的直接代理；基差、PCR、两融等衍生指标从期货与期权市场提取预期信息；"
           "宏观流动性因子按披露滞后 3 周保守处理。" % INK))
S.append(p("<strong style='color:%s'>基本面 BAS：</strong>指数真实 PE pe_f（−）。"
           "Tushare 指数估值周频更新；中证2000 无官方估值，退回价格长期分位代理。" % INK))
S.append(p("<strong style='color:%s'>技术面 TEC：</strong>13 周动量 mom13（+）；价格/52 周均线 ma52（+）；"
           "13 周已实现波动 vol13（−）；距 3 年高点 dd156（+）。经典趋势与位置指标，"
           "动量在 39—52 周窗口处于稳健平台区（详见 4.3 稳健性）。" % INK))
S.append(p("<strong style='color:%s'>情绪面 SEN：</strong>ETF 成交额 4 周/52 周 amt4（−）；"
           "20 日上涨天数占比 up20（+）；5 日反转 rev5（−）；低价股占比（+，挑战者）；"
           "成交集中度 4 周变化（+，挑战者）；净涨停家数（−，挑战者）；期权持仓量 PCR（+，挑战者）。"
           "放量与过热反向、弱势出清正向；低价股占比刻画投机情绪冰点；集中度变化刻画资金抱团松动。" % INK))
S.append(p("<strong style='color:%s'>海外面 GLB：</strong>全球风险因子 glb_f（−）。"
           "10Y TIPS 实际利率、广义美元指数、VIX、Baa−10Y 信用利差四项合成 risk-off 因子，"
           "乘以指数 104 周滚动 beta（截断至 0.2—1.2）。" % INK))
S.append(h2("2.2 标准化与市场状态划分"))
S.append(p("每项指标做 156 周滚动分位标准化，映射至 [−1, +1] 后乘方向符号，分数越高越看多。"
           "在此基础上，用指数自身价格划分市场状态：13 周收益超过 ±3% 判为上涨/下跌，其余为震荡；"
           "若 13 周波动处于 156 周分位的 80% 以上，则无论涨跌一律判为高波动。"))
S.append(h2("2.3 分状态自适应权重：让历史决定每个指标说多少话"))
S.append(p("不同指标在不同市场状态下的预测力差异极大——例如动量在趋势市有效、在震荡市失效。"
           "我们不做全局固定权重，而是按状态分别估计：<strong>每 4 周</strong>，取当时可见的全部历史，"
           "在当前状态下计算每个指标对未来 4 周收益的 Spearman 秩相关系数（IC），"
           "权重设为 max(IC − 0.02, 0)——即 IC 低于 0.02 视为无预测力、权重归零；"
           "状态下样本不足 30 周的指标不参与。若某状态下所有指标权重为零，回退为该时点可用指标等权。"))
S.append(p("两个细节决定了这套权重是「样本外」的：其一，权重估计用扩展窗口（expanding），"
           "每周只使用当时之前的数据；其二，IC 的预测期限与决策期限一致（4 周），"
           "且权重赋值后再滞后使用。维度内部按该权重加权平均，维度之间等权合成总分。"
           "当前沪深300 快频评分对未来 4 周收益的滚动 IC 为 0.36，规则回测（评分≥0 持有）年化 10.9%、夏普 1.05。"))
S.append("<img src='report_assets/ir_strat_radar.png' style='max-width:100%;display:block;margin:10px 0;'/>")
S.append(cap("图 1：六维评分雷达与当前状态（截至 2026-12-09：周度评分 −0.32，状态「回落」）"))
S.append(h2("2.4 分级闸门：满仓、减半、清零"))
S.append(p("评分到仓位的映射刻意做成三档而非硬开关：评分 ≥0 满仓权益；−0.5 至 0 之间减半；低于 −0.5 清零。"
           "分档的逻辑是评分在零附近的信噪比最低，减半而非清仓可以减少误伤——回测显示分级闸门比硬清零"
           "夏普更高（1.41 对 1.32 的满仓对照见表 2）。清出的权益仓位转入短融ETF 计息，"
           "黄金、国债、纳指等非 A 股资产不受闸门影响。"))
S.append(p("闸门的历史表现：10 年仅触发 2 次转空、累计空仓 85 周；转空后 13 周沪深300 中位收益 −2.5%"
           "（55% 概率下跌），转多后中位 +2.9%（64% 概率上涨）；空仓期累计避开 16.6% 的下跌。"))

# ===================== 三、因子工厂 =====================
S.append(h1("三、因子工厂：候选因子的产生、检验与准入"))
S.append(p("评分体系的有效性取决于指标池质量。我们建立了一条与打分主链路解耦的因子生产线，"
           "负责持续提出候选因子、用统一标准检验、合格者进入评分观察。这座工厂的三个要点是："
           "候选来源足够多元、检验标准足够苛刻、准入节奏足够保守。"))
S.append(h2("3.1 候选来源：人工、遗传规划与宏观数据三路并进"))
S.append(p("· <strong>人工量价因子</strong>：覆盖动量（4/13/26/52 周）、反转、波动（水平与相对变化）、"
           "均线偏离、距高点/低点、上涨天数占比、偏度、最大日收益、量价相关性、ETF 份额与成交额变化、"
           "PE/PB 及其变化率等 40 余个，方向由先验给定；<br>"
           "· <strong>GP 遗传规划因子</strong>：以时序算子（均值、标准差、差分等）在原始变量上自动搜索表达式，"
           "共测试 1,898 个，8 个通过检验进入候选池。以 gp_1 为例："
           "「ts_mean(ts_std(中证500距3年高点 × 创业板指PE分位, 52), 52)」——跨指数的波动耦合项，"
           "全样本 IC 0.28、样本外 IC 0.33；<br>"
           "· <strong>AFG 宏观因子</strong>：M1−M2 剪刀差、M1 同比、政府债融资 12 个月滚动和（财政发力强度）、"
           "PPI 上下游剪刀差（盈利前瞻）。月频数据按披露滞后 3 周保守移位，避免使用尚未公开的信息。"))
S.append(h2("3.2 检验标准：四重门槛，缺一淘汰"))
S.append(p("每个候选因子跨 6 个指数统一检验：<strong>①</strong> 全样本 IC ≥ 0.03（与未来 4/13 周收益的秩相关）；"
           "<strong>②</strong> ICIR ≥ 0.15（IC 均值/标准差，衡量稳定性）；"
           "<strong>③</strong> 近 2 年样本外 IC 不塌缩；"
           "<strong>④</strong> 对 13 周动量正交化后的增量 IC ≥ 0.01（拒绝与动量重复的「伪新因子」）。"
           "6 项检查通过 4 项以上方有准入资格。"))
S.append(h2("3.3 准入分级：挑战者半权重观察"))
S.append(p("当前 66 个候选因子的检验分布为：<strong>14 个挑战者、42 个观察、10 个淘汰</strong>。"
           "挑战者进入六维评分体系但权重乘以 0.5，先观察、后转正；观察名单继续跟踪；"
           "淘汰因子归档留痕。同样重要的是退出机制：评分体系内的指标每周重算滚动 IC，"
           "26 周 IC 均值跌破 0.01 的指标标记失效、权重经 2.3 节的机制自动归零——"
           "体系的新陈代谢是双向的。"))
S.append(table(
    ["挑战者因子", "维度", "IC(4周)", "IC(13周)", "ICIR", "近2年OOS", "增量IC"],
    [["M1−M2 剪刀差变化", "资金", "0.22", "0.34", "0.63", "0.21", "0.26"],
     ["M1 同比变化", "资金", "0.20", "0.30", "0.55", "0.10", "0.24"],
     ["财政发力强度", "政策", "0.19", "0.42", "0.46", "0.28", "0.22"],
     ["gp_2（量价二阶差分）", "GP", "0.20", "0.22", "1.56", "0.04", "0.20"],
     ["gp_1（跨指波动耦合）", "GP", "0.19", "0.34", "0.91", "0.15", "0.21"],
     ["gp_5（动量−位置合成）", "GP", "0.19", "0.25", "0.83", "0.19", "0.19"],
     ["gp_7", "GP", "0.18", "0.14", "1.14", "0.47", "0.20"],
     ["成交集中度变化", "情绪", "0.14", "0.04", "0.86", "0.25", "0.16"],
     ["成交额/市值变化", "情绪", "0.12", "−0.04", "0.82", "0.23", "0.12"],
     ["主力资金净流入", "资金", "0.11", "0.12", "1.24", "0.17", "0.10"],
     ["gp_6", "GP", "0.09", "0.07", "0.81", "0.12", "0.09"],
     ["5 日 ROC 偏离", "情绪", "0.08", "−0.02", "0.71", "0.10", "0.08"],
     ["成交额 13 周比", "情绪", "0.08", "0.12", "0.31", "0.07", "0.09"],
     ["低价股占比", "情绪", "0.07", "0.06", "1.23", "0.20", "0.06"]],
    ["30%", "10%", "12%", "12%", "11%", "13%", "12%"]))
S.append(cap("表 1：14 个挑战者因子的检验结果（截至 2026-12-08；IC 为未来收益秩相关系数，OOS 为近 2 年样本外）"))

# ===================== 四、L2 截面轮动 =====================
S.append(h1("四、L2：跨资产截面轮动"))
S.append(h2("4.1 资产池与打分"))
S.append(p("L2 在 7 个 A 股宽基指数、黄金ETF、10 年国债ETF、纳指ETF、白银现货共 11 个资产中选 2 个。"
           "短融ETF 仅作为现金替代工具，不进打分池——零波动资产一旦入池，低波因子会令其霸榜。"))
S.append(p("打分用 4 个先验特征：<strong>52 周相对强度</strong>（12 个月涨幅的池内分位）、"
           "<strong>距 3 年高点</strong>、<strong>13 周波动</strong>（低波优先）、"
           "<strong>PE 分位</strong>（仅股指，便宜优先）。每周对四项做截面 z 分标准化后等权合成，"
           "至少 3 项特征有效才参与排序；债券与商品无 PE，自动按其余三项评分。"))
S.append(h2("4.2 组合规则与换手控制"))
S.append(p("每周持有得分最高的 2 个资产、各 50%；设排名缓冲带——已持有资产跌出前 4 名才换出，"
           "以排名噪声换取换手下降。实际年化换手 1.9 倍，双边万五成本下年化拖累约 0.19%。"
           "截面有效性以 rank IC 度量：配置分与未来 4 周收益的秩相关，全样本 0.106、近 2 年 0.124。"))
S.append(h2("4.3 参数稳健性"))
S.append(p("唯一需要设定的参数是动量窗口。我们对 13—52 周做全窗口检验：39—52 周为平台区"
           "（夏普 0.81—0.83，区间内参数怎么取结果都差不多），13 周短窗口与 RSI 变体明显更差。"
           "取平台区而非极值点的意义在于：极值是拟合出来的，平台是先验理论站得住的证明。"
           "这也是整条回测链路的纪律——<strong>所有参数先验设定，不做任何样本内优化</strong>。"))

# ===================== 五、回测 =====================
S.append(h1("五、回测结果：2016.12—2026.12"))
S.append(table(
    ["组合", "年化收益", "夏普", "最大回撤", "年化波动", "Sortino", "月度胜率"],
    [["本建议（Top2×闸门）", "+15.4%", "1.41", "−12.9%", "10.5%", "2.03", "73%"],
     ["满仓轮动（无闸门）", "+15.3%", "1.32", "−13.6%", "11.3%", "1.95", "—"],
     ["7 股指等权", "+0.6%", "0.13", "−42.6%", "20.3%", "0.20", "—"],
     ["沪深300", "+1.3%", "0.16", "−45.6%", "17.5%", "0.25", "—"]],
    ["26%", "13%", "10%", "13%", "13%", "12%", "13%"]))
S.append(cap("表 2：近 10 年回测对比（双边万五已扣，信号滞后 1 周）"))
S.append(p("三个值得注意的细节。其一，闸门对收益的贡献体现在回撤而非收益——满仓与带闸门版本年化几乎相同，"
           "但 2018 与 2024 两轮下跌中空仓期把最大回撤从 −13.6% 压到 −12.9%、最长水下期从 101 周缩到 60 周。"
           "其二，策略月度胜率 73%，但 rank IC 只有 0.106——收益不来自单点预测，来自「弱优势 × 高频率 × 严纪律」。"
           "其三，把十年累计收益按资产拆开：黄金 +46.7%、纳指 +41.1%、创业板指 +18.6%、白银 +16.4%、国债 +12.7%，"
           "A 股资产合计贡献不足一半——<strong>这正是池子设计的初衷：A 股走弱时，资金有地方可去</strong>。"))
S.append("<img src='report_assets/ir_strat_perf.png' style='max-width:100%;display:block;margin:10px 0;'/>")
S.append(cap("图 2：近 10 年净值对照（深蓝为本建议，灰线为 7 股指等权，下方为回撤曲线）"))

# ===================== 六、实盘 =====================
S.append(h1("六、实盘模拟：从回测到可审计"))
S.append(p("回测可以被修饰，实盘不能。2026-12-07 起，策略按「周五收盘后打分、下周一开盘价成交」运行公开模拟盘："
           "本金 100 万元，净值逐日更新，每笔成交记录可查。截至本周（12-11）净值 0.9984（−0.16%），"
           "持仓国债ETF 50.1% + 纳指ETF 49.9%——A 股六维评分 −0.34、本期未入选，仓位按规则在债券与海外权益中。"))

# ===================== 七、局限 =====================
S.append(h1("七、局限性"))
S.append(p("· 样本仅 10 年：覆盖 A 股三轮牛熊，但池内海外资产与白银的历史更短，极端行情的检验不充分；<br>"
           "· rank IC 0.106 属「弱而稳」级别，策略赚的是纪律与分散的钱，单一周度的信号意义有限；<br>"
           "· 黄金贡献近半：过去十年是贵金属长牛，若黄金进入长期熊市，收益中枢将系统性下移；<br>"
           "· 政策事件库依赖人工维护，存在覆盖不全与归类偏差；<br>"
           "· 全部检验无未来函数、参数先验、成本已扣，但历史规律不代表未来表现。"))

S.append("<hr style='border:none;border-top:1px solid #E5EBF3;margin:22px 0;'/>")
S.append(quote("市场有风险，投资需谨慎。本文所示回测与模拟结果基于历史数据，不构成任何投资建议，"
               "历史规律不代表未来表现。", label="风险提示"))
S.append(cap("数据来源：公开行情数据，Where are we? 整理。六维评分截至 2026-12-09，因子检验截至 2026-12-08，"
             "回测区间 2016-12 至 2026-12。"))
S.append("<div style='margin:20px 0;padding:16px;background-color:%s;border-radius:8px;text-align:center;"
         "font-family:%s'><div style='font-size:13px;color:#9DB8FF;letter-spacing:.2em;margin-bottom:6px;'>策略每周更新</div>"
         "<a href='https://asset-cycle-atlas.pages.dev' style='font-size:19px;font-weight:700;color:#FFFFFF;"
         "text-decoration:none;letter-spacing:.02em;'>asset-cycle-atlas.pages.dev</a>"
         "<div style='font-size:12px;color:#8A97A8;margin-top:6px;'>每周五收盘后更新评分与持仓</div></div>" % (INK, F))

html = ("<!DOCTYPE html><html lang='zh-CN'><head><meta charset='UTF-8'>"
        "<title>指数策略构建 · Where are we?</title></head>"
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

with open(OUT, "w", encoding="utf-8") as f:
    f.write(html)
print("→ %s（%.0f KB）" % (OUT, os.path.getsize(OUT) / 1024))
