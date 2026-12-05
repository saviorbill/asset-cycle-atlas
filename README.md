# Where are we? · 大类金融资产周期复盘

[![CI](https://github.com/saviorbill/asset-cycle-atlas/actions/workflows/ci.yml/badge.svg)](https://github.com/saviorbill/asset-cycle-atlas/actions/workflows/ci.yml)
[![Deploy](https://github.com/saviorbill/asset-cycle-atlas/actions/workflows/pages.yml/badge.svg)](https://github.com/saviorbill/asset-cycle-atlas/actions/workflows/pages.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> **现在，各类金融资产走到了周期的哪一步？**

用同一套框架回答这个问题：**状态识别 → 概率预测 → 历史对照 → 验证复盘**。
把「宏观 · 中观 · 微观 · 行情 · 交易行为」对齐到同一条时间轴上，还原周期形成与反转的完整机制。

### 👉 在线访问：<https://saviorbill.github.io/asset-cycle-atlas/>

![首页 · 全球市场](web/preview-home.png)

---

## 当前进度

| 资产 | 状态 | 内容 |
|---|---|---|
| **A股** | ✅ 已上线 | 当前定位 · 指数策略（7 大指数） |
| 美股 / 日股 / 黄金 / 原油 / 比特币 | ⏳ 未上线 | 数据与页面在建设中 |

---

## 网站有什么

### 首页 · 全球市场

一张点阵世界地图，标出 **14 个主要股指 + 4 种商品**今年的涨跌幅 —— 一眼看清「哪里在涨、哪里在跌」，作为周期判断的全球对照背景。

### A股 · 当前定位

![A股 · 当前定位](web/preview-ashare.png)

一屏回答三个问题：

- **现在是什么状态？** 牛 / 熊 / 震荡市 + 子状态（如「趋势下行」「底部修复」），已持续多久 vs 历史平均，以及一句人话结论。
- **和历史上哪一段像？** 同阶段的历史段数、平均持续、段内涨跌、最深回撤、之后半年的中位表现；并检验「形态匹配到底有没有用」。
- **各个指标在历史什么位置？** 估值 PE、动量、位置、波动、成交热度、杠杆资金 —— 近 10 年分位 + 偏高/偏低标注。

页面同时披露判定滞后（顶/底判定滞后 4–8 周、切换需连续 2 周确认），不回避模型局限。

### A股 · 指数策略

大类资产周频轮动：当前建议（持有 / 空仓）、各指数与 ETF 的相对强弱排名、近 2 年持仓历史与长期统计。

---

## 技术栈

- **前端**：纯静态 HTML + 原生 JS + ECharts 5（无框架、无构建、无 npm 依赖）
- **数据**：Python 3.9（pandas / pyarrow / numpy），由 `src/` 下的脚本生成 `web/data*.js`
- **部署**：GitHub Actions → GitHub Pages
- **数据源**：Tushare 网关（全A面板、指数估值、两融）、腾讯/东财行情（K 线补全）

---

## 本地运行

```bash
# 只看网站（无需 Python）
python3 -m http.server 8000 -d web
# 打开 http://localhost:8000/index.html#a-share
```

重算数据需要本地原始数据（不在仓库内）与 Tushare token，详见 [`AGENTS.md`](AGENTS.md)。

---

## 设计原则

1. **不合成单一总分** —— 流动性、筹码、情绪回答的是不同问题，分开讲而不粗暴加总
2. **所有指标都给历史分位** —— 不给绝对数字，只给「现在处在历史的什么位置」
3. **结论可验证** —— 相似形态是否有效，用「形态相似段 vs 全部同阶段段」的对比来检验
4. **明确标注滞后** —— 顶/底判定滞后 4–8 周、切换需连续 2 周确认，都写在页面上

---

## 免责声明

历史规律不代表未来，本站仅供复盘研究，**不构成任何投资建议**。模型与统计结果基于历史数据的分布，不预测单一路径。

## License

[MIT](LICENSE)
