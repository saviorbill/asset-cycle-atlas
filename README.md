# Where are we? · 大类金融资产周期复盘

[![CI](https://github.com/saviorbill/asset-cycle-atlas/actions/workflows/ci.yml/badge.svg)](https://github.com/saviorbill/asset-cycle-atlas/actions/workflows/ci.yml)
[![Deploy](https://github.com/saviorbill/asset-cycle-atlas/actions/workflows/pages.yml/badge.svg)](https://github.com/saviorbill/asset-cycle-atlas/actions/workflows/pages.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> **现在，各类金融资产走到了周期的哪一步？**

用同一套框架回答这个问题：**状态识别 → 概率预测 → 历史对照 → 验证复盘**。
把「宏观 · 中观 · 微观 · 行情 · 交易行为」对齐到同一条时间轴上，还原周期形成与反转的完整机制。

**在线访问**：<https://saviorbill.github.io/asset-cycle-atlas/>

![首页 · 全球市场](web/preview-home.png)

---

## 当前进度

| 资产 | 状态 | 内容 |
|---|---|---|
| **A股** | ✅ 已上线 | 当前定位 · 指数策略（7 大指数） |
| 美股 / 日股 | ⏳ 未上线 | 数据与页面在建设中 |
| 黄金 / 原油 / 比特币 | ⏳ 未上线 | 同上 |

> 首页的全球市场地图已能看到 14 个主要股指 + 4 种商品今年的涨跌幅（标普500、纳斯达克、日经225、富时100、德国DAX、沪深300、恒生、台湾加权、韩国综合、印度SENSEX、新加坡STI、ASX200、IBOVESPA、S&P/TSX 等），作为全球对照背景。

---

## 能看到什么

### 首页 · 全球市场 + 研究框架

- **全球市场地图**：14 个主要股指 + 黄金/白银/布伦特原油/比特币 今年的涨跌幅，一眼看清「哪里在涨、哪里在跌」
- **研究框架**：AI 研究引擎驱动的四步法 —— 状态识别 / 概率预测 / 历史对照 / 验证复盘

### A股 · 当前定位

![A股 · 当前定位](web/preview-ashare.png)

一屏回答三个问题：

1. **现在是什么状态？**
   - 牛 / 熊 / 震荡市 + 子状态（如「趋势下行」「底部修复」）
   - 已持续多久 vs 历史平均持续期（含 50% 分位带）
   - 一句人话结论（倾向防御还是可以持股）

2. **和历史上哪一段像？**
   - 历史同期对比：同阶段的历史段数、平均持续、段内平均涨跌、最深回撤、之后半年的中位表现
   - 历轮同类区间走势叠加图
   - 相似形态对比：找历史上形态最像的区间，看它们后续怎么走，并回答「形态匹配到底有没有用」（形态相似段 vs 只看「同处于熊市」的增量对比）

3. **各个指标现在处在历史什么位置？**
   - 估值 PE、动量、位置、波动、成交热度、杠杆资金 —— 近 10 年分位 + 偏高/偏低标注
   - 判定滞后说明：顶/底判定滞后 4–8 周、切换需连续 2 周确认

### A股 · 指数策略

- 大类资产周频轮动：当前建议（持有 / 空仓）与持仓
- 各指数/ETF 的相对强弱排名
- 近 2 年持仓历史与近 10 年统计

### 每周观察报告

除交互式网站外，还会生成一份「研报风」周报：

- [`web/report_weekly.html`](web/report_weekly.html) —— 完整研报版
  （① 全球资产本周变动 21 项 / ② 当前定位 / ③ 配置策略与净值回撤）
- [`web/report_weekly_mp.html`](web/report_weekly_mp.html) —— 公众号版
  （样式与图片全内联，浏览器打开后可全选复制，直接粘进公众号编辑器）

生成：`python3 src/build_weekly_report.py`、`build_mp_report.py`（需先构建 phase / sixdim / alloc）

---

## 技术栈

- **前端**：纯静态 HTML + 原生 JS + ECharts 5（无框架、无构建、无 npm 依赖）
- **数据**：Python 3.9（pandas / pyarrow / numpy）
- **部署**：GitHub Actions → GitHub Pages
- **数据源**：Tushare 网关（全A面板、指数估值、两融）、腾讯/东财行情（K 线补全）

---

## 目录结构

```
src/                 数据管道（68 个脚本）
  build_web_data.py      主生成器：产出 web/data*.js
  build_home.py          首页（全球市场地图 + 研究框架）
  build_phase.py         市场状态识别（牛/熊/震荡 + 子状态 + 持续期）
  build_alloc.py         指数策略（周频轮动 + 持仓历史）
  build_pattern_scenarios.py  相似形态匹配与后续分布
  build_hist_stats.py    历史统计与指标分位
  build_ml_model.py      机器学习概率预测
  build_models_extra.py  模型面板（集成分/转牛概率/生存曲线/风险）
  build_conclusion.py    综合结论
  build_recommendations.py   多指数综合评分与排序
  update_tushare.py      增量更新本地数据
  config.py              路径 + 阈值 + 牛熊周期定义
web/                 前端
  index.html             页面骨架（7 个视图）
  style.css / research.css  样式
  app.js                 交互逻辑
  data*.js               生成的数据（勿手改）
  preview-*.png          README 用截图
docs/                设计文档与研究笔记
data_index_daily.csv 八大指数日线收盘价
```

> 原始数据（全A面板、指数估值、两融等）不在仓库内，位于 `~/Desktop/A股数据/`。
> 没有原始数据也能看网站（`web/data*.js` 是已生成的）；但重算数据需要本地数据。

---

## 快速开始

**只看网站**（无需 Python）：

```bash
open web/index.html
# 或用任意静态服务器（推荐，避免 fetch 本地文件被浏览器拦截）
python3 -m http.server 8000 -d web
```

**跑数据管道**（可选）：

```bash
pip install -r requirements.txt

# 增量更新行情（需要 Tushare 网关 token）
export TUSHARE_TOKEN=你的_token
python3 src/update_tushare.py all          # 补数据
python3 src/update_tushare.py downstream   # 重建派生数据

# 或只重算网页数据
cd src && python3 build_web_data.py
```

---

## 设计原则

1. **不合成单一总分**：流动性、筹码、情绪回答的是不同问题，分开讲而不粗暴加总
2. **所有指标都给历史分位**：不给绝对数字，只给「现在处在历史的什么位置」
3. **结论必须可验证**：相似形态是否有效，用「形态相似段 vs 全部同阶段段」的对比来检验
4. **明确标注滞后**：顶/底判定滞后 4–8 周、切换需连续 2 周确认，都写在页面上

---

## 免责声明

历史规律不代表未来，本站仅供复盘研究，**不构成任何投资建议**。
模型与统计结果基于历史数据的分布，不预测单一路径。

---

## License

[MIT](LICENSE)
