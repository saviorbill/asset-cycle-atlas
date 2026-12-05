# AGENTS.md — 「Where are we?」项目说明书（给 AI 编辑者）

> 读者：Kimi、Claude Code 或任何接手这个项目的 AI / 人。
> **动手前先完整读一遍。** 这里写的是「当前真实行为」，不是规划。
> 最近更新：2026-12-03（A 股改为分指数 + 状态自适应评分）

---

## 0. 一句话

一个纯静态的金融资产周期研究网站：Python 生成数据（`window.WAW.*`），原生 HTML/CSS/JS + ECharts 渲染，**没有 Node、没有打包、没有后端**。

- 项目根：`/Users/kunrongcai/Desktop/LLM-AI Agent/Deepseek/Skill研究/ashare-fupan`
- 预览：`http://localhost:8765/web/index.html`
- 数据全部在项目外：`/Users/kunrongcai/Desktop/A股数据/`，本项目自己的输入/缓存在 `A股数据/应用数据/`

---

## 1. 硬规则（违反会出事）

1. **绝不回显、绝不硬编码密钥。** `TUSHARE_TOKEN`、`TUSHARE_API_URL`、`FRED_API_KEY`、`DATAHUB_API_KEY` 只从环境变量或 `~/.ashare_env` 读取。不要在回复里贴、不要写进源码/文档/提交。用户曾在对话里贴过 token，应提醒轮换。
2. **不要手改生成物。** `web/sixdim.js`、`factorlab.js`、`regime_ic.js`、`home.js`、`btc.js`、`data*.js`、`conclusion.js` 等都由 `src/build_*.py` 生成。要改内容 → 改 Python → 重跑。
3. **不要动 `web/echarts.min.js`。**
4. **改完 CSS/JS 必须升版本号。** `web/index.html` 里每个资源都有 `?v=YYYYMMDDNN`，不改的话浏览器缓存会让你以为改动没生效。
5. **每次改动结束给预览链接**，例如 `http://localhost:8765/web/index.html#a-share`。路由是 `#home`、`#a-share`、`#us`、`#jp`、`#gold`、`#oil`、`#btc`（注意是 `#a-share`，不是 `#a`）。
6. **回复里引用文件用绝对路径**，因为工作目录会漂移（曾在 `src/` 和根目录之间来回跳）。
7. **不要删 `A股数据/` 下的任何原始数据**；不要 `pkill -9 -f "Google Chrome"`（会杀掉用户浏览器），只能匹配 headless 实例。
8. Python 一律用 `/usr/bin/python3`（系统 3.9，已装 pandas / pyarrow / openpyxl）。不要假设 `python3` 在 PATH 里就是对的。

---

## 2. 快速开始

### 只看网站

```bash
cd "/Users/kunrongcai/Desktop/LLM-AI Agent/Deepseek/Skill研究/ashare-fupan"
/usr/bin/python3 -m http.server 8765 --bind 127.0.0.1
# 打开 http://localhost:8765/web/index.html#a-share
```

（当前机器上 8765 端口的静态服务器通常已经在跑，先试链接，不通再起。）

### 重算 A 股「当前观察」相关数据（最常用）

```bash
cd "/Users/kunrongcai/Desktop/LLM-AI Agent/Deepseek/Skill研究/ashare-fupan/src"
/usr/bin/python3 fetch_index_val.py        # Tushare 指数 PE/PB → 应用数据/index_val.csv
/usr/bin/python3 build_indexsix.py         # 六维评分 → web/sixdim.js（约 1–2 分钟）
/usr/bin/python3 build_factor_factory.py   # 因子工厂 → web/factorlab.js
/usr/bin/python3 build_regime_ic.py        # 分状态 IC → web/regime_ic.js
```

顺序不要反：估值先更新，六维和因子工厂都读它。

### 全量重算

```bash
cd "/Users/kunrongcai/Desktop/LLM-AI Agent/Deepseek/Skill研究/ashare-fupan"
/usr/bin/python3 run.py
```

`run.py` 里的顺序是有意义的，新增构建脚本时插到对应位置，不要随便挪。

---

## 3. 文件地图

### 前端 `web/`

| 文件 | 作用 |
|---|---|
| `index.html` | 页面骨架：顶部导航、首页、A 股、美股、日经、黄金、原油、BTC；A 股功能栏与所有面板 id 都在这里 |
| `style.css` | 全部样式；配色/字体/间距改顶部 `:root` 变量 |
| `app.js` | 全部交互与渲染；IIFE，开头 `const W = window.WAW || {}`，数据必须在它之前加载 |
| `echarts.min.js` | ECharts 5.6，本地，勿动 |
| `data-overlay.js` | 初始化 `window.WAW`（`Object.assign(window.WAW||{}, {...})`），必须最先加载 |
| `sixdim.js` | ★ A 股六维评分（`build_indexsix.py` 生成） |
| `factorlab.js` | 因子工厂（`build_factor_factory.py` 生成） |
| `regime_ic.js` | 分状态 IC（`build_regime_ic.py` 生成） |
| `home.js` / `btc.js` / `astate.js` / `conclusion.js` 等 | 首页、BTC、A 股周期图、综合建议等数据 |
| `fonts/noto-serif-sc.woff2` | 中文衬线字体**子集**；新增标题用字若缺字，需重新生成子集并覆盖 GB2312 |
| `world.json` / `world-dots.json` / `flags/` / `icons/` | 首页世界地图、国旗、图标 |

### 数据管道 `src/`

| 文件 | 作用 |
|---|---|
| `config.py` | 所有路径、数据源位置；改路径只改这里 |
| `build_indexsix.py` | ★ A 股分指数六维快慢频评分，输出 `web/sixdim.js`；同时导出沪深300 快频分历史 `cache/fast_hs300.parquet`（L2 闸门联动用） |
| `build_factor_panel.py` | ★ P0 因子面板：570 周 × 52 因子 point-in-time（盘后字段 T+1），输出 `cache/factor_panel.parquet` + `docs/因子面板-数据字典.md` |
| `build_alloc.py` | ★ L2 跨指数配置：8 指数截面 z 分排序 Top2 + 闸门联动回测，输出 `web/alloc.js` |
| `build_gate.py` | L1 闸门实验脚本（预期类单独成闸门已被证伪，IC4 0.02），产出 `web/gate.js` 仅供研究，页面不使用 |
| `build_factor_factory.py` | 38 个候选因子筛选，输出 `web/factorlab.js` |
| `build_regime_ic.py` | 上涨/下跌/震荡/高波动 四状态 IC，输出 `web/regime_ic.js` |
| `fetch_index_val.py` | Tushare `index_dailybasic` → `应用数据/index_val.csv`（token 从环境读，失败保留旧文件） |
| `build_sixdim.py` | **旧版全 A 口径，已被 `build_indexsix.py` 取代，不要再用** |
| `build_market_agg.py` | 全 A 面板 → `应用数据/cache/market_daily.parquet`（2016 起） |
| `build_market_agg_pre2016.py` | 2005–2015 结构指标 |
| `build_industry.py` | 行业/主题聚合 |
| `build_home.py` / `build_btc.py` / `build_silver.py` / `build_astate.py` | 首页、BTC、白银、A 股周期数据 |
| `fetch_api_data.py`、`update_*.py` | 外部数据增量更新（需要密钥，通常用户手动跑） |
| `cycle.py`、`cycle_events.py`、`scoring.py`、`sentiment.py` | 牛熊分段、政策事件、旧打分模块 |

### 每周观察报告（2026-12-05 上线）

`build_weekly_report.py` → `web/report_weekly.html`（自包含，引用同目录 echarts.min.js，可打印）。
三大板块：① 全球资产本周变动（21 项：A股 7 + 海外 7 + 商品 3 + 债券 ETF 2 + 纳指/比特币，周涨跌条形图 + 明细表）；
② 当前定位（7 指数阶段表 + 沪深300 指标分位条形图，数据读 `web/phase.js`）；
③ 配置策略（方案说明 + 本周评分与六维雷达周对比 + 权重条 + 调仓结论 + 8 指标 + 近 2 年净值回撤，数据读 `web/sixdim.js`/`web/alloc.js`）。
须在 phase/sixdim/alloc 构建之后运行（已注册进 run.py）。**公众号版**：`build_mp_report.py` → `web/report_weekly_mp.html`——原版研报版式的全内联复制版，4 张 ECharts 图先用无头 Chrome 逐张截成 2x PNG（`web/report_assets/`，渲染页 `report_assets/chartshot.html`）再嵌入；用法：浏览器打开 → 全选复制 → 粘贴进公众号编辑器（内联样式与图片随粘贴保留）；注意：纯表格简化版曾被用户否掉（"要之前那个版本"），勿再走删图表路线。公众号版版块（2026-12-05 定版）：一、全球回顾只保留股指+商品+加密（债券类剔除），无明细表，改为周涨跌图 + 归因要点（`report_assets/notes.json` 按 asof 人工维护，缺省用 52 周分位数据注解）+ 年初至今对比图；三、策略含 3.4「为什么是国债+纳指、没有中国股指」数据驱动解释（Top2 得分/52 周强度/A股最高分对比），3.4 策略构建方案卡片已从公众号版删除（网页版保留）。chartshot 渲染页的坑：报告脚本自带 `var D = {...}`，注入数据必须先删掉该行再替换，否则覆盖（曾致 ytd 图空白）。
研报风改版（2026-12-05）：板块一含极值要点解读（周涨跌在近 52 周分位）；板块二含阶段周变动列 + 指标逐项解读表（当前值/分位/周变动/模板解读）；板块三结构 = 3.1 十年业绩（对数轴，vs 沪深300/国债/黄金 + YTD 对比）→ 3.2 信号与持仓 → 3.3 六维逐一详解卡（得分/周变化/构成指标）→ 3.4 方案两栏卡片；**ETF 序列一律用 pct_chg 复权收益重建净值（`etf_series`），勿用 close 比值**（份额拆分会失真）；
公众号版二次改版（2026-12-05 晚）：① 归因只保留 `notes.json` 人工条目（勿编造事件归因，缺省回退 52 周分位数据注解）；② 3.1 双图 = 10 年对数轴 + 近 1 年线性图（`perf1y`，切片后必须按首值重新归零）；③ **国债 10 年序列拼接**：511260（10年国债ETF）2017-08 才上市，`bond_series()` 用 511010（5年期）日收益拼前段，图下有注脚；④ 六维表得分 null（状态自适应下该维度权重为 0）显示「未参与」并在说明列追加原因，不改评分口径；⑤ 3.4 改为逐资产列表（每个入选资产一行 + A 股未入选一段），不再是一大段文字。
- **BTC 当天 K 线是盘中半成品**（币安镜像返回未收盘 K 线）：周五白天跑 `build_btc.py` 会把未收盘价写入，收盘后重跑会覆盖修正——周五更新链建议在晚间或周六跑；
- **周报基准日截断**：`wk_ret` 以 A 股最后交易日为 REF_DATE，7×24 资产（BTC/白银）周末数据不计入"本周"（否则周六跑报告时"本周"退化为单日）；海外指数与组合 ETF 已并入更新链：`update_tushare.py global` / `etf`（均在 all 里）；
布伦特用 FRED `DCOILBRENTEU`（滞后 2-3 天，表格"截至"列如实标注）；台湾加权只有 xlsx 源、滞后时自动不出现在周报。

### 其它

- `dashboard/`：复盘报告（`run.py` 末尾生成）
- `docs/`、`notes/`、`raw_pdf/`：研究资料，只读
- `legacy/`：2026-11 旧版前端存档，不要改
- `README.md`：偏用户向，部分内容（如「7 大指数」）已过时，以本文件为准

---

## 4. 数据流

```
A股数据/（原始 parquet / csv）
        │
        ├─ build_market_agg.py ──► 应用数据/cache/market_daily.parquet ──┐
        ├─ Tushare index_dailybasic ─► 应用数据/index_val.csv ───────────┤
        ├─ ETF 份额/成交（ml_data/fund_share, alt_etf_daily）────────────┤
        ├─ 政策事件（应用数据/policy_events.csv，人工维护）───────────────┤
        └─ FRED（应用数据/fred/*.csv，本机缓存）──────────────────────────┤
                                                                          ▼
                                                          build_indexsix.py
                                                                          │
                        ┌─────────────────────────────────────────────────┤
                        ▼                        ▼                        ▼
                 web/sixdim.js            web/factorlab.js         web/regime_ic.js
                        └──────────────► web/app.js 渲染 ◄──────────────┘
```

要点：

- `policy_events.csv` 列：`date,type,title,note`。`type` 决定方向：资金面/国家队/高层定调/里程碑 = +1，制度 = +0.6，监管表态 = +0.3，执法 = −1。新增事件直接追加行，重跑 `build_indexsix.py` / `build_regime_ic.py`。
- `index_val.csv` 覆盖：沪深300 / 中证500 / 中证1000 / 创业板指 / 科创50；**中证2000（932000.CSI）Tushare 返回 0 行**，该指数基本面退回价格分位代理。
- 生成 JS 的约定：`window.WAW.<key> = {...};`，压缩 JSON，一行。`data-overlay.js` 先初始化 `WAW`，其它数据脚本依赖它；新脚本若可能先加载，自己写 `window.WAW = window.WAW || {};`。

---

## 5. A 股「当前观察」评分系统（V2，当前线上版本）

这是最近一轮重做的核心，改之前务必理解。

### 5.1 六个维度

`POL 政策 / CAP 资金 / BAS 基本面 / TEC 技术 / SEN 情绪 / GLB 海外`

- **快频（周频，预测约 4 周）**：6 个维度全用。
- **慢频（月/季频，预测约 13 周）**：只用 `POL / CAP / BAS / GLB` 四个维度（技术面、情绪面在慢频上没有稳定增量）。

### 5.2 指标清单（`build_indexsix.py` 里的 `fast` / `slow` 列表）

| 频率 | 维度 | 指标 id | 方向 | 含义 |
|---|---|---|---|---|
| 快 | TEC | `mom13` | + | 13 周动量 |
| 快 | TEC | `ma52` | + | 价格 / 52 周均线 |
| 快 | TEC | `vol13` | − | 13 周波动率（低波动加分） |
| 快 | TEC | `dd156` | + | 距 3 年高点（越接近高点越高） |
| 快 | SEN | `amt4` | − | ETF 成交额 4 周 / 52 周（放量偏反向） |
| 快 | SEN | `up20` | + | 20 日上涨天数占比 |
| 快 | SEN | `rev5` | − | 5 日反转 |
| 快 | SEN | `mkt_lowprice` | + | 全 A 低价股（<5 元）占比（挑战者，权重 ×0.5） |
| 快 | SEN | `mkt_conc_chg` | + | 成交集中度 Top5 的 4 周变化（挑战者） |
| 快 | CAP | `share4` | + | 指数对应 ETF 份额 4 周变化（国家队/申购赎回代理） |
| 快 | CAP | `mkt_amount_chg` | + | 全 A 成交额/总市值 的 4 周变化（挑战者） |
| 快 | GLB | `glb_f` | − | 全球风险因子（美债利率、美元、VIX、高收益利差）× 指数滚动 beta |
| 快 | POL | `pol_f` | + | 政策事件脉冲（8 周半衰）× 指数对政策的滚动 beta |
| 快 | BAS | `pe_f` | − | 指数真实 PE（有 Tushare 估值时） |
| 慢 | BAS | `pe_s` / `pb_s` | − | 指数 PE / PB；无估值时用 `val10`（价格 10 年分位） |
| 慢 | CAP | `share13` | + | ETF 份额 13 周变化 |
| 慢 | GLB | `glb_s` | + | 海外中期因子 × beta |
| 慢 | POL | `pol_s` | + | 政策事件脉冲（26 周半衰）× beta |

挑战者集合在 `CHALLENGERS`，权重再打 5 折。

### 5.3 标准化

- 快频：156 周滚动分位，映射到 `[−1, +1]`；慢频：260 周。
- 乘以方向符号后，**分数越高 = 越看多**。
- 维度分 = 该维度内指标的加权平均（权重见 5.5，维内归一化）。
- 快频总分 `F` = 有值的维度分**等权平均**；慢频 `S` 同理；综合 `C = (F + S) / 2`。
- `coverage` = 有值的维度数 / 10（快 6 + 慢 4）。

> 重要：**维度之间是等权，维度内部才按状态 IC 加权**。不要误以为六个维度有权重。

### 5.4 市场状态（每个指数各自算）

用指数自身价格，按周：

- `r13 = 13 周收益`，`volp = 13 周波动率在 156 周中的分位`
- `volp > 0.8` → **高波动**
- 否则 `r13 > +3%` → **上涨**；`r13 < −3%` → **下跌**；其余 → **震荡**

另有「周期状态」（`state.key`：扩张/回落/修复/收缩），由价格 520 周分位与 13 周动量决定，用于结论行，不参与加权。两者不要混。

### 5.5 状态自适应权重（核心）

伪代码（真实实现见 `state_weights()`）：

```
每 4 周，在时点 k（k ≥ 156 周）：
  st = 当前状态
  对每个指标：
      取 k 之前、状态 == st 的所有周
      样本 ≥ 30 才计算
      IC = Spearman(指标 z, 未来收益)
      w = 0                       if IC ≤ 0.02
      w = IC − 0.02               otherwise
  若该状态样本不足 / 全为零 → 回退：当时可用的指标全部等权 1.0
```

- 快频用未来 4 周收益，慢频用未来 13 周收益。
- 全程 expanding window，只用当时可见数据，没有未来函数。
- 权重复制到下一个重估点，每 4 周更新一次。

### 5.6 战略 / 战术仓位

> **2026-12-03 起页面已改为快频二值决策**：结论 = 快频分 ≥ 0 → 持有，< 0 → 空仓；慢频分、综合分、战略/战术仓位仍在管道里计算，但**不再参与页面任何结论**。页面只对 `SUPPORTED`（app.js，目前仅沪深300）提供结论，其余指数显示「评估体系重建中」。以下为管道口径，仅供参考。

- **战略权益仓位** = `clip(50% + 50% × 慢频分, 0, 100%)`。慢频 −1 → 0%，0 → 50%，+1 → 100%。
- **战术权重**（可替代，不要求全配）：
  - 入选：`快频分 > 0.10` **且** 置信度 ≠ 低
  - 权重 = `min(40%, max(0, 快频分 − 0.10) × 100)`
  - 剩余全部为现金/空仓（`tactic_cash`）
- 阈值在 `build_indexsix.py` 的 `TH = 0.10`，上限 40 写死在 `tw` 推导里。

### 5.7 置信度

按**综合分对 13 周收益的全样本 IC**（`diag.combo.ic`）：

- `IC ≥ 0.10` → 高
- `0.05 ≤ IC < 0.10` → 中
- 其余（含负 IC）→ 低

低置信度指数不参与战术配置。这是为了避免「分数很高但历史上根本不准」的指数被配置。

### 5.8 回测与诊断

- 回测窗口：最近 10 年；分数分 5 档，统计未来 4 周（快）/ 13 周（慢）平均收益与上涨概率。
- 规则回测：`分数 ≥ 0` 持有多头，否则空仓，信号滞后 1 周，无交易成本。
- `diag.fast/slow/combo` 的 IC 统一对 **13 周**收益计算；`bt.fast` 的分档用 4 周。
- 这些口径差异是故意的，UI 注释里也写了。

### 5.9 `web/sixdim.js` 的关键字段

```
asof, indices[], market_env, tactic_cash, tactic_threshold, method
每个 index:
  key, name
  state {key, val_pct, mom13, vol_pct}         # 周期状态
  scores {fast, slow, combined, conflict, coverage}
  dims {fast:{...}, slow:{...}}                 # 各维度分
  radar {fast:{cur,prev,avg}, slow:{...}}
  dist, fan, n_state                            # 状态内历史分布 / 扇图（旧口径，页面已不用）
  dist_score, fan_score, score_band             # 按快频分当前五档取样的分布 / 扇图 / 档位信息（页面在用）
  detail {fast:[...], slow:[...]}               # 打分表明细（z, w, ic, status）
  backtest {fast, slow}                         # 分档 + 规则净值
  equity_pct, regime, confidence, diag, tactic_weight
```

### 5.10 对应的 UI 位置（2026-12-03 三层框架版）

页面分两个子页（当前观察下子功能键「市场定位 / 指数策略 / 板块策略(未上线) / 个股策略(未上线)」）：

**市场定位**（`#a-view-pos`，只回答"我们在哪"，无建议语言）：`build_phase.py` → `web/phase.js`（分 7 指数，~190KB）。页面流：**sticky 指数 chips（`ph-chips`/`pIdx`，滚动时固定）→ 牛熊震荡定位（动态 kicker + 大类 pill + 子状态大字 + 已持续周数）→ 历史同期对比表 + 6 项指标分位（估值 PE 用 `cache/index_dailybasic.csv` 全历史算近 10 年分位；「各指标历史走势」展开键 `ph-gbtn`/`ph-gdoc` 内 6 张小图带当前值标注，`ph-grule` 放判定规则文字）→ 历史走势对比（**日频**三窗口 `ph-win`/`pWin`：1 周=5 日 / 1 月=21 日 / 3 月=63 日；相似段按所选窗口日路径欧氏匹配 12 段；所有曲线以「现在」为 0 点归一、左右连续；统计表藏在 `ph-fbtn`/`ph-fdoc` 展开键后，全宽 7 列：中位/均值/胜率/中间50%/中间80%/样本）→ 近 10 年阶段时间带**。页面不放任何「数据截至」（顶部导航已有）。判定规则：收盘 vs 52 周均线定多空、26 周动量 ±3% 定牛熊/震荡、13 周动量与距 52 周高点分子状态；**阶段切换需连续 2 周确认（滞回防抖，切换次数 105→27）**。相似段 = 同一大类区间内、相似度（路径 Pearson 相关）≥80% 的至多 12 段（规则文字在「各指标历史走势」展开区）。统计严谨性（2026-12-04 评审后修正）：后续收益表用**非重叠口径**（每段只取段首观测，列=独立段数）——重叠口径曾把趋势下行后 3 个月从 −1.6%/42% 虚报为 +1.5%/55%；段内收益用均值+段内最大回撤中位（中位数被短段压成 0 会误导）；`edge` 字段为形态匹配增量检验（相似段后续 63 日 vs 全部同大类段首），`sens` 为 ±2%/3%/5% 阈值敏感性，判定滞后 4–8 周已在页面披露。机构级呈现（2026-12-04）：hero 阶段进度条（`ph-prog`，含历史中间 50% 带 + 均值刻度 + 当前打点，`hist_sub.p25_w/p75_w`）；分位条 20–80 中性带 + 极值琥珀色（≤20 或 ≥80，`hot` class）；相似图端点标注（过去窗口涨跌 markPoint + 后续中位 endLabel）；页底统一口径行 `ph-foot`；`ph-hist` 表格横向滚动防窄屏溢出。历史走势对比为左右两栏（2026-12-04）：左=`ph-cycles` 历轮走势叠加，**用分指数规范牛熊段 `build_web_data.INDEX_CYCLES`（研报口径，勿改回机械分段；无专属段的指数沿用上证指数段，末端顺延至最新）**：**左图固定 = 05 年以来历轮熊市段 + 本轮当前段**（不随大类切换全周期；本轮粗线+端点标注）；数据 `cycles[]` 含 start/weeks/min/ret/path/current。**分段源分两类（2026-12-04 修复）**：上证/沪深300/创业板用 `INDEX_CYCLES` 规范段；中证500/1000/2000/科创50/上证50 用**自身价格 ZigZag 分段**（`zigzag_segments`，20% 反转、段幅 ≥15%）——曾把上证熊市日期套在小盘指数上，导致段内路径先大涨（中证500 在 2009-08~2012-12 段内 2010 年涨 35%），修复后所有历史熊市段收益必为负。**本轮统一口径（`finalize_segments`）**：2024-02-05 之后各指数自**自身最高点**起算，回撤 ≥3% 即为本轮熊市（高点→今），中途反弹不切回牛市（用户明确：本轮 5–7 月见顶后至今仍是熊市段）；科创50 曾因此被 zigzag 误判为已转牛。**牛熊划分全站统一（2026-12-04 排查后）**：权威源=`build_web_data.INDEX_CYCLES`（分指数 bull/bear 段，最新含本轮 2026-05 起）；`CYCLES`（历史牛熊 tab，已补 2008–2012 反弹牛轮）与 `config.CANONICAL_CYCLES` 为同口径不同粒度；定位页大类标签已锚定规范段（牛/熊按段，震荡仅为段内 |价/52周均线−1|<5% 且 |26周动量|<3% 的修正），规范熊市段内标签一致率 49–73%→90–93%；子状态仍由相位规则细分；注意 `build_phase.py` import `build_web_data` 取 INDEX_CYCLES，`cycle.py` 的 ZigZag detect_cycles 仅自测无消费方；右=`ph-analog` 相似形态（图上只画最相似 3 段，中位线与增量检验基于全部达标段）。

**指数策略**（`#a-view-alloc`，量化策略布局，只讲策略构建与资产选择；图表在切换到该页时才初始化——`renderAlloc(lastItem)`）。PM 评审版（2026-12-04）：hero 含**当前组合权重条**（`av-wbar`，信号 <0 时股票段显示为短融）+ **风险敞口行**（`av-risk`，久期/商品/权益/类现金 + 净值距高点）+ **8 格指标**（年化/夏普/卡玛/最大回撤/年化波动/Sortino/最长水下/月胜率，`perf()` 已扩展 vol/sortino/max_uw/cur_dd）；净值图含默认关闭的**超额 vs 等权**曲线；对比表下含**空仓信号质量**行（`signal_stats`：转空后 13 周中位/下跌概率/空仓期累计避开）与**年化成本拖累**（换手×0.1%）；持仓区含**收益贡献分解表**（`contrib`，算术累计近似）+ 时间带**信号空仓周显示为短融灰格**（`holdings.recent[].g`）；分年度表含**超额与年内回撤**列（`yearly[].ex/mdd`）；尾部「研究支撑」区：择时信号分布 / 政策时间轴 / **跨市场长期验证**（`av-glbtn`）均为按钮折叠，展开时渲染。持仓区三表（收益贡献/调仓记录/分年度）为 `av-tabs` 页签切换，一次显示一个；**资产池 10 只（2026-12-04 加纳指ETF 513100）**：扩池实验结论——+纳指 年化 9.4→11.9%、回撤 −8.2→−7.5%、卡玛 1.15→1.59（采纳）；+标普（夏普崩至 0.56）、+白银（与黄金重叠无增量）、纳指+标普同加（互斥挤占）均不采纳；原油此前已证伪；**纳指闸门实验（已证伪，勿重测）**：给纳指加 52 周线闸门反而更差（11.9→10.9%、夏普 1.39→1.30、回撤不变）——10 年仅拦 13 周且全是误伤；2022 纳指熊市中截面特征（RPS/距高点/低波）早已将其换出，闸门从未在真正的熊市起作用。结论：海外/商品/债券资产的'评估模型'就是 L2 四特征本身，六维评分是 A 股专用闸门（A 股占池 70%，系统性熊市时截面选不出避风港才需要总闸）。**展开键规范（2026-12-04 全站统一）**：所有隐藏展开一律用 `.doc-btn` 蓝色胶囊「标题 ＋/－」+ hidden 内容区 + `bindDocToggle(btnId, docId, title, onOpen)` 注册（onOpen 懒初始化图表）；eds-fold 全宽描边条已废除（CSS 已删，勿再用）；页签切换用 `.seg`（如 av-tabs），与展开键职责分开。**注脚规范**：可见区注脚一律 ≤1 行，方法学细节进折叠区（2026-12-04 全站压缩）。原始结构：hero（大字=建议 持有/空仓 + 当前持仓行 + 信号行；右：六格指标条 年化/夏普/回撤/卡玛/换手/月胜率）→ 净值+回撤副图+对比表 → 持仓与调仓（9 资产评分条 `alloc-rank` + 调仓记录 + 持仓时间带）→ 分年度收益 → 策略构建·择时信号（评分/雷达/评分说明）→ 择时信号历史分布（fan）→ 政策时间轴 → 研究附录（分状态检验/因子工厂）→ **跨市场长期验证**（`build_global.py` → `web/global.js`：同一套轮动规则在美股 1975 起（标普+美债10Y 代理+黄金）与日本 1990 起（日经+日债10Y 代理+黄金）的 50/36 年回测；美国 +7.7%/0.84/−26% vs 标普 −56% 回撤，日本 +4.6%/0.59/−20% vs 日经 −81% 回撤、避险占比 100%——低波资产占优市场会把股票完全挤出，如实披露）→ 策略说明折叠。

| 内容 | 元素 id | 渲染函数 |
|---|---|---|
| 定位页 hero：阶段/副行/评分/置信度/雷达 | `ans-act` / `ans-stage` / `v-fast` / `vm-fast` / `ans-conf` / `v-line` / `v-warn` / `radar-fast` | `renderAState` |
| 评分说明胶囊（整页宽展开） | `hero-doc-btn` / `hero-doc` / `doc-dims` | 按钮切换 + `renderScoreDoc` |
| 策略页 hero：建议/持仓/信号/指标条 | `av-act` / `av-hold` / `av-signal` / `av-metrics`（`alloc.month_win`） | `renderAlloc(item)` |
| 策略页：净值+回撤副图+对比表 | `alloc-nav` / `av-dd` / `alloc-stats` / `alloc-note` | `renderAlloc` |
| 策略页：评分条/调仓/持仓带/分年度/说明 | `alloc-rank` / `av-switches`（`alloc.switches`）/ `hold-strip` / `hold-legend` / `av-yearly` / `av-method` | `renderAlloc` |
| 历史走势对照（沪深300 分数条件分布） | `fan-chart` / `dist-stats` / `dist-note` / `hist-meta` | `renderFan` / `renderDistStats` |
| 政策时间轴 + 分类型事件研究表 | `ptl-chart` / `ptl-stats` / `ptl-note` | `renderPTL`（数据源 `web/ptl.js`） |
| 附录：分状态检验 / 因子工厂 | `regime-table` / `factor-table` | `renderRegimeIC` / `renderFactorLab` |

术语约定：界面只说「周度评分」，不再出现快频/慢频/闸门字样（数据字段名 fast/slow 不变）。指数池 7 只：沪深300、上证50、创业板指、科创50、中证500、中证1000、中证2000（上证50 于 2026-12-03 接入 `index_daily.csv`，`update_tushare.py` 与 `fetch_index_val.py` 均已收录）。海外因子敏感度 beta 下限 0.2（clip(0.2,1.2)），防止 beta 为负时因子整段归零显示「数据不足」。

---

## 6. 前端约定

- `app.js` 是单个 IIFE，启动时 `const W = window.WAW || {}`。**数据脚本必须排在其前面**（见 `index.html` 末尾）。
- 图表统一用 `chart(id)`：会 dispose 旧实例再 init，避免重复渲染。
- ECharts 大散点必须加 `large: true, largeThreshold: 500, progressive: 0, animation: false`，否则 Chrome 会卡死（首页地图踩过）。
- A 股功能栏：`.seg-btn[data-atab]`（当前观察/历史牛熊/板块/个股未上线），指数 chips `#a-idx-chips` 由 `sixdim.indices` 自动生成。
- 配色变量在 `style.css` 顶部：`--up` 红、`--down` 绿（A 股习惯）、`--blue`、`--ink`、`--muted` 等。背景必须是白色系，用户明确要求过。
- 首页世界地图：点阵 + 折线箭头 + 国旗标签；数据标签可点击跳转对应资产页。改地图前先看 `renderWorldMap` / `renderPins`，逻辑较密。动效（2026-12-04）：① pin 悬停联动高亮地图点（`pinHL` 映射 + dispatchAction highlight）。资金弧线与首屏扫光**做过又被用户否了**（弧线在点阵图上显乱、扫光有冻结遮挡风险），勿再加；定制版 echarts.min.js 裁掉了 lines 图（LinesView 缺失，静默不渲染），勿用 `type:'lines'`；③ 底图点阵层永远 `animation:false, large:true`（Chrome 卡死教训）；pin/扫光等 DOM CSS 动画在无头/省电模式下会冻结在中途（扫光曾永久遮挡地图，已删除），DOM 动效一律用 JS 驱动并留兜底（**SVG 内部 transform 旋转/缩放类动画除外**——冻结帧仍是完整图形，无遮挡风险）。动态 logo（2026-12-04 定版）：hero 圆环 = 渐变主弧 24s + 轨道卫星 14s（白描边蓝心 + 白色拖尾配蓝色光晕——拖尾在主弧上必须用白色，蓝色看不清）+ 光晕呼吸；刻度环、内刻度、反向短弧、中心核均被否，勿再加；导航 logo 环+点整体 16s 慢转（`.bm-orbit`）；均纯 SVG+CSS，无 JS。
- 字体：中文正文用系统字体；衬线标题用 `Noto Serif SC` 子集。**新增标题文字可能缺字**，需要重新生成 woff2 子集（覆盖 GB2312）。

---

## 7. 常见改动怎么做

### 改文案 / 标题
只改 `web/index.html` 或 `app.js` 里的字符串；升 `?v=`。

### 改颜色 / 间距 / 卡片样式
只改 `web/style.css`，优先用 `:root` 变量；升 `style.css?v=`。

### 加一个指标（以快频为例）
1. 在 `build_indexsix.py` 的 `fast += [...]` 里加 `("id", "维度", ±1, 序列)`；
2. 在 `LABELS` 里加中文名（打分表显示用）；
3. 跑 `build_indexsix.py`，确认新指标出现在 `detail.fast`、雷达/总分有变化；
4. 若想先观察，加入 `CHALLENGERS`（权重 ×0.5），不要直接全权重。

### 加一个指数
1. `build_indexsix.py`、`build_factor_factory.py`、`build_regime_ic.py` 三处的 `INDICES` / `ETF_PAT` / `VAL_CODE` 都要加；
2. 确认 `应用数据/index_daily.csv` 有该指数收盘价（列名 = 指数名）；
3. 有 ETF 跟踪的加 ETF 映射，否则 CAP 维度会缺；
4. 跑构建，chips 会自动出现，无需改 HTML。

### 改仓位规则
- 战略：`50 + 50 × S`，在 `build_indexsix.py` 的 `equity_pct`；
- 战术：`TH`、40% 上限、置信度门槛，在 `build_indexsix.py` 末尾；
- 同步更新 `web/app.js` 里 `#alloc-note` 和 `#score-note` 的说明文字，否则界面口径会和代码不一致。

### 新增资产页面
1. `index.html` 加 `<section id="view-xxx" hidden>`；
2. `app.js` 的 `ROUTES` 加路由，写 `renderXxx()`；
3. 构建脚本输出 `web/xxx.js` 并在 `index.html` 里引用（注意加载顺序）；
4. 首页地图/导航入口按需接入。

---

## 8. 验证清单（每次改完至少做前三步）

1. **跑构建**：相关 `build_*.py` 无报错，输出文件大小正常（sixdim.js 约 127 KB）。
2. **DOM 检查**：
   ```bash
   "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --disable-gpu \
     --virtual-time-budget=9000 --dump-dom "http://127.0.0.1:8765/web/index.html#a-share" \
     | grep -o 'id="v-line".\{0,200\}'
   ```
3. **截图检查**：
   ```bash
   "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --disable-gpu \
     --hide-scrollbars --window-size=1460,2400 --virtual-time-budget=9000 \
     --screenshot=/tmp/a.png "http://127.0.0.1:8765/web/index.html#a-share"
   ```
   然后实际看图片：标签遮挡、空面板、字体过大/过小、图表未渲染，都要肉眼确认。
4. **口径自查**：界面文字和代码公式是否一致（阈值、上限、IC 口径、回测方向）。
5. **版本号**：改动过的资源都升了 `?v=`。

---

## 9. 已知坑 / 限制

- **Tushare 第三方镜像不稳定**：`http://data.000666.site/dataapi` 会间歇性返回「token 不对」。`fetch_index_val.py` 已做 3 次重试、失败保留旧文件；不要因此改 token 或写死 URL。
- **FRED 的 ICE BofA 高收益利差（BAMLH0A0HYM2）2023-12 起被限流**（授权原因，只有滚动 3 年窗口），已改用 Moody's Baa − 10Y 国债（`DBAA − DGS10`，1986 年起公开完整）做信用利差；`fred.py` 只做增量更新，某序列异常短时删缓存重拉。
- **中证2000 没有估值**：`932000.CSI` 在 `index_dailybasic` 返回 0 行，走价格分位代理，属正常。
- **很多指数预测力弱**：当前 13 周 IC 大致为 沪深300 快 0.24 / 慢 0.07 / 综合 0.14；中证500、1000、2000、创业板、科创50 多数在 0 附近甚至为负。这是真实结果，不要通过调参把它「做漂亮」；置信度低就是低。
- **`build_sixdim.py` 是旧全 A 版本**，已不在 `run.py` 中，别改错文件。
- **README 有过时内容**（如「7 大指数」），以本文件为准。
- **字体子集**：`web/fonts/noto-serif-sc.woff2` 只含部分汉字；新标题出现方框就是缺字，要重新生成子集（覆盖 GB2312）。
- **工作目录会漂移**：工具调用之间 `cd` 可能不保持，命令里用绝对路径。
- **定时任务**：launchd `com.ashare.fupan.auto` 目前是 bootout 状态，未启用；需要时再 `launchctl bootstrap`，不要擅自打开。

---

## 10. 当前状态与待办

已完成（2026-12-03 三层框架重建，P0–P3）：

- **L0 因子面板**：`build_factor_panel.py`，570 周 × 52 因子，point-in-time 纪律（盘后字段 T+1、周五信号下周执行），数据字典在 `docs/因子面板-数据字典.md`；
- **L1 闸门**：预期类因子（IF 基差反向 / 净涨停反向 / 持仓 PCR / 融资余额反向）以挑战者（权重 ×0.5）并入快频分，沪深300 IC4 0.13→0.176、IC13 0.24→0.273，规则最大回撤 −17.3%→−15.0%；「预期类单独做闸门」已被 `build_gate.py` 证伪（IC4 0.02），不要走回头路；
- **L2 大类资产配置（2026-12-03 升级）**：`build_alloc.py`，**9 资产 = 7 股指 + 黄金ETF(518880) + 10年国债ETF(511260)**，空仓信号清出的股票仓位换**短融ETF(511360，不进打分池)**（`alt_etf_daily.csv` 已补至当日；ETF 无自动更新命令，用 `update_tushare.get_pro + fund_daily` 按代码补）。截面 z 分（52 周相对强度分位+ / PE 分位−（仅股指）/ 距高点+ / 波动−）选 Top2 + 排名缓冲。实验记录：5Y→10Y 夏普 1.26→1.42（久期长避险涨幅大）、短融代现金再 +0.04、**原油(501018)入池变差（6.9%/0.92/−17.1%，QDII 展期损耗+高波动被动量反复埋，已评估未采纳）**。最终：年化 +9.4%、夏普 **1.46**、回撤 −8.2%，rank IC 0.102（近 2 年 0.097）。注意：债+金历史持仓占比约 75%+，组合性质偏稳健，收益部分依赖 2016–2026 黄金与债券牛市——已披露的结构特征；
- **政策时间轴**：`build_ptimeline.py` → `web/ptl.js`。数据源 `应用数据/policy_meetings.csv`（顶层会议 59 条，2016–2026-07 已逐条联网核实，含"内容变化"列，**人工维护**）+ `policy_events.csv`（政策行动，仅展示不影响评分）。每个事件带会后 20/60 交易日沪深300 实际涨跌（事件研究口径）。页面区块在回测与历史对照之间（`ptl-chart` / `renderPTL`），默认视野 2015 年起；
- 页面三层结构：闸门（持有/空仓）→ 配置（买哪个）→ 历史对照，附录折叠。

待办 / 可做：

- L2 慢变量风格层（东吴二维：成长/价值 × 大小盘，宏观数据 M1/社融/SHIBOR 已在本地）未做；
- **L2 已证伪的变体（2026-12-03 实验，勿重测）**：成长池去 PE（夏普 0.70→0.62，PE 惩罚实为泡沫保护）、RS13 改短窗 RS8/混合（更差）、RSI 叠加或替换（更差）、RPS 叠加在 RS13 之上（无增量，替换才有效）、市场级政策脉冲×指数敏感度（无增量）、SHIBOR 流动性倾斜（无增量，利率信息已被价格吸收）、多特征叠加（换手升、夏普降）；
- 指数专属制度事件（如科创板未盈利上市）无指数标签、样本太小，不可量化回测；如需要走「人工事件观察」覆盖位，不进自动评分；
- 期权隐波/SKEW（BS 反解）未做，PCR 已用；
- 赚钱效应「打板收益/跌停次日收益」需个股面板聚合，未做；
- 基于文献的 GP / 符号回归自动因子生成（尚未实现）；
- 其他指数的单指数页仍是「重建中」——新框架下它们的定位由 L2 截面排序取代，单指数页是否保留待产品决策；
- 重新启用每日自动更新任务（等数据管道稳定后）。

---

## 11. 给 AI 编辑者的工作方式

- 用户是中文用户，界面文案用中文；**结论先行、少废话**，不要写大段解释性文字。
- 改动尽量小、可回滚；不要顺手重构无关模块。
- 不确定的金融口径先查代码/本文件，不要凭常识猜。
- 涉及删除、覆盖数据、改密钥、发布部署时，先问用户。
- 每轮结束用一句话说清「改了什么、结果如何、还有什么没解决」，并附预览链接。
