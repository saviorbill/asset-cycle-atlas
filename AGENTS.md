# AGENTS.md — 「Where are we?」项目说明书（给 AI 编辑者）

> 读者：Kimi、Claude Code 或任何接手这个项目的 AI / 人。
> **动手前先完整读一遍。** 这里写的是「当前真实行为」，不是规划。
> 最近更新：2026-12-28（板块策略页新增方案C QDII分支回测曲线与独立对照模拟盘）

---

## 0. 一句话

一个纯静态的金融资产周期研究网站：Python 生成数据（`window.WAW.*`），原生 HTML/CSS/JS + ECharts 渲染，**没有 Node、没有打包、没有后端**。

- 项目根：`/Users/kunrongcai/Desktop/LLM-AI Agent/Deepseek/Skill研究/ashare-fupan`
- 预览：`http://localhost:8765/web/index.html`
- 数据全部在项目外：**`/Users/kunrongcai/Desktop/资产数据/A股数据/`**（2026-12-06 用户把 `A股数据` 移入新建的 `资产数据/` 总目录，旁边有 黄金/白银/原油/美股/日股框架 等资料夹；config.py 与 6 个脚本的硬编码路径已全部更新，若再改名全局搜 `资产数据/A股数据`），本项目自己的输入/缓存在 `应用数据/`

---

## 1. 硬规则（违反会出事）

1. **绝不回显、绝不硬编码密钥。** `TUSHARE_TOKEN`、`TUSHARE_API_URL`、`FRED_API_KEY`、`DATAHUB_API_KEY` 只从环境变量或 `~/.ashare_env` 读取。不要在回复里贴、不要写进源码/文档/提交。用户曾在对话里贴过 token，应提醒轮换。
2. **不要手改生成物。** `web/sixdim.js`、`factorlab.js`、`regime_ic.js`、`home.js`、`btc.js`、`data*.js`、`conclusion.js` 等都由 `src/build_*.py` 生成。要改内容 → 改 Python → 重跑。
3. **不要动 `web/echarts.min.js`。**
4. **改完 CSS/JS 必须升版本号。** `web/index.html` 里每个资源都有 `?v=YYYYMMDDNN`，不改的话浏览器缓存会让你以为改动没生效。
5. **每次改动结束给预览链接**，例如 `http://localhost:8765/web/index.html#a-share`。路由是 `#home`、`#a-share`、`#a-share/alloc`（指数策略）、`#cta`（CTA 策略）、`#goods/silver` 等（注意是 `#a-share`，不是 `#a`）。
6. **回复里引用文件用绝对路径**，因为工作目录会漂移（曾在 `src/` 和根目录之间来回跳）。
7. **不要删 `A股数据/` 下的任何原始数据**；不要 `pkill -9 -f "Google Chrome"`（会杀掉用户浏览器），只能匹配 headless 实例。
8. Python 一律用 `/usr/bin/python3`（系统 3.9，已装 pandas / pyarrow / openpyxl）。不要假设 `python3` 在 PATH 里就是对的。

---

## 2. 快速开始

### 只看网站

```bash
cd "/Users/kunrongcai/Desktop/LLM-AI Agent/Deepseek/Skill研究/ashare-fupan"
/usr/bin/python3 scripts/serve_static.py 8765   # 自带 no-store 响应头，防浏览器缓存旧 JS/HTML
# 打开 http://localhost:8765/web/index.html#a-share
```

（当前机器上 8765 端口的静态服务器通常已经在跑，现为 `scripts/serve_static.py` 带 no-store 不缓存版本；若只是重跑 Python 生成 JS 而页面未变，先检查是否仍在跑旧的 `python -m http.server`。）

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
| `sector_strat.js` | ★ 板块策略「本策略」（高进攻主线 + S1 港股准入，`build_sector_strat.py` 生成，路由 `#sector`） |
| `sector_weekly.js` / `sector_rotation.js` | A 股板块五维评分与轮动回测（`build_sector_weekly.py` / `build_sector_rotation.py` 生成，路由 `#a-share/sector`） |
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
| `build_sector_strat.py` | ★ 板块策略「本策略」（3 分换主线缓冲 + S1 港股组准入 + 统一进攻型三级闸门 F≥−0.15/半仓/−0.5清仓，固定 ETF 执行收益），输出 `web/sector_strat.js`。保留旧常量与 `load_inputs()` 供 `build_catalyst_pool.py` 等导入 |
| `sector_clean_data.py` | C5 干净赛道数据层：读 `应用数据/sector_clean_master.csv`（37 A股 + 6 港股，全收益指数与固定 ETF 一一对应），增量拉全收益指数日线与固定 ETF `fund_daily` 缓存到 `cache/sector_clean_*.parquet`，失败回退本地缓存 |
| `build_option.py` | ★ 期权策略（**纯中证1000 MO 买 Call 四腿组合**：左侧抄底三触发 + 新增趋势点火腿 E，2026-12-29 晚间定稿，移除黄金模块、排除 Put），输出 `web/option.js`；`ml_data/opt_etf50_hist/` 存 2015-02～2016-10 补齐的 50ETF 期权历史（供长样本研究，勿混入 `opt_daily`） |
| `build_gate.py` | L1 闸门实验脚本（预期类单独成闸门已被证伪，IC4 0.02），产出 `web/gate.js` 仅供研究，页面不使用 |
| `build_factor_factory.py` | 38 个候选因子筛选，输出 `web/factorlab.js` |
| `sector_qdii_c.py` / `update_qdii.py` | 板块策略「方案C」QDII 分支回测与信号 / QDII 日线净值份额增量更新（写入 `A股数据/qdii/`，周六自动任务已接入 `auto_run.py`） |
| `build_regime_ic.py` | 上涨/下跌/震荡/高波动 四状态 IC，输出 `web/regime_ic.js` |
| `fetch_index_val.py` | Tushare `index_dailybasic` → `应用数据/index_val.csv`（token 从环境读，失败保留旧文件） |
| `build_sixdim.py` | **旧版全 A 口径，已被 `build_indexsix.py` 取代，不要再用** |
| `build_market_agg.py` | 全 A 面板 → `应用数据/cache/market_daily.parquet`（2016 起） |
| `build_market_agg_pre2016.py` | 2005–2015 结构指标 |
| `build_industry.py` | 行业/主题聚合 |
| `build_home.py` / `build_btc.py` / `build_silver.py` / `build_astate.py` | 首页、BTC、白银、A 股周期数据 |
| `fetch_api_data.py`、`update_*.py` | 外部数据增量更新（需要密钥，通常用户手动跑） |
| `cycle.py`、`cycle_events.py`、`scoring.py`、`sentiment.py` | 牛熊分段、政策事件、旧打分模块 |

### 每周观察报告（2026-12-05 上线；2026-12-07 定排版规则）

**运营节奏（用户定）：数据更新统一在周六做**（周五收盘数据周六拉全，避开 BTC 半成品 K 线等问题）；周六跑完更新链后依次 build_paper（结算周一挂单用下周二前数据）与周报。
**公众号版排版规则（用户定，勿改回）**：首行不缩进；大标题 16 号；其他标题及正文 15 号；表格 14 号；注脚 12 号。标签全 section（公众号兼容）。

`build_weekly_report.py` → `web/report_weekly.html`（自包含，引用同目录 echarts.min.js，可打印）。
三大板块：① 全球资产本周变动（21 项：A股 7 + 海外 7 + 商品 3 + 债券 ETF 2 + 纳指/比特币，周涨跌条形图 + 明细表）；
② 当前定位（7 指数阶段表 + 沪深300 指标分位条形图，数据读 `web/phase.js`）；
③ 配置策略（方案说明 + 本周评分与六维雷达周对比 + 权重条 + 调仓结论 + 8 指标 + 近 2 年净值回撤，数据读 `web/sixdim.js`/`web/alloc.js`）。
须在 phase/sixdim/alloc 构建之后运行（已注册进 run.py）。**公众号版**：`build_mp_report.py` → `web/report_weekly_mp.html`——原版研报版式的全内联复制版，4 张 ECharts 图先用无头 Chrome 逐张截成 2x PNG（`web/report_assets/`，渲染页 `report_assets/chartshot.html`）再嵌入；用法：浏览器打开 → 全选复制 → 粘贴进公众号编辑器（内联样式与图片随粘贴保留）；注意：纯表格简化版曾被用户否掉（"要之前那个版本"），勿再走删图表路线。公众号版版块（2026-12-05 定版）：一、全球回顾只保留股指+商品+加密（债券类剔除），无明细表，改为周涨跌图 + 归因要点（`report_assets/notes.json` 按 asof 人工维护，缺省用 52 周分位数据注解）+ 年初至今对比图；三、策略含 3.4「为什么是国债+纳指、没有中国股指」数据驱动解释（Top2 得分/52 周强度/A股最高分对比），3.4 策略构建方案卡片已从公众号版删除（网页版保留）。chartshot 渲染页的坑：报告脚本自带 `var D = {...}`，注入数据必须先删掉该行再替换，否则覆盖（曾致 ytd 图空白）。
研报风改版（2026-12-05）：板块一含极值要点解读（周涨跌在近 52 周分位）；板块二含阶段周变动列 + 指标逐项解读表（当前值/分位/周变动/模板解读）；板块三结构 = 3.1 十年业绩（对数轴，vs 沪深300/国债/黄金 + YTD 对比）→ 3.2 信号与持仓 → 3.3 六维逐一详解卡（得分/周变化/构成指标）→ 3.4 方案两栏卡片；**ETF 序列一律用 pct_chg 复权收益重建净值（`etf_series`），勿用 close 比值**（份额拆分会失真——实例：513100 于 2022-01-14 一拆五，close 出现 −80% 假跳空，曾致 build_alloc 纳指"距3年高点"连续三年显示 −80%、2022 全年排名被压制；2026-12-07 已修复 build_alloc 全部 ETF/现金序列为 pct_chg 重建，修复后 gated 14.1%/1.41/−9.4% 基本不变、无闸门版回撤 −20.4%→−13.6%）；build_paper.py 用 open/close 实盘成交价，起建 2026-12 无历史拆分，但未来持仓 ETF 若拆分需人工调整份额（已知局限）；
公众号版二次改版（2026-12-05 晚）：① 归因只保留 `notes.json` 人工条目（勿编造事件归因，缺省回退 52 周分位数据注解）；② 3.1 双图 = 10 年对数轴 + 近 1 年线性图（`perf1y`，切片后必须按首值重新归零）；③ **国债 10 年序列拼接**：511260（10年国债ETF）2017-08 才上市，`bond_series()` 用 511010（5年期）日收益拼前段，图下有注脚；④ 六维表得分 null（状态自适应下该维度权重为 0）显示「未参与」并在说明列追加原因，不改评分口径；⑤ 3.4 改为逐资产列表（每个入选资产一行 + A 股未入选一段），不再是一大段文字。
- **BTC 当天 K 线是盘中半成品**（币安镜像返回未收盘 K 线）：周五白天跑 `build_btc.py` 会把未收盘价写入，收盘后重跑会覆盖修正——周五更新链建议在晚间或周六跑；
- **周报基准日截断**：`wk_ret` 以 A 股最后交易日为 REF_DATE，7×24 资产（BTC/白银）周末数据不计入"本周"（否则周六跑报告时"本周"退化为单日）；海外指数与组合 ETF 已并入更新链：`update_tushare.py global` / `etf`（均在 all 里）；
布伦特用 FRED `DCOILBRENTEU`（滞后 2-3 天，表格"截至"列如实标注）；台湾加权只有 xlsx 源、滞后时自动不出现在周报。

### 网站介绍公众号文章（2026-12-06 上线，同日晚改版）

`src/build_intro_report.py` → `web/report_intro.html`（**站点配色 navy #0A1830 / 电光蓝 #2F6BFF**，全内联，复制粘贴进公众号编辑器）。**公众号兼容硬规则（2026-12-07 踩坑）**：公众号新编辑器会剥离 p/h1/h2/div/table 上的内联样式，只保留 section 上的——所有公众号文章生成器必须全文用 `<section>`（含表格：用 inline-block section 拼行，禁用 `<table>`），并附"一键复制"按钮（ClipboardItem text/html 写剪贴板，保证富文本格式）。report_intro.html 已改造；build_mp_report.py 的周报仍是 p/table 结构，若粘贴丢格式按同法改造。**V3（2026-12-07）重写为系列首篇**：只讲网站用途 + 每周更新预告，策略细节留给第二篇；结构 = 开篇定位 → 三大模块表 → 数据/ML 分量（51 年数据库、60+ 因子周检、GP 挖因子、样本外纪律）→ 每周更新三栏目 → 策略钩子（年化/夏普一句话+下篇预告）→ CTA；配图仅 3 张站点实截图（首页/定位页/策略页），无自绘图表。内容：网站定位 → 六维评分体系 → 历史统计的作用（因子工厂 IC 图、分状态 IC 图、回测纪律）→ 机器学习的作用 → 十年回测。8 张图：5 张 ECharts（chartshot 机制同 build_mp_report.py，渲染页 `report_assets/introshot.html`）+ 3 张站点截图（首页 / 市场定位 / **指数策略页六维打分卡片**，依赖 8765 静态服务器在跑，**不要注册进 run.py**，手动运行）。因子中文名映射在脚本的 `CN` 字典，factorlab 新增候选因子时同步补。

写作口径（用户定，勿改回）：① 第一人称「我」（独立开发）；② 不出现券商/外部机构表述；③ **策略关键参数不披露**（阈值、权重、成本、窗口长度等，防抄袭），只讲框架与结果；④ 首尾各一个 navy 色 CTA 卡片，引导到 `asset-cycle-atlas.pages.dev`；⑤ 六维打分用实盘截图而非自绘图。

技术坑：六维卡片截图靠 `report_assets/radarshot.html`（iframe 嵌 `#a-share/alloc` + body transform 平移），**必须走 http://127.0.0.1:8765 加载**（file:// 下 iframe 跨域，contentDocument 拿不到）；站点截图加 `--force-prefers-reduced-motion`（否则数字滚动动画截到中间值）。A 股页已支持深链 `#a-share/current|alloc|cycle`（app.js renderA 解析 hash 第二段；深链直达 alloc 时会先补跑一次 renderAState 以填充 v-fast 等共享元素）。

### 其它

- `dashboard/`：复盘报告（`run.py` 末尾生成）
- `docs/`、`notes/`、`raw_pdf/`：研究资料，只读
- `legacy/`：2026-11 旧版前端存档，不要改
- `README.md`：偏用户向，部分内容（如「7 大指数」）已过时，以本文件为准

### 期权 PCR 已接入 / 北向受限（2026-12-06）

| 数据 | 位置 | 覆盖 | 状态 |
|---|---|---|---|
| 期权日线（vol/oi/结算价） | `ml_data/opt_daily/opt_daily_YYYY.parquet` | 2015→2026-12-04 | ✅ 已接增量：`update_tushare.py opt`（含在 `all`；按日拉取后过滤 SSE/SZSE/CFFEX，与存量口径一致，不含商品期权） |
| 期权合约信息（call_put/标的） | `ml_data/opt_basic/opt_basic_all.parquet` | 全量 | 静态表，新合约需手动补（影响新上市标的的 PCR，暂可忽略） |
| 北向持股（个股陆股通） | `alt_hk_hold_tushare.csv` | 2016-06→2026-11-13 | ❌ **无法增量**：镜像网关不支持 hk_hold/moneyflow_hsgt（`update_hk` 已做探测快速跳过）。hsgt_top10 可用但 `net_amount` 自 2024-08 交易所改革后为 None——北向个股净买入全市场已停披露，做不出可持续的周度因子，存量仅供历史研究 |
| ETF 份额（=净申赎代理） | `ml_data/fund_share/fund_share_YYYY.parquet` | 2016→2026 | 已用于 share4/share13；tushare 无一级市场申赎明细接口 |

**PCR 因子检验结果**（`build_factor_factory.py` 的 `load_pcr()`，全市场金融期权合计、周频，候选已扩到 46 个）：三个候选 `pcr_vol`/`pcr_oi`/`pcr_vol_chg` 全样本 IC4 均为正（+0.05/+0.074/+0.03，"高 PCR=恐慌见底"的反向逻辑成立），但**近 2 年样本外 IC 全部为负**（−0.14/−0.04/−0.07），按规则全部判「观察」，无一进挑战者。这是真实结果，不要调参美化；若未来 OOS 转正可再评。

### 三份择时研报整合（2026-12-06）

阅读天风《权益择时四维度》/ 华泰《多维择时拆解与重构》/ 浙商《黄金择时再思考》后的落地：

- **mf_main（主力资金净流入增量，CAP）**：天风口径（大单+超大单净额 20 日/120 日日均差、市值标准化），工厂检验全绿（IC4 +0.112、ICIR 1.24、OOS +0.172、增量 +0.099、4/6 指数通过）→ **已进六维挑战者**（`build_factor_panel.py` 构建 → `build_indexsix.py` fp 循环，CHALLENGERS/LABELS 已登记）。数据链：`update_tushare.py mf`（moneyflow 追加模式，已含 all）。
- **未通过（如实记录）**：`pcr_amt50`（天风成交额 CPR 口径，IC≈0 淘汰——它的分位数离散信号在线性 IC 检验下无区分度）；`margin_mom`/`margin_mom_r`（两融短长增量差，双向都试过，OOS 为负）；`pcr_oi50`（50ETF 持仓 PCR 5 日均，OOS -0.03 观察）。不要重复测这几个口径。
- **黄金六维评分体系 V3（当前线上版）**：`src/build_gold.py` → `web/gold.js`。读完八份研报（浙商 2024/2025×2、国盛、申万、西南、东证、东方、平安）后收敛为六维：**CRD 信用**（财政赤字 MA12 同比+、利息支出占比同比+）/ **RAT 利率**（10Y 实际利率 13 周变化−、市场隐含宽松 −(2Y−FF)+、盈亏平衡通胀+）/ **FX 美元**（广义美元同比−、日元瑞郎走强+）/ **RSK 避险**（STLFSI+、VIX+；地缘 GPR 无公开周频数据）/ **FND 资金**（国内四大黄金 ETF 份额 4/13 周变化+，SPDR 无公开源）/ **TEC 技术**（13 周动量+、52 周线+、距 3 年高点+、波动−）。方法论与 A 股六维完全对齐：156 周滚动分位标准化 → 黄金自身四态（±3%/波动分位 0.8）状态自适应权重（分状态 expanding IC、每 4 周重估、IC≤0.02 归零、样本<30 回退等权）→ 维度内加权 → 六维等权。信号：综合分 ≥0 持有 518880，<0 换 511360，滞后 1 周、单边万五。当前（2026-12-04）：综合 −0.28、状态下跌 → 空仓（技术 −0.96/利率 −0.94 拖累，避险 +0.94 支撑）。10 年：8.8%/0.81/−21.2% vs 持有 11.1%/0.82/−33.9%，IC13 0.106，分档近似单调（"极强"档回落至 +2.5%，与过热逻辑一致，未修饰）。双因子（浙商/国盛口径）降为摘要对照行保留在 current.alloc/trade/mom_up/overheat。商品页结构（2026-12-09 v2 与 A 股定位页完全同构）：hero 左 = kicker「当前定位 · 黄金/白银 · 周度」+ 阶段 badge（POS_C 映射：扩张/修复红、回落/收缩绿、震荡灰）+ 决策大字 56px + 「已持续 X 周『状态』· 历史同状态后 13 周中位」+ 阶段结论文案（POS_NOTE）+ **回撤进度条**（当前回撤 vs 历轮谷底区间带+中位竖线）；hero 右 = 「历史同期对比 · 同一阶段」三数字（样本/13周中位/上涨率）+ **六维历史分位条**（近 5 年分位，70/30 阈值偏高/偏低，div 条非 ECharts）；「当前位置」表去重（无 eds-sub，表头自带）。完整历史图 = **金银双线叠加**（各自 1971-08=100 归一，对数轴）+ **事件编号标注**（图上只标 ①②… 防重叠，名称在图下 #P-evlist 对照表）。**坑：build_silver_six.py 曾缺 dim_series 导致右栏空白**——两脚本输出字段必须同步。

原记录：商品页结构（2026-12-09 最终版，与 A 股定位页完全同构）：页面标题固定"当前定位"（资产由 chips 切换）→ hero 左大字信号 + **右栏历史同期指标对比**（六维本周 vs 近一年均值，renderMetalDoc 用 dim_series）→ 当前位置 → **完整历史·关键事件**（全周频价格 log 轴 + 事件 markLine 斜排标注；事件表硬编码在 build 脚本 EVENTS，黄金 12 个/白银 8 个）→ **历史走势对比左右分栏**（左：共识熊市段；右：**相似形态**——当前 13 周路径与历史窗口皮尔逊相关 top3 + 各自后续 26 周，`sim` 字段）→ 评估框架·六维评分。`full`（dates/price/events）与 `sim` 字段在 gold.js/silver.js。
广发报告评估（2026-12-09）：交易结构撤单指标需 Level 2（无数据源）不可引入；非对称退出规则对周频慢信号不对症；**roc5_bias（ROC5+BIAS20 位次合成）落地为弱挑战者**（IC4 0.084/OOS +0.104 过线但 IC13≈0、2/6 指数），已入 factorlab 观察，未进六维。

原记录：商品页结构（2026-12-09 对齐 A 股定位页）：**当前位置**（阶段=520 周分位×13 周动量、统计状态+持续周数、距 10 年高点、同状态历史 13 周收益统计）→ **历史走势对比**（历轮大回撤段：锚点=创 10 年新高周，间距<52 周合并保更高者，每段取锚点后 520 周内 dd 最低点、回撤≥30% 成段，进行中段由 cur 单独展示）→ **评估框架·六维评分**（原六维卡整体后移）。黄金白银同构。**坑**：① pos/hist 片段的 `valid` 变量遮蔽了回测段同名变量（已改 pk_valid）——插入新代码前先 grep 目标作用域变量名；② build 报错务必看 stderr（2>/dev/null 会静默吞掉 AttributeError 并留下旧产物，本轮排查了 4 轮才发现）。前端历史展开卡（已下线，内容并入商品页）：（renderGoldDoc：状态表+净值/综合分图+六维雷达+指标明细含当前权重+分档表）。**组合接入实验（2026-12-06，`src/exp_gold_gate.py` + `WAW_GOLD_GATE=1`，结论：不接入）**：黄金六维闸门叠加到 Top2 组合后年化 11.8→11.2、夏普 1.33→1.27、回撤不变——Top2 动量轮动已完成黄金的第一层筛选，六维闸门属重复过滤，砍掉的恰是"动量仍强但基本面分暂负"的上涨段（如央行购金驱动行情）。黄金评分卡的定位是单资产观察/研究工具，不是组合闸门；代码保留（env 默认 off）。东证 CFTC 持仓因子（样本外夏普 1.03）与 LightGBM 高阶交互因数据/复杂度未纳入；申万"见顶核心=财政赤字收缩+10Y 利率"已体现在 CRD/RAT 维度。
- 华泰路径优选（B 模型）不复刻：与状态自适应权重同构，且其周频夏普衰减至 ~1.0、自认过拟合。期权隐波/偏度因子（华泰最强）待做：需从 opt_daily 结算价反推 IV。

### AFG 中国宏观接入（2026-12-07，三个挑战者全站最强）

`src/import_afg_macro.py`（桌面 `AFG中国宏观数据.xls` 手动月更 → `应用数据/afg_macro_monthly.csv`，已注册 run.py 在 factor_panel 前）→ `build_factor_factory.py` 5 个候选 → 3 个通过检验进六维挑战者：`m1m2_gap_chg`（M1−M2 剪刀差 12 月变化，工厂全场第一 IC4 0.224）、`m1_yoy_chg`、`sf_gov12_chg`（财政发力强度，13 周 IC 0.418 全场最高、6/6 指数通过）。接入后沪深300 综合 IC 0.17→0.21。月频披露滞后统一按 3 周保守 shift（第 3 周起当月数据已全部发布）。未通过的 `m1m2_gap`（水平值，OOS≈0）与 `ppi_margin`（近年失效）留在工厂观察。**月更维护：每月从 Datayes 重新导出覆盖桌面同名 xls 即可（勿改列结构）**。宏观数据的教训兑现：变化率（边际方向）比水平值有效得多。

### 资产相关性热力图（2026-12-09 上线）

`src/build_corr.py` → `web/corr.js`（已注册 run.py，build_home 后）；收益风险数据 `src/build_riskret.py` → `web/riskret.js`。16 资产（世界地图 12 可映射股指 + 黄金白银原油比特币；**台湾加权/新加坡无本地源跳过**）周收益按日历年两两相关（pairwise-complete，<30 周记空）。**海外指数本地数据 2009-03 起（tushare 深度限制），YEAR0=2009**，比特币 2017 起。前端（2026-12-17 从 `b351d30` 恢复原版实现）：此前 `app.js` 缺失 `renderCorr()` / `renderRiskRet()` 导致展开空白，已从 `b351d30:web/app.js` 逐字恢复原函数（`CORR_FLAG` / `corrMatrix` / `heatColor` / `bindCrossHover` / `renderRiskRet`）——首页地图下方两个手风琴按钮（`margin-top:-38px` 贴近地图）：左图「近一年」、右图「近十年」全矩阵热力图（蓝=正相关、灰=负相关，圆形国旗/商品轴标覆盖层 `#corr-flags1/10`，悬停任一格高亮整行整列并显示数值），收益与风险表支持 YTD / 1Y / 3Y / 5Y / 10Y，每列最高值浅蓝徽标、最低值浅灰徽标。

### 实盘模拟盘（2026-12-07 上线）

`src/build_paper.py` → `web/paper.js`（已注册 run.py，build_weekly_report 前）。规则：每周五收盘评分（目标权重与信号日直接读 `alloc.js` 的 `signal`（最近已完成的周五信号 date/picks/f_score/gate_mult），与回测和页面模型目标严格一致；仅在新信号周挂下周一开盘单，不再周中提前挂未来周五单，结算按目标权重差额先卖超配再买缺口、节假日顺延）→ **下周一开盘价成交**（信号到执行隔 1 交易日，模拟真实操作）→ 双边万五、虚拟本金 100 万、允许碎股、收盘价逐日估值。股指腿映射 ETF：510300/510050/159915/588000/510500/512100/563300（中证2000 选华泰柏瑞，日均成交最大）、白银 161226——这 8 只已加入 `update_tushare.py` 的 PORTFOLIO_ETFS（用 open 价，必须随每日更新链跑）。状态持久化 `应用数据/paper_state.json`（持仓/现金/挂单/净值/成交），**幂等**：先结算开盘价已入库的挂单 → 补估值 → 再按新信号挂单；删 state 文件即重置。前端（2026-12-07 重排为五屏）：① 决策卡（持有+持仓+8 指标单排）→ ② 业绩：回测与实盘（主图叠加实盘段——按周取净值、衔接回测末值、红色粗线+实盘起点竖线；指数对照线默认全部收起；图上方 #pp-strip 信息条；成交记录收进展开键）→ ③ 策略怎么工作（六维评分+雷达，原"策略构建"上移改名）→ ④ 持仓与调仓 → ⑤ 研究支撑/策略说明（收起沉底）。renderPaper 只渲染 pp-strip/pp-trades，独立实盘区已删。顶部导航"资产"已改名"当前观察"（子菜单不变）。首笔：2026-12-07 开盘建仓国债ETF+纳指ETF（12-04 信号）。注意：跑实盘结算前必须先跑 `update_tushare.py etf`（周一开盘价入库后才能成交）。

### 研究记录：Top4 配置实验（2026-12-06，结论：维持 Top2）

`src/exp_topn.py`（`WAW_ALLOC_TOPN` 环境变量已留在 build_alloc.py，默认 2）。用户提议 Top4 等权+正分过滤+空位配短融，回测**全面大幅恶化**：gated 年化 14.2→5.9、夏普 1.41→0.59、回撤 −9.4→−28.0。原因：① 截面 z 分均值恒为 0，"正分"≈排名前一半，Top4 必然纳入第 3-4 名的动量中位数资产，而本体系动量溢价高度集中在头部（参照白银案例：+16.4% 贡献全部来自其排名前 2 的 6 周）；② 截面"正分"≠绝对趋势向上，熊市里跌得少的股指照样 z>0，现金缓冲形同虚设，回撤反而放大。**集中度是收益来源而非缺陷，不再测 TopN>2。**

### 研究记录：GPR 地缘指数实验（2026-12-06，结论：不纳入）

十份黄金研报交叉评审后唯一可落地的新数据是 GPR 地缘风险指数（Caldara & Iacoviello，月度 1900 起，`src/fetch_gpr.py` → `应用数据/gpr_monthly.csv`，已落盘保留）。实测接入黄金 RSK 维/白银 IND 维：**黄金 IC 0.034→0.05 但策略 2.9%→2.7%（无改善）；白银显著恶化（8.2%/0.44 → 4.5%/0.30，1980s GPR 高位在崩盘后持续诱多）——已全部回退**。结论：十份研报交叉验证下框架维度无遗漏；黄金长周期（1980-2000）弱的本质是早期样本少导致状态权重学不会，不是缺指标。央行购金仍无公开周频数据。GPR 数据保留，未来若做月度级资产配置可再试。

### 黄金/白银长历史回测（2026-12-06，回测起点 1980）

- **数据源**：黄金定价序列从 518880 换为**伦敦金现货**（`应用数据/gold_brent.csv`，1975 起日频）；白银 2006-12 前拼接 **World Bank Pink Sheet 月频白银**（`src/fetch_wb_metals.py` → `应用数据/wb_metals_monthly.csv`，1960 起，按重叠月比例对齐，URL 哈希段每年变、失败保留旧文件）。两者回测统一起点 **1980-01**（1975 数据 + 3 年预热，覆盖沃尔克顶/亨特顶）。分档与 IC 仍为近 10 年口径，stats 为全期（页面标注"1980 起"）。
- **46 年结果**：白银 策略 8.2%/夏普 0.44/回撤 −77.4% vs 持有 1.5%/0.20/−90.7%，分档单调——长周期大幅有效；**黄金 策略 2.9%/0.28 vs 持有 4.3%/0.32——长周期跑输**（1980-2000 二十年熊市段早期维度覆盖率低：CRD 1980 起、RSK 1990 起、美元广义指数 2006 起，早期靠 TEC+部分 RAT 撑；近 10 年 IC 也因定价序列从人民币金价换美元金价从 0.106 → 0.034）。黄金评分卡的定位应理解为"近 20 年有效、早期维度不全"，展示时勿隐藏此局限。
- 白银 2011-2015 回撤归因（`src/exp_silver_dd.py`）：非缺数据——回撤段评分 74% 周空仓、2013 全年 0% 仓位躲过 −33%；伤口在 2011 顶部急跌（趋势体系通病）与 2014 反弹陷阱（REL 金银比"便宜"信号在单边熊市诱多，expanding 权重对首个大 regime 切换转身慢）。

### 信息架构改版（2026-12-06，按用户《网页改动.docx》+ 二次澄清：定位与策略彻底分家）

- **顶部导航**：首页介绍 / 资产▾（股票→#a-share、商品→#goods、债券·未上线）/ 策略（→#a-share/alloc）。
- **两个独立视图共用一个 view-a section**，靠 hash 第二段切换（renderA 解析 sub：空=current，alloc=strategy 视图，裸 #a-share 一律回定位）：
  - **定位视图**（#a-share）：页头 = 标题"当前定位" + 市场功能栏（A股 on｜美股/日股 disabled，`#ahead-pos`）+ 指数 chips + 定位内容；
  - **策略视图**（#a-share/alloc）：页头 = 标题"策略" + 策略类型功能栏（指数策略 on｜板块/个股 disabled，`#ahead-alloc`）+ 组合内容；
  - **中间的 tab 功能栏已删除**（用户明确要求），showATab 改为切换两个页头的 hidden。坑：`.page-head` 的 `display:flex` 会覆盖 `hidden` 属性，style.css 已加 `.page-head[hidden]{display:none}`。
- **商品页（#goods，深链 #goods/gold|silver）**：chips 黄金|白银|原油(disabled)；六维评分卡（hero 大字信号+状态表+净值/雷达+明细+分档），renderMetalDoc 通用渲染（gold-*/silver-* 容器已搬到本页，研究支撑的两个展开按钮已删）。旧 #gold 重定向 #goods；旧 view-gold 占位页已删。
- 文案口径："9/10 资产池"统一改"11 资产池"（index.html、build_weekly_report.py、build_mp_report.py）。

### 白银入池 + GP 挑战者发生器（2026-12-06）

**白银正式进组合资产池（10 → 11 资产）**：`build_alloc.py` 无条件加入"白银"（伦敦银现货周频，2006 起；可交易工具 161226 LOF/期货有跟踪误差，method 注脚已说明）。对比回测（`src/exp_silver_pool.py`）：gated 组合年化 11.6→14.2、夏普 1.30→1.41、Sortino 1.82→2.03，回撤 −8.4→−9.4。关键分解：**白银持仓仅 6/520 周、4 次调仓全部在 2025-10~12 主升浪**，贡献 +16.4%——截面动量的机会主义持有，非全程暴露。注意与旧结论"白银增量为零"相反（当时资产池无国债/短融、数据源不同），以本次为准。当前白银得分 −1.40 不持仓（动量已退，行为正确）。

**GP 挑战者发生器**：`src/exp_gp_factors.py`（手动跑，产出 `src/gp_factors.json`）→ `build_factor_factory.py` 的 `load_gp_candidates()` 每周随工厂复检。纪律：算子 {+,−,×,÷保护,ts_mean/std/delta/rank(4/13/26/52)}、深度≤3、叶子=因子面板全列+沪深300 价格原语（全 trailing）；train ≤2019 / val 2020+ 切分；入围门槛 |IC_train|≥0.04 且 val 同号≥0.03（高于人工候选的 0.03，多重检验控制）；与现有因子池 |corr|>0.7 丢弃、入选者去重。首轮成果：测试 1898 个表达式、入选 8 个，其中 **gp_1/2/5/6/7 通过工厂完整三重检验成为挑战者**（gp_2 IC4 0.201/ICIR 1.57、gp_7 OOS 0.466，包揽挑战者前五中四席）。**重要警告：工厂的"近 2 年 OOS"与 GP 的 val 期（2020+）重叠，不是真样本外——GP 因子的真实样本外从 2026-12 起向前滚动积累，至少观察 1-2 个季度再谈进评分**。当前仅展示于因子工厂（dim=GP），未进六维评分。重跑 GP 的频率：每季度或因子池大改后。

### 白银六维评分（2026-12-06 上线，同日经五份研报评审）

`src/build_silver_six.py` → `web/silver.js`（已注册 run.py，位于 build_global 后）。黄金六维框架迁移 + 两处贵金属差异调整：**IND 工业·避险**（铜价 PCOPPUSDM 13 周变化刻画工业需求——白银工业占比过半，+STLFSI+VIX，替代黄金的纯避险维）、**REL 相对价值**（金银比滚动分位：高=白银便宜 +；金银比 13 周变化：下行=白银跑赢 +，替代黄金的资金维——白银无 ETF 份额公开数据）。CRD/RAT/FX/TEC 与黄金完全同源。标的：伦敦银现货（silver_daily.csv，2006 起；注意 `build_silver.py` 是**数据抓取脚本**（新浪接口→csv），评分脚本是 `build_silver_six.py`，勿混淆覆盖）。结果（2010-2026）：**IC13 0.266（目前全站最强）、分档完美单调（极弱 −3.2%/39% → 极强 +12.5%/63%）**、策略 11.6%/0.58 vs 持有 5.9%/0.34、回撤 −62% vs −74%、调仓 81 次。当前（12-04）：+0.03 弱看多、高波动状态、金银比 80.8。前端：研究支撑 →"白银六维评分 ＋"（renderMetalDoc 通用渲染器，gold/silver 共用）。

五份白银研报评审结论（中信期货/国泰君安/华安×2/国信）：框架方向全部确认（国泰君安"实际利率定价黄金、美元指数定价金银比"= 我们的 RAT/FX/REL；国信"金银比 2010 年来均值 72、衰退扩张/复苏缩窄"= REL 依据；中信"铜价与金银比负相关"= IND 依据）。**测试后放弃**：美工业产出 INDPRO（与铜价信息重叠、月度滞后 6 周边际价值低，IC 0.266→0.234）；**无数据放弃**：SLV 持仓（无公开 API）、SHFE 库存/内外价差（fut_daily 无 AG）、161226 LOF 份额（fund_share 不覆盖 LOF）；**判定为慢变量不纳入**：矿供给结构（伴生为主）、库存需求比（中信：超 100%，供需缺口对价格影响小）。

### 研究记录：状态 IC 历史库拉长（2026-12-06）

背景：用户提议"拉长样本/改日度"。诊断（`src/exp_state_history.py`，只读）先修正了一个错误前提：**wd 本就 2005 起，价格类因子的状态 IC 历史库一直是全历史**（高波动态 227 周，回退率 2016 后 0%）。真正的短板是 ① 全 A 换手类因子只用了 market_daily（2016 起，高波动态仅 74 周）；② 2016 起的新因子（两融/mf_main/PCR 等）历史无法回溯，只能靠时间积累。日度化被否决：有效样本 ≈ 数据点÷预测期限，周度 520/4 ≈ 日度 2600/20 ≈ 130，日频只增冗余（华泰日频→周频夏普 1.72→1.0 是执行频率差异，非样本量）。

落地改动：`market_daily_pre2016.parquet`（2005-2015，同构列）拼接进 ① `build_indexsix.py` 的 `amount_chg`（成交额/市值 4 周变化，env 展示口径不变）② `build_factor_factory.py` 的 `amount_mv`。效果：mkt_amount_chg 状态 IC 历史库 ×3（高波动 74→227 周），2016-2019 段不再回退等权，当前权重正常估计（w=0.09, IC 0.129）；长样本下工厂检验结论稳定（挑战者，OOS 0.215→0.229）；沪深300 本周分数不变（+0.08），综合 IC 持平 0.169。lowprice/concentration_top5 的 pre2016 数据不存在，无法拼接。

### 研究记录：权重估计窗口实验（2026-12-06，结论：维持 expanding）

`src/exp_rolling_window.py`（手动跑，自动备份/恢复 sixdim.js）对比状态自适应权重的样本窗口：`WAW_ROLL_WIN` 环境变量（0=expanding 默认，已留在 build_indexsix.py 的 state_weights 里）。结果（明细 `src/_exp_rolling_result.json`）：rolling 1 年全面恶化（沪深300 夏普 0.81→0.37，6 指数平均 IC 转负）——样本不足回退等权 + IC 估计噪声；rolling 2 年仅沪深300 略优（夏普 0.91 vs 0.81）但 6 指数平均更差、不稳健；rolling 3 年介于中间。**结论：线上维持 expanding，不切短窗口**；若未来再试，方向是长半衰期 EWMA 软加权，优先级低于新数据（期权 PCR/北向）接入。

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

### 板块策略「本策略」（2026-12-24 定版：高进攻两层 + S1 美联储降息预期港股准入）

- **港股池已扩为 6 组 12 条细分赛道（2026-12-24）**：`sector_clean_master.csv` 扩为 **49 条**（37 A股 + 12 港股），`sector_clean_data.HK_GROUPS` 为 6 组：`港股科技`（互联网/科技/信息）、`港股医药`（医药/创新药/医疗主题）、`港股消费`（消费）、`港股汽车`（汽车）、`港股红利`（高股息/高息精选）、`港股金融`（非银/内地金融）；`SHORT_ETF` 已补 6 条新港股简称。港股池纪律：只按客观流动性（20 日均额 ≥0.1 亿）与相关性审计（≥0.85）及同方向去重筛选，不按历史涨幅挑赛道；上市满 60 个交易日（日频 `pos+60`，已修复曾误写 `+12` 的单位 bug）且点阵宽松信号开启才可入第一层。6 组 12 条优于扁平单独竞争（扁平仅 29.89%，因单赛道 60% 与 A 股组仓位不对称），正式管线年化 34.65%、回撤 −21.81%。

- **页面命名与界面整洁**：页面策略只叫「本策略」（kicker `STRATEGY · 本策略`、图例与统计表行名一致，不出现 C5 等名字）。第一屏与 CTA 模板一致（左 kicker+大字+色条+一行图例；右 3 个 `.kvr`：当前主线/仓位闸门/回撤幅度），不挂解释长段；所有规则解释集中在「本策略怎么工作」及 `#ss-doc` 卡片。界面任何位置不出现 `S1` 代号，统一写「美联储点阵宽松信号」（内部 JSON 键名仍用 `s1_on` 等）。`主线催化观察`（`#ss-s-pool`，现标题「事件催化与动量对照」）已于 2026-12-24 迁到板块观察页 `#a-sub-sector` 底部（`#a-share/sector`）并**去重重排**：已删去影子交易流程图与重复的进攻分/120日超额/拥挤度列及重复事件长表，改为左右两张对称 4 列小表（主题动量排名、7日催化净热度、近7日利好/利空条数、按行去重的代表事件标题，`cat-tbl` 样式，候选事件由 `build_catalyst_pool.py` 的 `top_ev` 提供前 5 条并在前端按 `usedTitles` 去重），不再出现在板块策略页 `#sector`；`renderCatalystPool()` 挂在 `renderA()` 的 `aTab === 'sector'` 分支渲染，板块观察页右上「查看板块策略」按钮已按用户要求删除。指数策略（`build_alloc.py`）不含港股。
- **第一层主线池**：20 个 A 股主题（`theme_daily` 市值加权 `ret_mv`，剔除「其他」，内部 80/20 分位得分，固定不受港股影响）+ **条件性 3 个港股主题组**（港股科技：港股互联网/港股科技；港股医药消费：港股医药/港股消费；港股红利金融：港股高股息/港股非银）。港股组信号 = 子赛道全收益指数日收益等权平均合成组净值后算 120/20 超额，再用 `_emp_pct` 映射到 A 股 20 主题的分布标尺（**禁止把港股直接塞进 A 股 rank 分母**）。
- **港股准入条件（同时满足才可参与竞争）**：① 美联储点阵宽松信号 S1 开启 = 点阵图隐含明年末降息 `cut_y1_bp >= 50` 且声明 `stmt_sc > -3`（`sector_clean_data.load_fed_signal` 读 `cache/hk_fed_fomc_events.csv`，会议日期 +1 自然日后 ffill 对齐交易日，PIT 无未来函数）；② 该组 2 只固定港股通 ETF 均已上市满约 60 交易日（`searchsorted(list_date) + 12` 个信号周索引位置）。**S1 关闭时港股组从 `row_t` 移除**：若 `cur_theme` 是港股组，下一信号周自动失去缓冲资格切回 A 股第 1 名（执行仍在下一交易日开盘）。
- **换主线与第二层**：第 1 名领先 `cur_theme` 超过 `MAIN_BUF=3.0` 分才换主线；**最高得分精确并列（差 ≤1e-6）时，选近 20 日相对沪深300超额收益更高者**（`rs20_t_disp`），其次 120 日超额、名称——禁止回退 `idxmax()` 按列序裁决（同分列序曾把煤炭排在食品饮料前）；主线内按全收益指数得分选 Top2（60%/40%，单赛道 60% 余下短融）；港股组内赛道用 `sig_hk_track`（映射到 37 个 A 股赛道分位标尺），ETF 固定（6 只代码见 `sector_clean_data` 主表）。
- **进攻型三级闸门 + 国债余仓增强（2026-12-24 组合版）**：`GATE_FULL_TH=-0.15`、`GATE_HALF_TH=-0.65`（清仓线从 −0.5 放宽到 −0.65，半仓系数保持 0.5）：F≥−0.15 → 1.0，−0.65≤F<−0.15 → 0.5，F<−0.65 → 0。余仓按国债趋势过滤：`load_bond_series` 读 10 年国债ETF（`511260.SH`，`sector_clean_etf_daily.parquet` 中 `track='__BOND10__'`），`close > MA60`（`BOND_MA_N=60`，上市未满 60 日 False）配国债（回测键 `_BOND_`、模拟盘真买 511260 份额），否则短融 `_CASH_`（计 511360 收益）。回测 `w_new` 字典含 `_BOND_`/`_CASH_` 并算 `turn*COST*2`（复现 34.59%/回撤 −22.40%/夏普 1.32/水下 323/换手 13.33）。已证伪：单赛道补满 100%、半仓系数 0.75、取消半仓档均降低收益放大回撤；黄金/红利低波替代不如国债。评估报告在桌面 `02_板块轮动策略/离线评估_短融替代方案/评估报告.md`。页面 `current.picks` 为权益标的、`all_picks` 含国债ETF，色条图例用 `all_picks` 显示国债蓝色段。执行：周五收盘信号、下一交易日开盘价成交，单边万五按换手双边扣除。
- **已验证回测（2017-01 ~ 2026-12-23，严格 ETF 60 日约束、无截面污染）**：年化 31.00%、最大回撤 −23.55%、夏普 1.23、卡玛 1.32、最长水下 323 交易日、年换手 9.81（同分 20 日超额裁决版；12-18 最新信号主线为食品饮料：酒ETF 30% + 食品ETF 20% + 短融 50%）。超额全部来自 2024-09~10、2025-02~03、2025-05~08 三段真实港股持仓（2017–2023 分年收益与纯 A 高进攻版完全一致）；缓冲 2/3/4 分邻域均优于同缓冲纯 A；单边千一成本下年化仍 30.1%。曾比较过「港股独立闸门（不乘沪深300闸门）」年化 31.41%，用户拍板选统一闸门减少特例。
- **FOMC 事件表维护**：`cache/hk_fed_fomc_events.csv` 当前已含到 2026-12-09 议息会议（S1 当前 False，隐含 −47.5bp）。**下次美联储议息会议（2027 年 1 月下旬）后必须更新该 CSV 并重跑 `build_sector_strat.py`**，否则 S1 信号不会随新点阵图刷新。原始官网 HTML/SEP 解析脚本与缓存见桌面 `02_板块轮动策略/探索_干净口径与港股/`。
- **模拟盘** `应用数据/sector_strat_state.json`：`version="v4_c5_clean"`，兼容港股 ETF（价格取 `sector_clean_etf_daily.parquet` + `alt_etf_daily.csv`，含 6 只港股通 ETF）。迁移保留净值与成交，挂单 `exec_date` 严格晚于今天；`data_max` 以 `INDEX_CSV` 沪深300 正式日线最大日期封顶，防止盘中部分 K 线提前结算收盘净值。
- **模拟盘严格周频纪律（2026-12-24 修正）**：`run_sector_paper` 只在出现**新的周五信号日期**（`signal_date > last_signal_asof`）时挂下一交易日开盘单，**严禁因模型参数升级在周三/周四发 `need_rebal` 周中纠偏单**。2026-12-24 已撤销此前模型升级误发的「12-24 开盘改煤炭」单，模拟盘继续持有 12-21 成交的酒ETF+食品ETF 至 12-25 周五出新信号、12-28 开盘执行。Hero 大字/色条展示「最新信号目标」，业绩区上方「实盘持仓记录」行同时展示模拟盘「实际持仓」并注明两者差异。
- 板块观察页 `#a-sub-sector` 五维评分标注「热度观察 · 非买卖信号」。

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

### 板块策略页「本策略（含QDII）」分支与对照模拟盘（2026-12-28）

- 实现文件：`src/sector_qdii_c.py`，由 `build_sector_strat.py` 调用并写入 `web/sector_strat.js` 的 `c_branch` 字段（不改主策略 `backtest` / `metrics` / `paper`）。
- 页面命名：对用户统一叫「本策略（含QDII）」（不出现「方案C」「S1」字样），内部代码模块名仍为 `sector_qdii_c`。
- 规则：油气 QDII 并入石油石化子赛道池；嘉实 159518 与富国 513350 同指数固定只用嘉实，华宝 162411 与 159518 同美股 E&P 聚类最多选 1 只（同分优先低费率 ETF）；科技/生物科技/消费 3 个 QDII 组独立进第一层。QDII 净值信号滞后 2 个 A 股交易日防未来函数；准入：上市满 60 交易日、20 日均成交 ≥0.3 亿、20 日均溢价 ≤12%。
- 收益图与表格：`#ss-nav` 主图只画 3 条净值线（本策略、本策略（含QDII）2021起分叉、沪深300）；下方 `#ss-ex` 独立 120px 超额小图（本策略超额 + 含QDII超额，y 轴 splitNumber=3）；`#ss-dd` 双回撤线（本策略 + 含QDII），`#ss-dd-bar` 4 个区间胶囊（含QDII最大回撤/含QDII最长水下，悬停点击高亮 `__ddWinEx` 区间）；`#ss-stats` 为 3 行表（本策略 2017起、沪深300 2017起、本策略（含QDII）2021起）。上方两行除待执行外也显示净值（142px/178px 固定网格列，保证待执行 badge 左对齐）。
- 两个并排按钮：`#ss-ppbtn`「本策略」与 `#ss-pcb-btn`「本策略（含QDII）」，手风琴互斥展开各自持仓与成交表（`#ss-ppdoc` / `#ss-ppcdoc`），按钮绑定代码在 `bindDocToggle` 调用处。
- 模拟盘对齐与状态：C 模拟盘起始日与主模拟盘 `sector_strat_state.json` 的 `inception` 一致（当前 2026-12-18）；起点不一致时 `init_c_paper_state_replay` 按 100 万现金与历史周五信号、真实开盘价逐日重放建仓一次（会生成当日之后的下一交易日待执行挂单），此后由 `run_sector_paper` 增量维护，不回溯已成交仓位。C 状态文件 `APP_DATA/sector_strat_c_state.json`（version `v1_qdii_c`），独立于主模拟盘。
- QDII 原始数据：`A股数据/qdii/`（更新脚本 `src/update_qdii.py` 已接入 `auto_run.py` 周六任务）。


### 2026-12-28 全站审计修复与命名约定（重要）

- **界面统一叫「实盘」，但底层仍是 paper 模拟账本**：用户明确要求全站不出现「模拟盘」「实盘模拟」字样（所有标签、图例、按钮、规则说明均统一为「实盘」「净值」）。代码里的 `paper` 字段、`paper.js`、`sector_strat_state.json` 等文件名保持不变。编辑者不得因此误以为连接了真实券商交易，也不得在界面文字里加回「模拟」二字。
- **期权真实账本已建立**：`build_option.py` 的 `build_option_paper_account()` 逐日按回放持仓与真实结算价记账（含佣金与 2.5% 滑点），状态写 `APP_DATA/option_paper_state.json`（version `edge_v2_real`），不再是静态 `nav=1.0`。`build_strategy_monitor.py` 对期权读取其逐日 `history`（`min_points=30` 个交易日，未满标「样本积累中」），同期回测基期取 `start` 当日或之前最近净值对齐。
- **CTA 目标波动与口径**：用户已选定目标波动 **TV=20%**（`build_cta.py` `TARGET_VOL=0.20`，不固定加利息）。首屏指标与主图曲线用 **2012 起全期口径**（与首屏年化一致），主图画「本策略(2012起) + 经典海龟(2012起) + 实盘」；下方 `#cta-stats` 只保留 2012 起全期 5 列对比（本策略 + 经典海龟 `classic_full_stats`，用户明确要求去掉所有 2017 起行与区间列）。严禁对缺失区间 `fillna(0)`，严禁前端硬编码指标；改规则参数时不要改 `VERSION`（`top8_v1`），以免清空 `cta_paper_state.json` 实盘净值历史（未成交旧挂单按新目标自动刷新）。
- **静态资源版本号**：统一由 `src/bump_asset_versions.py` 按文件内容 MD5 前 8 位刷新 `index.html` 全部 `<script src>/<link href>` 的 `?v=` 以及 `window.WAW_BUILD_V`（供 `sector_weekly.js` 懒加载）。已接入 `run.py` 末尾和 `scripts/build-static.mjs` 开头；手动改完前端 JS 后也可单独跑 `/usr/bin/python3 src/bump_asset_versions.py`（幂等，内容不变则版本不变）。
- **导航与命名**：顶部「投资策略」保持普通按钮链接 `#invest`（用户明确不要下拉菜单堆选项）；`#invest` 页保持原版三卡布局与原版「指数策略/板块策略/CTA 策略」短按钮名，未经用户确认不得改卡片分组或文案。策略命名：用户曾指定板块策略叫「本策略」（后续对含QDII分支叫「本策略（含QDII）」），页面标题文字尽量简短、不在页面正文堆解释性小字（用户反感 AI 式解释段落，规则只放「规则说明」展开块）。小节标题统一「策略怎么工作」。板块页上方两行用 `.ss-paper-row`（桌面三列、手机两行自适应），`#ss-stats` 为 7 列对应 `min-width:640px` + `19%/13.5%` 列宽。全站表格上方的虚拟盘信息在界面文案中一律称「实盘」。

- **首页「今日阅览 N 人」计数器**（2026-12-29 用户要求加在主页）：位置在全局页脚 `.site-foot` 左下角 `.site-foot-l#today-visit`（与右侧个人信息同为纯文字 `.site-foot-l` 格式，无边框无圆点）（右下角为个人信息：微信 saviorbill 可点击复制 + 公众号「逆势而为」，页脚元素在 `</main>` 后全站可见）。后端用公共免费接口 **Abacus**（`https://abacus.jasoncameron.dev`，支持 CORS，无需账号）：key 为 `asset-cycle-atlas/visit-YYYY-MM-DD`（按日期建 key 实现每日零点自然清零），逻辑在 `app.js` `initTodayVisitCounter()`：当天首次用 `/hit/` 递增 1，并用 `localStorage(waw_today_visit_v1)` 标记，当天后续刷新用 `/get/` 只读不重复加。属「同一浏览器当天去重」人数口径（换浏览器/清缓存/无痕会算新访客）。失败降级显示上次缓存或 `—`，不阻塞页面。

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

- **字号阶梯（2026-12-07 统一，新增内容必须遵守）**：注脚/图例/轴标签 10.5–11.5px；标签/表头/注脚 12.5px；正文/表格 13px；强调正文 14px；小标题 15–17px；**指标数字统一 20px**（.mrow/.stat-col 等）；**决策大字统一 56px**（定位"趋势下行"/策略"持有"/商品"看多"三页同级同尺寸）；页面标题 .h1 78 / .h2 42（响应式已有）。禁止再引入 13.5/14.5/15.5/17.5 等半档字号。
- **数字规范**：所有数字列/指标数字必须带 `font-variant-numeric: tabular-nums`（表格 .ind-table td 已全局带）；涨跌色用 --up 红 / --down 绿（A 股习惯）。
- **分段功能键（2026-12-18 全站统一）**：所有胶囊分段切换键统一用 `.seg > .seg-btn`（或 `.wks-seg`）——浅灰轨道 `#F1F4F9` + 8px 圆角，选中项为白色浮起块 `#FFFFFF` + 细阴影（`box-shadow: 0 1px 3px rgba(10,24,48,.09), 0 0 0 1px rgba(10,24,48,.04)`），不再使用深藏青底白字。资产选择 chips（`.chip-btn`）不在此列。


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
- **index_global 源端坏点（2026-12-10 已修复）**：SPTSX 在 2026-02-02 ~ 09-04 整段量级错误（收盘 ~1000，正常 ~32000；Tushare 网关自身库就是错的），导致首页回报率矩阵出现 +3486.3%、相关性被污染。已用东财（akshare `index_global_hist_em`，代码 `加拿大S&P/TSX`）修复 all.parquet 并备份原文件为 `index_global_all.parquet.bak_20261210`；同期补上了 2026 年 1 月整月缺口（曾 12-31 直接跳 02 月）。`update_tushare.py update_global` 已加量级守卫：与已落盘最后收盘价比，跳变超 10 倍即丢弃并告警。KS11 2026-07-31 +17.9%、IBOVESPA 2026-10-26 −13.9% 经东财交叉核对属实，未动。
- **FRED 的 ICE BofA 高收益利差（BAMLH0A0HYM2）2023-12 起被限流**（授权原因，只有滚动 3 年窗口），已改用 Moody's Baa − 10Y 国债（`DBAA − DGS10`，1986 年起公开完整）做信用利差；`fred.py` 只做增量更新，某序列异常短时删缓存重拉。
- **中证2000 没有估值**：`932000.CSI` 在 `index_dailybasic` 返回 0 行，走价格分位代理，属正常。
- **很多指数预测力弱**：当前 13 周 IC 大致为 沪深300 快 0.24 / 慢 0.07 / 综合 0.14；中证500、1000、2000、创业板、科创50 多数在 0 附近甚至为负。这是真实结果，不要通过调参把它「做漂亮」；置信度低就是低。
- **`build_sixdim.py` 是旧全 A 版本**，已不在 `run.py` 中，别改错文件。
- **README 有过时内容**（如「7 大指数」），以本文件为准。
- **字体子集**：`web/fonts/noto-serif-sc.woff2` 只含部分汉字；新标题出现方框就是缺字，要重新生成子集（覆盖 GB2312）。
- **工作目录会漂移**：工具调用之间 `cd` 可能不保持，命令里用绝对路径。
- **定时任务（2026-12-25 改为周六自动更新 + 只更新网站数据）**：launchd `com.ashare.fupan.auto` 通过 `launch_auto.py` 每 **15 分钟** + 登录/唤醒 `auto_run.py`（非阻塞 `fcntl` 锁）。`auto_run.py` 内部硬规则：**①仅周六（`weekday()==5`）执行**，周六任意时段电脑开着就会跑；②若 `.last_auto_run`（`资产数据/A股数据/validation/`）里的日期 ≥ **本周五日期**则跳过——因此用户周五晚/周六提前要求手动更新，或手动更新成功后的统一约定：**手动全量更新成功后把当天 `YYYY-MM-DD` 写入 `validation/.last_auto_run`**（若用户在周四及更早手动更新且明确说本周六不用再自动更新，写入本周五日期即可），周六任务即自动跳过；③成功后写入今天日期，同一周六后续唤醒不重复跑；④调用 **`run.py --site-only`**（新增参数）跳过 `build_weekly_report.py`（周报 `web/report_weekly.html`）和 `build_mp_report.py`（公众号版 `report_weekly_mp.html` 与截图），**周报暂时不出**；保留 `build_weekly_changes.py`（网页组件数据）。不带参数的手动 `run.py` 仍会生成周报（除非用户明确要求）。另外 `update_tushare.call` 已于 2026-12-25 修复超时卡死（守护线程 `join(timeout=25)` 超时即弃，不再用 `ThreadPoolExecutor` 阻塞等待）；中证全收益指数（H/CNY 系列）晚间才发布当日值，未发布时板块策略信号滞后到前一交易日。

---

## 10. 当前状态与待办

已完成（2026-12-03 三层框架重建，P0–P3）：

- **L0 因子面板**：`build_factor_panel.py`，570 周 × 52 因子，point-in-time 纪律（盘后字段 T+1、周五信号下周执行），数据字典在 `docs/因子面板-数据字典.md`；
- **L1 闸门**：预期类因子（IF 基差反向 / 净涨停反向 / 持仓 PCR / 融资余额反向）以挑战者（权重 ×0.5）并入快频分，沪深300 IC4 0.13→0.176、IC13 0.24→0.273，规则最大回撤 −17.3%→−15.0%；「预期类单独做闸门」已被 `build_gate.py` 证伪（IC4 0.02），不要走回头路；
- **L2 大类资产配置（2026-12-03 升级）**：`build_alloc.py`，**9 资产 = 7 股指 + 黄金ETF(518880) + 10年国债ETF(511260)**，空仓信号清出的股票仓位换**短融ETF(511360，不进打分池)**（`alt_etf_daily.csv` 已补至当日；ETF 无自动更新命令，用 `update_tushare.get_pro + fund_daily` 按代码补）。截面 z 分（52 周相对强度分位+ / PE 分位−（仅股指）/ 距高点+ / 波动−）选 Top2 + 排名缓冲。实验记录：5Y→10Y 夏普 1.26→1.42（久期长避险涨幅大）、短融代现金再 +0.04、**原油(501018)入池变差（6.9%/0.92/−17.1%，QDII 展期损耗+高波动被动量反复埋，已评估未采纳）**。最终：年化 +9.4%、夏普 **1.46**、回撤 −8.2%，rank IC 0.102（近 2 年 0.097）。注意：债+金历史持仓占比约 75%+，组合性质偏稳健，收益部分依赖 2016–2026 黄金与债券牛市——已披露的结构特征；
- **政策时间轴**：`build_ptimeline.py` → `web/ptl.js`。数据源 `应用数据/policy_meetings.csv`（顶层会议 61 条，2016–2026-12-10 已逐条联网核实，含"内容变化"列，**人工维护**）+ `policy_events.csv`（政策行动，**既供时间轴展示，也驱动六维政策面 pol_f 脉冲评分**）。2026-12-10 已补 12-07 政治局会议与 12-10 中央经济工作会议（均按「高层定调」+1.0，沪深300 快频 −0.26 结论不变）。每个事件带会后 20/60 交易日沪深300 实际涨跌（事件研究口径）。页面区块在回测与历史对照之间（`ptl-chart` / `renderPTL`），默认视野 2015 年起；
- 页面三层结构：闸门（持有/空仓）→ 配置（买哪个）→ 历史对照，附录折叠。
- **首页「收益与风险」表（2026-12-11 替代原资产回报率双热力图）**：`src/build_riskret.py` → `web/riskret.js`（旧 `build_ret.py`/`ret.js` 已删），YTD/1Y/3Y/5Y/10Y 五档统一截止日（各资产最新日的最小值，跨市场休市按 ≤end 最近收盘对齐）；无风险利率取**窗口期初 1 年期中债国债收益率**（`应用数据/cgb_1y_daily.csv`，由 `build_riskret.load_rf` 自动增量拉取 akshare `bond_china_yield`），不用 10 年期（避免久期错配）也不用美债（避免币种错配）；历史不足窗口 10% 的资产显示「—」；比特币 2017-08-17 前的日线用 `build_riskret.load_btc_long` 从免 key 的 `api.blockchain.info` 跨交易所美元均价补齐（缓存 `应用数据/btc_long_daily.csv`，2014-12 起，与币安重叠期中位价差 −0.05%），并按 7×24 交易以 365 日年化波动（其余资产 252 日），10Y 档已可正常计算。

待办 / 可做：

- L2 慢变量风格层（东吴二维：成长/价值 × 大小盘，宏观数据 M1/社融/SHIBOR 已在本地）未做；
- **L2 已证伪的变体（2026-12-03 实验，勿重测）**：成长池去 PE（夏普 0.70→0.62，PE 惩罚实为泡沫保护）、RS13 改短窗 RS8/混合（更差）、RSI 叠加或替换（更差）、RPS 叠加在 RS13 之上（无增量，替换才有效）、市场级政策脉冲×指数敏感度（无增量）、SHIBOR 流动性倾斜（无增量，利率信息已被价格吸收）、多特征叠加（换手升、夏普降）；
- **广发行业轮动复现（2026-12-11，`src/exp_gf_industry_rotation.py`，结论：不复现、不接入）**：已缓存 104 个申万二级指数日线于 `ml_data/sw_l2_daily/`（akshare `index_hist_sw`，板块研究可复用）。①纯价格版（MA180/MA1100 后40 ∩ MA40/MA180 前35，82 行业）：2016-04~2022-01 超额 +4.47%/年（研报表2 为 6.6%–8.3%），但 2022-02~2026-11 发布后样本外超额 −1.18%/年（IR −0.24）；②四因子版：本地无 Wind 历史一致预期 ROE（`alt_report_rc_tushare.csv` 仅 2026-05 后），用已披露 ROE 同比改善代理（fina_indicator 2018-03 起）+ 北向/大单资金流代理，2019-04~2026-11 年化超额 −4.69%/年（IR −0.51），叠加后反而拖累。勿将滞后 ROE 改善当作前瞻一致预期。
- **商品期货海龟 CTA（2026-12-11，`src/fetch_cmdty.py` + `src/exp_turtle_cta.py`，研究完成未上线）**：缓存 25 个商品品种（含生猪 LH、碳酸锂 LC、多晶硅 PS）主力映射与 1,679 个合约日线于 `/Users/kunrongcai/Desktop/资产数据/商品数据/fut_cmdty/`（2026-12-11 已从 ml_data 迁出，统一由 `config.CMDTY_DIR` 指向）（网关支持 fut_basic/fut_mapping/fut_daily）。连续复权（close/pre_close 链式）+ 原版 S2 规则（55 日突破/20 日离场/2×ATR 止损/4 次金字塔，次日开盘成交，单单位 1% 风险，总敞口≤3 倍）。2012-01~2026-11：完整海龟年化 +17.0%、夏普 0.79、索提诺 1.14、回撤 −46.8%（2016 +103.8%、2020 +88.8%，2022 −23.4%）；不加仓多空年化 +11.3%、夏普 0.66。生猪+碳酸锂+多晶硅 2023 起组合年化 +25.7%、夏普 1.25、回撤 −16.6%。**对比**：A 股行业指数海龟（`exp_turtle_industry.py`）夏普仅 0.26–0.33——印证海龟依赖多品种+多空+杠杆，在股票行业上失效，在商品期货上成立。**坑**：止损线须用昨日已确定的值判断今日盘中触发；盈亏记账统一用权益占比而非金额再复利。若上线 CTA 策略页可复用本管线，需补合约乘数取整与保证金精确模型。**改进版对比（2026-12-11，`src/exp_turtle_improved.py`）**：V0 原版海龟（2012-2026）年化 17.5%/夏普 0.80/回撤 −46.8%；V1 多周期集成（20/10+55/20+120/60 投票，纯通道离场）单独用夏普反降至 0.60（回撤 −55.2%）；**V2 组合目标波动 12%（20 日 EWMA，滞后 1 日）夏普升至 0.91、回撤砍半至 −20.2%（年化 11.1%）；V3 加 ER120≥0.08 过滤夏普 0.93、回撤 −19.3%（2016-2026 夏普 0.71 vs 原版 0.70，卡玛 0.60 vs 0.37）**；V4 加 3.5×ATR 收盘止损几乎无增量。结论：多周期+目标波动+ER 过滤显著改善风险调整后收益，上线建议采用 V3。**收益找回实验（2026-12-11，`src/exp_cta_enhance.py`，缓存 `fut_cmdty/carry_panel.parquet`）**：目标波动 15% 基线下，A1 15%/A2 18% 仅线性放大收益；B1 0.25ATR突破确认+ER加权变差（夏普 0.66，勿用）；**C1 趋势×基差复合（贴水同向满仓/升水反向半仓）夏普 1.21、回撤 −18.9%；D1 板块等风险预算（单板块≤总单位1/3，去黑色/金属拥挤）夏普 1.52、回撤 −18.1%；C1+D1 叠加（目标波动15%）年化 28.9%、夏普 1.68、索提诺 2.53、回撤 −14.8%（2012-19 夏普 1.83、2020-26 1.52），目标波动 10% 时回撤仅 −9.8%、年化 19.6%**。**10 万可执行方案 1（商品 ETF 趋势择时，`src/exp_commodity_etf_trend.py`）**：6 只商品 ETF/LOF（黄金518880/白银161226/豆粕159985/有色159980/能化159981/原油501018）用对应期货三通道多头+ER≥0.08+基差>−5%择时，单只≤25%，空仓转短融511360。2020-02~2026-12 年化 11.2%/夏普 0.95/回撤 −14.4%（远好于 10 万期货整数手版的 2.6%/0.32/−27%，但跑输商品 ETF 等权买入持有的 14.2%）；与 A股轮动 50/50 组合夏普 1.38–1.46、回撤 −9.9%~−10.4%。严格贴水口径会把黄金长期挡在门外（仓位仅 12%），不宜采用。注意：实盘按合约乘数取整手数（黄金/原油单手名义本金大，100 万账户需替代工具），且未计涨跌停无法平仓风险。**四份券商研报迁移检验（2026-12-11，`src/exp_cta_reports.py`，均不采纳）**：在 C1+D1 基线（2012-2026 年化 28.9%/夏普 1.68/回撤 −14.8%）上：①国信 ΔTNR>0+连续概率仓位（`exp_cta_reports.py`）夏普降至 1.38、回撤扩大至 −26.3%（概率递推延缓离场）；②东吴道氏理论回归动态通道（窗口法 x=3 已确认点，无未来函数）夏普 1.68、回撤 −15.9%，与水平通道基本持平；③东吴日频 DOV（|ΔOI|/vol，>30日85%分位且>5日均值）过滤夏普降至 1.58（DOV 原设计为 IF 隔日反转信号，不适用多周商品趋势）；④湘财 ATR 浮动止盈止损（0.5×ATR14 止损、赔率1.5/2/3止盈）针对日内 DualThrust，且原文对橡胶（夏普0.85→0.70）、铁矿（0.62→0.50）即为负优化，仅利好甲醇等震荡品种，与 V4 结论一致。**后续两项验证（2026-12-11，`src/exp_cta_curve_and_blend.py`）**：①三点期限曲线斜率+近端曲率（缓存 `fut_cmdty/curve_panel.parquet`）夏普 1.68→1.70、回撤 −14.8%→−14.1%，增量微小不单独上线；②**CTA（C1+D1，15%波动）× A股大类资产轮动 Top2 组合（2017-01~2026-12，518 周）：周收益相关仅 0.086，50/50 组合年化 19.0%、夏普 1.82、索提诺 3.02、回撤 −8.55%（单策略分别为夏普 1.42/1.32、回撤 −12.9%/−13.5%）；70/30 组合夏普 1.84、波动 9.1%**。多策略组合是确定性最高的提升方向，可作为 CTA 子页上线后的组合层扩展。

**CTA 策略页已上线（2026-12-11）**：`src/build_cta.py`（已注册 run.py，在 build_alloc 后）→ `web/cta.js`；页面 `#cta` 完全复用指数策略模板（eds-hero / wbar / mrow / nav+dd 图 / arank / eds-doc），含 25 品种信号、多空敞口图、分年度、模拟盘（`应用数据/cta_paper_state.json`，起建 2026-12-10）。指数策略页（`renderAlloc`）同步新增「50%轮动+50%CTA」曲线（#C77D2E）与统计行。**精简品种实验（2026-12-11，`src/exp_cta_simplify.py`，未改线上）**：Top 8（单板块≤2、排名缓冲带+8）平均持仓 7.0 个、年化 30.6%、夏普 1.87（优于全池 1.81）、回撤 −13.0%，每周平均变动 2.05 个、单笔中位持有 5 周；Top 5 降至每周 1.4 次但收益降至 23.4%、夏普 1.52。已于 2026-12-11 切换为 Top 8（build_cta.py），模拟盘改为「周五出信号、下周一开盘成交」（`cta_paper_state.json` version=top8_v1，首期 2026-12-14 开盘建仓 8 个品种；旧 16 品种测试状态备份为 .bak_v0_16pos）。Top 8 回测：年化 30.6%/夏普 1.87/回撤 −13.0%/最长水下 182 交易日。金银完整历史主图事件标注改为散点系列：横向数字（奇偶错层 offset）、悬停显示事件说明、删除底部文字对照表。坑：唐奇安状态机必须先判断离场再判断开仓；成本系数为双边万四 0.0004 勿写成 0.02。配套 `src/screen_cta_universe.py` → `应用数据/cta_universe.csv`（近 3 年滚动 ER120≥0.09、假突破率≤50%、ATR≥1%）：2026-12 首次筛选核心池仅 AU/LH、观察 PS（LC 近 3 年假突破率 57.1% 被剔，全历史夏普仍 1.19——硬过滤会导致池子过窄，建议按核心 1.0/观察 0.5 权重使用，每半年重筛）。
- 指数专属制度事件（如科创板未盈利上市）无指数标签、样本太小，不可量化回测；如需要走「人工事件观察」覆盖位，不进自动评分；
- **期权隐波因子与期权 overlay（2026-12-10 评估后已移除，勿重启）**：曾合成 IO/MO 隐波溢价/期限结构/偏度因子并回测备兑+领口 overlay——单沪深300 仓位夏普 0.63→0.86，但叠加到 Top2 全组合 7 年累计贡献仅 +0.79%（Top2 弱市已自动切向黄金/国债/纳指，功能重叠），用户决定不做；脚本与数据已删。PCR 挑战者仍保留。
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


**商品期权趋势价差（第二套期权策略实验，2026-12-11，`src/fetch_cmdty_opt.py` + `src/exp_cmdty_option_trend.py`，不采纳）**：商品期权日线 954 天存于 `商品数据/opt_cmdty/`（注意：郑商所 3 位年月代码需按 2020+数字解析，fut 字典键带交易所后缀）。10 万本金按 Top 8 信号做牛市/熊市垂直价差（单笔权利金≤0.8%、总权利金≤5%）：2023-01~2026-12 年化仅 0.34%、夏普 0.11、回撤 −7.9%（2025 大趋势年 −4.7%）。失败原因：黄金 1 手价差权利金 1.7 万、铜 6 千、白银 4 千，5% 预算（5 千元）把最强趋势品种全部排除，只能做螺纹/豆粕/玉米等震荡品种；且卖出虚值腿在单边市封顶收益、震荡市持续耗 Theta。结论：10 万资金做商品配置，ETF 趋势择时优于商品期权价差。


**商品ETF并入方案对比（2026-12-11，结论：不并入 L2，采用剔除金银的互补卫星仓）**：①方案 B（豆粕/有色/能化ETF并入 `build_alloc.py` 14 资产池，`WAW_ALLOC_CMDTY=1` 可测，默认 0 关闭）：2020-02~2026-11 年化 12.7%/夏普 1.07/回撤 −18.1%，显著差于原 11 资产池（16.0%/1.38/−12.9%）——商品期货ETF在 2022–2023 反复以高 52 周动量进 Top2 后均值回归（换手 1.9→2.6 倍）。②方案 A（商品ETF择时剔除黄金白银，只做豆粕/有色/能化/原油）：子策略年化 5.3%/夏普 0.93/回撤 −5.2%（平均仓位 13%），与 A股轮动组合后 70/30 夏普 1.54、回撤 −9.0%，60/40 夏普 1.60、回撤 −7.7%（优于含金银版 1.38），因为消除了与主策略黄金仓位的重复暴露。


**极端位置股指期权系列实验（2026-12-11，`exp_extreme_index_options.py` / `exp_extreme_long_otm.py` / `exp_short_strangle.py`，均不采纳为独立策略）**：本金 100 万，50ETF 期权（2017-10 起）+ 300ETF 期权（2020-06 起）：①价差版（底部卖认沽价差+高位买认沽价差）年化 −0.22%、夏普 −0.29、回撤 −2.2%——恐慌卖价差胜率 81% 但 9 年仅 +2,136 元；高位买保险胜率 11.5%、9 年 −21,897 元（慢牛反复耗保费）。②单腿裸买虚值（底部买 3% Call + 高位买 3% Put）年化 +0.58%、夏普 0.32、回撤 −1.1%——底部买 Call 胜率 50% 累计 +1.85 万；高位买 Put 胜率 22.8% 累计 +3.59 万，但几乎全靠 2025-03-27 关税崩盘前一笔（+5.4 万），属保险非利润中心。③短线宽跨式（隐波<20% 分位且 rv20<rv60 买入 ±2% 宽跨式，≤5 日/隐波冲高 25% 离场）170 笔年化 −0.04%、夏普 −0.21、回撤 −0.81%——87% 交易满 5 日时间止损净亏，仅 2024-09-23 等政策突变前埋伏成功，低隐波收敛不足以预测 5 日大幅变盘。注意：MO/IO/HO 为指数期权，行权价对应指数点位而非 ETF 价格，回测须用 `index_daily.csv` 对应指数收盘匹配。

**急跌博反弹买 Call 三指数评估（2026-12-12，`src/exp_mo_rebound_stats.py` / `exp_lottery_barbell.py` / `exp_index_panic_all.py`，研究阶段）**：①数据坑：`index_daily.csv` 中证1000/沪深300 在 2004-12-31 基日前全为 0 占位，须过滤 `>0`；②双期限（60–100 天 + 15–45 天各半）与纯 15–45 天短腿：剔除 2024-08/09 后固定 50 万本金盈亏约 0 或负（短腿 DTE≤15 强平常只拿 1–8 天，拿满 20 天则 theta 损耗更重）；③22 年独立事件（冷却 20 日）统计：原规则「250 日分位≤5% 且 20 日跌≥5%」在三个指数上收涨概率仅 43%~51%，真正有效的是恐慌急跌——MO 20 日跌 ≤−12%（收涨 60%~65%，次日直接买 Call 5 战 4 胜 +11.1%，不依赖 2024-09）；IO 20 日跌 ≤−8% 指数收涨 64% 但反弹幅度不足以覆盖虚值 Call 成本（11 笔胜率 45%、−1.6%）；HO 各档均无优势且 2022-12 上市以来 20 日最大跌幅仅 −7.98%（0 次触发，剔除）。连续 ≥3 日大跌博反弹（−4%）单独做亏损（−8.8%）。下一步候选：MO 急跌 ≥12% + 牛市价差（买 3% 虚值 Call / 卖 6% 虚值 Call）降隐波成本；不建议上 ML 预测拐点（独立样本仅 40 次）。

**双场景期权测试（2026-12-12，`src/exp_two_regimes.py`，MO 50 万本金/60–100 天期/次日直接买）**：①**低虚值反弹（主推）**：5 日跌幅 ≤−6% → 买 0%~1% 虚值 Call 持有 20 日，22 年指数 90 次独立事件收涨 62%（中位 +3.47%）；MO 实盘 13 笔胜率 62%、盈亏比 4.17、+19.4 万，**完全不依赖 2024-08/09**；20 日急跌 ≥12% 买平值 Call 5 笔胜率 80%、盈亏比 5.97。连跌 3 天 ≥4% 换低虚值仍无效（盈亏比 ~1.1）。②**高虚值彩票**：250 日分位 ≤5% 且回撤 ≥15% → 买 5%~10% 虚值 Call 持有 **20 日**（非 40 日），胜率 45%、盈亏比 3.4~3.8，剔 2024-08/09 后 +3.3~7.8 万；15% 虚值胜率降至 27%~36% 且剔后转负，持有 40 日剔后全亏（反弹回吐+提前到期）。③双场景合并（同时最多 1 笔、低虚值优先）：18 笔胜率 50%、期末 67.9 万（+35.9%），剔 2024-08/09 后仍 +16.9 万（94% 利润来自非 2024-09）。④IO 高虚值胜率仅 15%~23% 且剔后巨亏，仅 5 日急跌 ≥6% 买低虚值小赚（9 笔 67% 胜率、+1.6~3.8 万），仍不作主力。

**深度虚值彩票（2026-12-12，`src/exp_deep_lottery.py`，用户目标：不要胜率只要赔率、每次小亏一次爆赚）**：①**有效结构**：只做 MO（中证1000），250 日分位 ≤5% 且 20 日跌 ≥5% 次日直接买，**90–240 天期、20%~30% 超深虚值 Call**（单价 1~15 点、一两百元/手，注意 0.5% 预算买不起 5%~15% 虚值，只能买到 ≥20% 虚值），每次权利金 **1%~2%（5,000~10,000 元）**，**翻 2 倍后自最高点回落 25%~30% 移动止盈**（15%~40% 区间结果一致；若拿到到期前 15 天不止盈，暴涨利润会大幅回吐），或 DTE≤15 平仓。②**MO 25% 虚值逐笔（每次 2%）**：6 笔 4 亏（每次 −8,548 ~ −12,126 元），2024-09-18 以 14 点买 6 手 5400 Call、10 日后 590 点平仓（**42.1 倍，+34.56 万**），期末 **815,987 元（+63.2%）**，总投入 6.17 万；IO 30% 虚值（每次 1%）2024-09-13 以 2.4 点买 19 手 4100 Call、11 日后 242 点平仓（**100.8 倍，+45.52 万**），期末 927,139 元（+85.4%）。③**残酷现实**：剔除 2024-08/09 后 MO/IO 净亏 1.4~2.8 万，99% 利润来自单次大行情，可能连续 2~3 年每年小亏；50ETF 期权（2015 起，注意标的为 ETF 价、乘数 1 万）超深虚值最大仅 4~6 倍，`orig_low` 信号 −10.9%，超大盘无彩票价值。④若用户嫌单次回报不够，只能提高单次权利金占比（如 2%~3%）或 MO+IO 同时覆盖，无法靠提高胜率解决。

**股指底部大涨与超跌研究（2026-12-12，`src/exp_bottom_surge.py`，从指数出发）**：①22 年中证1000“创 60 日新低后 20 日涨 ≥15%”共 16 次，起点中位：回撤 −33.3%、250 日分位 4.8%、20 日跌 −16.4%、波动率 34.7%；2026-11-26（回撤 −38.2%、分位 0.4%、20 日跌 −13.3%、前一日暴跌后仅跌 −0.18%）符合该画像，11-27 单日 +8.15%。②**超跌单独无效**：回撤 ≥30% 的 47 次独立事件 20 日内涨超 15% 仅 19%（60 日 38%），还要再跌 −5.4%；回撤 ≥30% 且 20 日跌 ≥10%（接飞刀）仅 13%。③**有效先行信号是“跌速衰竭 + 放量承接”**：回撤 ≥30% 且 10 日跌幅 >−3% 时 20 日涨超 15% 升至 29%（中位 16 交易日达 15%）；2016 年起“回撤 ≥25% + 全 A 5 日额/60 日额 >1.1”9 次事件 20 日涨超 10% 达 56%（缩量 <0.85 为 0%）。但全 A 量能比是慢变量，2024-09-24（1.033）与 2026-11-27（0.93）均未过 1.05 阈值，等放量确认已涨 10%~14%，且 11-27 收盘追入后最大涨幅仅 +5.6%。④**大涨幅度与期权行权价匹配**：底部大涨 20 日中位 +17.8%、40 日 +22.5%，超 +30% 仅 2008-10、2019-01、2024-09 三次；2026-11-27 这波（5531→6315）最大仅 +14.2%，故 20%~30% 超深虚值只能小仓博尾部，主力吃常规底部大涨应选 **60–120 天期、5%~8% 虚值 Call**，在跌速衰竭或首根 ≥2%~3% 阳线入场，反弹 +12%~15% 先兑现一半。**数据坑已修复（2026-12-12）**：根因是不带 `exchange` 调 `opt_daily` 时网关截断 CFFEX 行数（420/742 行）导致 MO 自 2026-11-18 起丢失；已按交易所分别拉取补齐 MO/IO/HO 至 2026-12-11（上市以来 0 缺失交易日，原文件备份 `.bak_20261212`），并修复 `update_tushare.py update_opt` 改为按 `OPT_EXCH` 分别拉取且检查 CFFEX 最大日期（补丁脚本 `src/patch_mo_opt_2026.py`）。

**左侧埋伏买 Call 定稿测试（2026-12-12，`src/exp_left_ambush.py`，用户口径：不追涨不等确认、60–100 天期、10% 以内虚值、每次 5% 权利金）**：①**最佳组合 `deep_panic`**：距 250 日高点回撤 ≥25% 且 20 日跌 ≥8% → 次日直接买，固定持有 **20 个交易日**（或 DTE≤15 平仓）：MO 6 笔胜率 **67%**，5% 虚值期末 84.7 万（+69.3%，剔 24-08/09 +3.8 万）、8% 虚值期末 **102.0 万（+104.0%**，剔后 +3.3 万，最大 21.1 倍，单笔最大亏损 −3.54 万）；10% 虚值虽 +151% 但单笔最大亏损扩至 −4.97 万（近 10% 本金）不推荐。②`orig_low`（分位 ≤5% 且 20 日跌 ≥5%）：MO 11 笔胜率 45%，5%~8% 虚值期末 77.7~83.8 万（剔后 +3.2~3.8 万）。③`trail25`（翻 2 倍后回落 25% 止盈、最长 45 日）剔 2024-08/09 后普遍亏损（−2~7 万），**20 日固定平仓优于移动止盈**。④IO 仅 `deep_panic`/`slow_down` 3% 虚值 3 笔胜率 67% 小赚；`exhaustion`（回撤 ≥30% 且 10 日跌幅 >−6%）因 2026-11-26 的 r10 仍达 −15.4% 而未触发。⑤注意：单一持仓规则下，2026-10-16（deep_panic）与 11-09（orig_low）的持仓占用了 11-27 暴涨窗口，若需捕捉连续阴跌末端的二次信号，需评估是否允许最多 2 笔分批（总权利金 ≤10%）。

**分类持有规则测试（2026-12-12，`src/exp_hold_split.py`，用户口径：底部埋伏长拿、大跌博反弹只拿 1–3 天，每次 5% 权利金）**：①**大跌博反弹（1–3 天，成立）**：5 日跌幅 ≤−6% 次日直接买，**15–45 天期合约 + 持有 2~3 天**最优：MO 8% 虚值持有 2 天 26 笔胜率 42%、净赚 **+20.4 万（+40.8%）**，3% 虚值持有 3 天 23 笔胜率 **57%**、净赚 **+18.8 万**，均**完全不依赖 2024-08/09**；单笔最大亏损 −2.34 万。其中 **2026-11-26** 以 55 点买 5 手 6000 Call（2.75 万），2 天后（11-27 +8.15%、11-30 +4.72%）平仓**赚 +14.25 万（6.2 倍）**。若短线改用 60–100 天期，收益降至 +8.7 万（近月合约短线弹性更大）。IO 5% 虚值持有 2 天 13 笔胜率 **85%**、净赚 +7.75 万。`streak3`（连跌 3 天）即使拿 1~3 天仍亏损，勿用。②**底部埋伏长拿（拿到期前 15 天，平均 38~41 天）**：**IO 成立**——`deep_panic`（回撤 ≥25% 且 20 日跌 ≥8%）买 60–100 天期 5%~8% 虚值，3 笔胜率 67%，净赚 **+14.2 万 ~ +18.2 万（不依赖 2024-09）**；**MO 不成立**——脉冲式暴涨后回落快，`deep_panic` 8% 虚值长拿从固定 20 天的 +52.0 万变成 **−2.9 万（胜率 20%）**，MO 底部埋伏仍应固定 20 天或翻 2 倍后移动止盈。

**底部彩票短持有定稿（2026-12-12，`src/exp_bottom_lottery_short.py`，用户口径：底部按彩票策略做、持有 <10 天、每次 5% 权利金）**：①**最佳组合：MO `orig_low`（250 日分位 ≤5% 且 20 日跌 ≥5%）→ 次日直接买 60–100 天期 Call，固定持有 9 个交易日平仓（DTE≤15 提前平）**。持有 5 天太短（未起爆）、7 天次之、**9 天为甜点**（覆盖第一波主升浪，又避开 20 天后的回落）。②**固定每次 2.5 万元下注（不滚入暴利复利）**：8% 虚值 17 笔胜率 47%、期末 **108.4 万（+116.8%）**、剔 24-08/09 **+6.1 万**、单笔最大亏损 **−1.29 万**、最大 25.8 倍；10% 虚值期末 **110.9 万（+121.9%）**、剔后 **+8.2 万**、最大亏损 −1.74 万；15% 虚值期末 **143.2 万（+186.3%）**、剔后 **+7.6 万**、最大 **38.3 倍**、最大亏损 −1.84 万（2024-09-18 以 33.6 点买 5000 Call，9 天后 38.3 倍赚 12.5 万/1%仓；2024-02-05 危机日赚 5.1 倍）。③**1% 彩票仓（5,000 元/次）**：15%~25% 虚值持有 9 天胜率 47%~53%，单笔最大亏损仅 **−5,247 元（1%）**，最大 38~72 倍，盈亏比 8~15 倍，期末 64.9~80.0 万。④**关键执行细节：彩票策略盈利后应抽走利润、按固定金额下注，避免后期权益膨胀导致单笔亏损放大**（5% 复利版 2026-10 单笔亏 4.7 万 vs 固定本金版亏 1.7 万）。⑤IO 底部 9 天彩票（10%~25% 虚值最大 90~172 倍）99% 利润靠 2024-09 单笔，剔后亏损，仅 `deep_panic` 5% 虚值持有 5 天小赚（4 笔胜率 75%、+3.6 万）。

**股指期权排列组合系统研究 + ML 检验（2026-12-12，`src/exp_index_ml_bottom.py` / `exp_option_grid.py` / `exp_grid_ml_analysis.py` / `exp_verify_top_combo.py`，全量结果 `src/option_grid_results.csv` 54,400 行）**：
- **指数端 ML（2005–2018 训练 → 2019–2026 样本外）**：**20 日内涨 ≥15% 的“大底起涨”样本外 AUC 仅 0.496（MO）/ 0.472（IO），与抛硬币无异**——大底起涨由政策/流动性外生冲击决定，价格特征无法预测，**底部只能按低概率彩票买，不能当高胜率信号**；而**“3 日内涨 ≥4% 的超跌反抽”样本外 AUC 0.738（MO）/ 0.650（IO）**，MO PR-AUC 从 0.072 升至 0.238（3.3 倍），短线反抽有真实规律，核心特征为 `vol20`、`pct500`、`dd250`、`r60`。
- **期权端参数高原（笔数 ≥5 的中位数赔率 PF）**：①MO 底部埋伏信号按中位 PF 排序：**回撤 ≥35% 且 20 日跌 ≥10%（9.07，100% 组合剔后为正）> 回撤 ≥30% 且分位 ≤5%（4.50）> 回撤 ≥25% 且 5 日跌 ≥5%（3.28）> 回撤 ≥25% 且 20 日跌 ≥8%（2.60）**；②MO 超跌反弹信号：**BIAS20 ≤−8%（2.64）> 5 日跌 ≥6%（2.47）> 20 日跌 ≥12%（2.26）**，3 日跌 4% 最差（1.37）；③持有期呈双峰：**MO 底部 9 天（PF 3.12）与 2~3 天（PF 2.66，99.6% 剔后为正）为高峰，15 天为谷底（1.64）**；MO 超跌 **3 天（2.28）/ 2 天（2.00）最佳，15 天最差（1.25）**；④虚值：MO 底部稳健区在 **0%~8%**（正收益占比 97%~99.6%），20%~25% 超深虚值仅适合小仓博尾部；MO 超跌必须 **0%~5% 虚值**（20%~25% 中位 PF 仅 1.1~1.2）；⑤期限：15–45 天期爆发力最强（最大倍数中位 5.8x、剔后盈亏中位最高），90–150 天期中位 PF 稳但弹性小。
- **精确复核的两类冠军组合（固定 50 万本金下注，同一时刻最多 1 笔）**：
  - **A. 极致彩票型（小亏博大爆，靠外生大行情）**：MO `B1`（分位 ≤5% 且 20 日跌 ≥5%）→ **15–45 天期、20% 虚值 Call、持有 12~15 天、每次 1%（5,000 元）**：18 笔胜率 28%、PF **69.28**、期末 **302.7 万（+505.4%）**；2024-09-18 以 **1.8 点买 27 手 5300 Call（成本 4,915 元）→ 945.8 点平仓，525.4 倍、单笔 +254.9 万**（2022/2023/2026 分别 +834 / −13,056 / −3,931 元）。IO 同结构（15–45 天 20% 虚值 15~20 天 1% 仓）最大 **794 倍**、期末 425 万，但剔 2024-08/09 后亏 4~5 万，只能当免费彩票。
  - **B. 稳健赔率型（不依赖 2024-09 也持续盈利）**：MO `R1`（5 日跌 ≥6%）→ **30–60 天期、5% 虚值 Call、持有 20 天、每次 5%**：15 笔胜率 60%、PF **4.31**、剔 2024-08/09 净赚 **+30.48 万（+61.0%）**、最大 5.4 倍；短拿版（15–45 天 3% 虚值 3 天 5% 仓）23 笔胜率 57%、剔后 **+12.11 万**；MO `B7`（回撤 ≥35% 且 20 日跌 ≥10%）15–45 天 20% 虚值 2 天 3% 仓：3 笔 PF **13.22**、剔后 +12.68 万。IO 仅 `B2`（回撤 ≥25% 且 20 日跌 ≥8%）60–100 天 5% 虚值长拿（剔后 +14.2 万）有效，其余普遍中位 PF <1。

**期权策略页已上线（2026-12-12，`#option`）**：`src/build_option.py`（已注册 `run.py`，在 `build_cta.py` 后）→ `web/option.js`；页面完全复用 CTA 模板（eds-hero / wbar+mrow / nav+dd / 单笔盈亏分布图 / 信号监控+分年度+逐笔明细页签 / 规则折叠）。**双引擎定稿（固定 50 万本金、固定金额下注不滚复利、次日结算价成交、成本 2 元/张+万 2）**：①短线急跌反弹：5 日跌 ≤−6% → 15–45 天期 3% 虚值 Call 持有 3 天，每次 5%（2.5 万），23 笔胜率 57%、+24.2%、PF 2.42；②底部彩票·标准：250 日分位 ≤5% 且 20 日跌 ≥5% → 15–45 天期 15% 虚值 Call 持有 9 天，每次 1%（5,000 元），19 笔胜率 32%、+293.0%、PF 40.42、最大 **311.3 倍**（2024-09-18 开仓、10-08 平仓）；③组合（rebound+lottery）累计 **+317.2%**、PF **13.98**、最大回撤 **−7.2%**、42 笔；激进对照（20% 虚值持有 12 天）+508.8%、最大 **525.4 倍**。截至 2026-12-10 空仓：中证1000 5 日 −2.02%（未达 −6%）、250 日分位 6.4%（接近 ≤5% 彩票线）。盘后更新：先 `python3 src/update_tushare.py opt`（已按交易所分别拉取防截断），再 `python3 src/build_option.py`。

**期权页增强与盘后一键扫描（2026-12-12）**：①新增 `#opt-s-map`「中证1000 信号买卖点全景图」（时间轴 + 分位 ≤5% 淡蓝埋伏区 markArea + 短线▲/彩票◆买入与红赚绿亏●平仓散点，滚轮缩放、悬停显示合约/手数/盈亏，`build_option.py` 输出 `idx_series` 日频序列与 84 个标注点）及 `#opt-surge924`「三大指数 22 年 9·24 式暴涨统计表」；②**22 年统计结论（40 日冷却去重）**：严格的 9·24 级（10 日内最大涨幅 ≥35%）仅 **1 次**（中证1000 2024-09-13，+40.5%；IO/HO 为 0 次，最高 +34.7%/+30.8%）；10 日区间涨 ≥30%：MO 2 次（2008-11 四万亿 +31.7%、2024-10 +40.5%）、IO 1 次（2024-10）、HO 1 次（2014-12 杠杆牛 +30.8%）；低位（分位 ≤10%）启动 20 日涨 ≥25%：MO **6 次**（2005-07、2008-04、2008-10、2019-01、2024-02、2024-08-29）、HO **3 次**（2008-04、2009-01、2024-09）、IO 仅 **1 次**（2024-09）——印证超深虚值只能小仓博尾部；③新增 `src/daily_option_signal.py`（`--no-update` 可跳过拉行情）：每日 16:00 后一键更新期权行情 → 重算 `build_option.py` → 打印持仓/明日买入指令/距触发阈值距离，触发信号时调 `osascript` 弹 macOS 通知（未擅自开启 launchd 定时任务）。

**3~5 日反弹 ≥10% 与 180~270 天趋势研究（2026-12-12，`src/exp_rebound10_trend.py`，研究阶段未改页面）**：①**3~5 日反弹 ≥10% 频率**：21.8 年 MO 40 次（年均 1.8 次）、HO 27 次、IO 23 次，高度集中于高波动恐慌期（MO 起点 20 日波动率中位 **43.9%** vs 平时 23.6%，回撤中位 −29.7%）；ML 样本外 AUC 0.710（MO），规则 `10 日跌 ≥8%` 使命中率提升 **4.8 倍**（MO）/ 4.9 倍（IO），但绝对命中率仅 11%。映射期权：MO `10 日跌 ≥8%` 买 15–45 天期平值 Call 持有 5 天（5% 仓）15 笔胜率 47%、剔 24-08/09 净赚 +7.13 万（PF 1.84），**不如现有 `5 日跌 ≥6%` 持有 3 天（+12.1 万）**，故短线规则暂不替换。②**180~270 天中长期趋势（2006 起，扣单边万 2）**：**唐奇安 120/60 通道（破 120 日新高买、破 60 日新低卖）最优**——沪深300 年化 **+10.4%**（持有仅 +7.3%）、夏普 **0.73**（vs 0.41）、最大回撤 **−34.8%**（vs −72.3%）、年换手 1.6 次；中证1000 年化 +11.9%、夏普 0.67、回撤 −50.5%；优于 MA180/MA250 均线与 180/250 日动量。③**长期限 Call 表达趋势（唐奇安 120/60 + 180~270 天平值 Call，每次 5% 权利金，趋势破位平仓）**：MO 5 笔 3 赚 2 亏（持有 24~119 天），同期指数 −12.8% 而期权净赚 **+11.90 万（权利金回报率 +80.8%）**——假突破只亏 30%~55% 权利金，真趋势赚 1.9~3.5 倍；IO 9 笔净赚 +2.53 万（5% 虚值 +5.41 万）。可作中长期配置型子策略候选。

**指数反推期权（合成期权）与 22 年长历史检验（2026-12-12，`src/exp_synthetic_options.py`，研究阶段未改页面）**：①**方法**：BS 欧式定价（r 取 `cgb_1y_daily.csv`，q 取 1%~2%）+ LightGBM 隐波模型（用 2016 年起 50ETF/IO/MO 共 5,214 条真实平值隐波训练 `rv5/rv20/rv60/dd250/pct250/r5/r10/r20/down_streak → ATM IV`，样本外 MAE **2.41%**、相关系数 **0.807**，优于经验法则 RV20+3% 的 4.08%）。②**同期校准（真实 vs 合成）**：MO 短线反弹 23 笔 vs 23 笔（胜率均 57%，真实 +18.76 万 vs 合成 +11.04 万）；IO 12 笔 vs 12 笔（胜率均 67%，真实 +10.41 万 vs 合成 +5.96 万）——**笔数胜率完全一致，合成盈亏比真实保守约 40%**（未计虚值偏度飙升，另扣 2%~5% 价差），不会虚高业绩。③**22 年合成回测（2006–2026，每月第三个周五到期，50 万本金固定下注）**：**唐奇安 120/60 + 180~270 天平值 Call（5% 仓）是唯一四个时代全部正收益的策略**——IO 22 笔胜率 41%、累计 **+156.2%（年化 +4.6%）**、PF **6.64**、最大回撤仅 **−11.0%**（06-10 +57.5 万 / 11-15 +14.2 万 / 16-20 +2.5 万 / 21-26 +3.8 万）；MO 11 笔胜率 91%、累计 **+135.1%（年化 +4.2%）**、最大回撤 −20.8%。④**被 22 年数据证伪的幻想**：底部彩票（15% 虚值拿 9 天、1% 仓）22 年 MO 61 笔累计仅 **+1.0%**（2011 年后持续亏损）、IO 53 笔累计 +0.5%——计入恐慌期高隐波成本后，普通底部反弹 15%~19% 到不了 15% 行权价，纯属给券商交权利金；短线反弹（5% 仓拿 3 天）22 年 MO/IO 年化仅 +1.5%~1.8%（IO 四时代全正、MO 11-15 亏损）。**结论：期权策略核心应转向“180~270 天趋势 Call（5% 权利金 + 95% 短融/国债），年化有望 6.5%~7%、回撤约 −11%”，底部彩票降为 ≤0.5%~1% 娱乐仓。**

**结合历史牛熊状态的期权增强实验（2026-12-12，`src/exp_regime_option.py`，结论：单指数期权年化上限约 8%，不建议为追高年化过拟合）**：合并 2005–2026 全 A 牛熊状态（`pb_median` 分位、`above200_ratio`、`new_low_n`）测试 4 种增强：①**牛熊规则动态仓位（IO 最佳）**：回撤 ≥25% 且 200 日线上方占比 ≤20% 时破 60 日新高配 12% 权利金、站上 MA250 破 120 日新高配 8%、高位过热（PB 与价格分位均 ≥90%）禁买 → IO 年化从 4.5% 升至 **+6.3%**（累计 +257.6%，回撤 −15.4%），加闲置资金利息后约 8%；MO 反而降至 3.7%（回撤扩至 −28.4%）。②**牛市价差（买平值卖 12% 虚值）证伪**：在 2007/2015 大牛市封顶利润，IO 年化降至 2.2%。③**ML 牛熊打分（MKT_FEATURES 预测 60 日涨 ≥15%）**：样本外 AUC 仅 **0.513（IO）/ 0.528（MO）**，再次证明大拐点不可预测。④**冰点早期反转+金字塔加仓证伪**：单日涨 ≥2.5% 在 2008 熊市全是下跌中继，IO 胜率仅 10%、年化 −0.7%~−1.1%。**核心结论：A 股 22 年仅 4~5 轮大行情，单指数长期限 Call 在扣除隐波成本后年化上限约 6%~8%；追高年化唯一可靠路径是复用已有的跨资产轮动（夏普 1.46）与 CTA（夏普 1.87），期权仅作趋势增强工具而非独立高年化策略。**

**轮动+期权增强 & 独立低频期权策略（2026-12-12，`src/exp_alloc_option_boost.py`）**：①**轮动信号 + 期权增强（近 10 年周频，复用 build_alloc Top2+六维闸门，50% A股现货换 90~180 天平值 Call）**：纯现货（未扣成本）年化 +13.4%、夏普 1.26、回撤 −14.1% → 期权增强年化 **+16.0%（+2.6pct）**、夏普 **1.12**、回撤 **−17.8%**、波动 14.1%——**提高收益但牺牲夏普、放大回撤**（因期权在震荡市损耗且放大波动），若采用建议替换比例降至 20%~30%。②**独立低频期权（22 年合成期权，50 万本金）**：宽口径（5 日跌 ≤−6% 且分位 ≤30% 博 3 天 + 回撤 ≥25%/冰点破 20 日线博 15 天）MO 80 笔（年均 3.8 次）胜率 49%、年化 +3.5%、回撤 −19.4%；**严选版（5 日跌 ≥8% 且 20 日波动率 ≥35% 拿 3 天 8% 仓 + 回撤 ≥30% 且 200 日线上方 ≤20% 破 20 日线拿 15 天 12% 仓）**：MO 64 笔（年均 3.1 次）胜率 **53%**、累计 **+149.9%（年化 +4.5%）**、PF 2.49、回撤 −20.6%（2009 年单笔 +38.2 万）；IO 42 笔（年均 2.0 次）胜率 40%、年化仅 +2.0%。**结论：含普通超跌反弹的独立期权策略在 22 年跨度下年化仅 2%~4.5%，无法同时满足“低频、抓超跌、高年化”；若追求高年化应直接做跨资产轮动，若坚持独立期权则只做“深度冰点+右侧转强”的中长期 Call（年化 6%~8%、回撤 −11%~−15%）。

**海外机构版期权增强真实行情回测（2026-12-12，`src/exp_overseas_overlay.py`，50ETF 期权 2016-11 起 / 300ETF 期权 2019-12 起，按真实合约乘数与结算价、每月移仓约 115/84 次）**：①**滚动备兑（100% ETF + 每月卖 5% 虚值 Call）**：50ETF 年化 **+5.4%**（持有 +4.2%）、夏普 **0.43**（vs 0.32）、回撤 **−31.6%**（vs −41.9%）；300ETF 年化 **+2.6%**（持有 +1.8%）、夏普 **0.26**（vs 0.20）、回撤 **−32.6%**（vs −42.2%）——**收益更高、波动与回撤更小，夏普最优**。②**现金担保卖 3% 虚值 Put（100% 现金担保、无杠杆）**：50ETF 年化 **+11.6%**（累计 +202.1%）、波动 12.7%、回撤 −28.9%；300ETF 年化 **+13.5%**（累计 +140.8%）、波动 13.3%、回撤 −25.0%——**绝对收益最高且跑赢现货，但单次大跌月回撤大、夏普（0.38/0.28）略低于备兑，且需全额现金占用**。③**零成本领口（先买 5% 虚值 Put，再配权利金≥Put 成本的最低 Call）证伪**：50ETF 年化仅 +2.4%、300ETF **−1.0%**，跑输现货且回撤仍达 −31%~−32%（A 股震荡慢牛中持续卖飞+Put 归零）。④工程坑：ETF 期权仅当月/下月/两季月，25~45 天硬窗口会频繁空仓；金额净值须除以 EQ0 再算年化。

**线上轮动 + 真实期权增强最终检验（2026-12-12，`src/exp_alloc_overlay_real.py`，结论：增益≈0，不建议强行结合）**：直接复用线上 `build_alloc` 的 Top2+六维闸门周度持仓，仅在 A 股实际入选时叠加真实 300ETF/50ETF 期权：①A股入选时 50% 备兑：年化 +13.0%（基准 +13.3%）、夏普 1.23（vs 1.25）、回撤 −14.1%（vs −14.2%）；②A股入选时 30% 牛市价差：年化 +13.1%、夏普 1.24；③A股入选且六维高分时 50% 备兑+25% 卖 Put：年化 +13.2%、夏普 1.24、卡玛 0.95（vs 0.94）。**根因：近 10 年 519 周中 A 股合计仅入选约 160 周（31%，沪深300 仅 14 周），其余 70% 时间持有黄金（340 周）、国债（338 周）、纳指，期权增强暴露时间过短，且 2024-09 暴涨时备兑反而少赚。保持现有指数轮动纯粹性更优；若追求组合升级，优先评估 50%CTA+50%轮动（此前实测年化 19.0%、夏普 1.82、回撤 −8.55%）。

**期权页合约对比表与全宽表格（2026-12-12）**：`build_option.py` 新增 `build_contract_matrix(ctxs)` → `web/option.js` 的 `contract_matrix`（中证1000 MO / 沪深300 IO 最新交易日真实挂牌 Call，近月 15–45 天 / 次近月 45–75 天 / 季月 90–150 天 × 平值/3%/6%/10%/15% 虚值，含单手权利金、名义杠杆 S/px、BS Delta（r=1.5%, q=1%/2%, σ=当日平值隐波）、到期盈亏平衡涨幅 (K+px)/S−1、2.5 万/5 千预算可买手数、策略适配标签）。前端 `#opt-tabs` 新增「合约对比（价位×期限）」页签，高亮短线主力与彩票价位区；`#opt-monitor`、`#opt-yearly`、`#opt-trades`、`#opt-surge924` 全部去除 `max-width` 限宽改为 `width:100%` 拉满容器。注意：中金所仅挂当月/下月/随后两个季月，无季月间隔月合约属正常。

**三次历史大机会复盘与“急跌错杀通道”改进（2026-12-12，真实期权逐笔复盘，未改线上页面）**：①**2024 年初小盘危机**：策略 1-22（彩票亏 −3,922）、02-01（短线归零 −21,066）连续接飞刀，02-05 大底虽触发（彩票 5.8 倍 +26,594、短线 1.9 倍 +15,469），但 15% 虚值行权价偏高且彩票仅 1% 仓；②**2024 年 9·24**：09-18 彩票触发并赚 311 倍（+145.2 万），但短线引擎因启动前为缩量阴跌（5 日仅 −1.7%）完全缺席，10-15 回调才进场；③**2025-04-07 关税冲击**（用户记忆为 3 月，实际数据为 4-07）：中证1000 当日 250 日分位 **44.8%**（因 24-09 已抬升中枢，属平台期黑天鹅而非历史大底），原彩票“分位 ≤5%”条件完全漏掉，仅短线引擎 04-08 进场赚 1.75 倍（+10,131）后 3 天离场。**新候选规则「急跌错杀通道」（MO 20 日跌幅 ≤−12% 且 250 日分位 ≤50%，次日买 15–45 天期 5% 虚值 Call 持有 9 天，每次 5% 固定 2.5 万）**：4 年仅 8 笔、胜率 **62%**、净赚 **+111,953 元（剔 2024-08/09 后同额，不依赖 9·24）**、PF **3.78**（02-06 +4.08 万、04-08 +1.63 万、26-10-30 +3.41 万、26-11-23 +3.31 万；唯一大亏 24-01-23 −2.08 万）。可作为第三引擎或替换原底部彩票的候选，待用户确认后上线。

**22 年三大指数黑天鹅事件全景评估（2026-12-12，`src/exp_black_swan_events.py`，2006–2026，10 日冷却去重）**：黑天鹅定义：单日跌 ≤−4.5% / 3 日跌 ≤−7% / 5 日跌 ≤−9% / 20 日跌 ≤−13% / 波动率 ≥45% 且跌 ≥1.5%。①**中证1000（107 次，年均 4.9 次）**：高位/平台期突发错杀（16 次）20 日内反弹 ≥12% 达 **50%**（中位 +11.0%，10 日再跌中位仅 −1.8%）；熊市主跌/二次探底（24 次）38%；熊市末端流动性危机（8 次，多在 2008 主跌段）仅 12% 且再跌 −7.6%；上涨途中急跌（59 次）仅 17%。②**沪深300（71 次，年均 3.3 次）/ 上证50（66 次，年均 3.0 次）**：20 日反弹 ≥12% 比例仅 9%~25%，大盘黑天鹅后多为震荡修复，期权博弈价值远低于中证1000。③**「短线+错杀」双覆盖的 3 次事件（MO）**：20 日反弹 ≥12% 达 **67%**（中位 +12.0%）；原策略漏抓 47 次（多为 80%~99% 分位的高位暴涨暴跌，如 2007-02-27、2015-05-28、2024-10-09，不宜抄底）。④**“全覆盖”边界测试**：若将错杀阈值从 20 日 −12% 放宽至 −10%，真实 MO 回测胜率从 62% 降至 40%（净亏 −1.66 万）——**“所有黑天鹅都抓住”不可行，2007-05-30（后跌 −20%）、2015-06-19（后跌 −32%）、2008-06（后跌 −18.5%）等高位/主跌段暴跌必须回避**。最优可执行组合 = **短线急跌（5 日 ≤−6% 拿 3 天）+ 急跌错杀（20 日 ≤−12% 且分位 ≤50% 拿 9 天 5% 仓）+ 底部彩票（分位 ≤5% 拿 9 天 1% 仓）**，并明确过滤「分位 ≥85% 且 60 日涨 ≥30% 后的首次暴跌」。

**三引擎期权策略正式上线（2026-12-12，`build_option.py` + `#option` + `daily_option_signal.py`）**：新增 `panic_fix`（急跌错杀通道：MO 20 日跌 ≤−12% 且 250 日分位 ≤50% → 15–45 天期 5% 虚值 Call 持有 9 天，固定 2.5 万）与高位回避红线（250 日分位 ≥85% 且 60 日涨 ≥30% 屏蔽新开仓）；组合改为 `rebound + panic_fix + lottery`。**真实 MO 回测（2022-07 ～ 2026-12-11）**：三引擎组合累计 **+339.5%（期末 219.75 万）**、50 笔胜率 48%、PF **11.44**、最大 311.3x、最大回撤 **−15.8%**（2024-01 接飞刀时三引擎同亏叠加）；子策略：短线反弹 +24.2%（23 笔胜率 57%，最大回撤 −6.2%）、**急跌错杀 +22.4%（8 笔胜率 62%，PF 3.78，最大回撤 −10.6%）**、底部彩票 +292.8%（19 笔胜率 32%，最大回撤 −4.8%）。前端已同步 Hero 权重条（5%+5%+1%，现金 89%）、业绩对比表、监控表（含错杀列与高位红线状态）、分年度表、净值曲线与买卖点全景图（绿色方块=错杀买入）。

**去 9·24 口径各引擎收益与风险对比（2026-12-12，真实 MO 2022-07 ～ 2026-12-11，平仓确认口径）**：①短线急跌反弹：23 笔胜率 57%、**+24.2%（年化 +5.1%）**、回撤 −4.6%（盯市 −6.2%）、夏普 0.83；②急跌错杀通道：8 笔胜率 62%、**+22.4%（年化 +4.7%）**、回撤 −4.2%（盯市 −10.6%）、夏普 0.71；③底部彩票（15% 虚值 1% 仓）：17 笔胜率 29%、**仅 +3.0%（年化 +0.7%）**、夏普 0.23——9·24 贡献了彩票 99% 利润；④**若彩票改 5% 虚值（1% 仓）**：胜率升至 41%、去 9·24 仍赚 **+15.1%（年化 +3.3%）**；⑤**双引擎合并（短线+错杀）**：31 笔胜率 58%、**+46.6%（年化 +9.1%）**、回撤 −7.1%（盯市约 −14%）、夏普 1.02、卡玛 1.28；⑥三引擎合并（含 15% 彩票）：48 笔胜率 48%、**+49.6%（年化 +9.6%）**、夏普 1.04。结论：去 9·24 后合并策略绝对收益约为单短线的 2 倍，但短线与错杀在极端日同向叠加导致盯市回撤放大 2.5 倍；高虚值彩票平时几乎零贡献，若改为 5%~8% 低虚值可显著改善日常收益。

**统一单策略（三触发 L>K>R 优先级、同一时刻最多 1 笔）全指数评估与寻优（2026-12-12，`src/exp_unified_option.py`，研究完成未改线上页面）**：①**全部 9 个 A 股指数成立以来统计**（低位 L=分位≤10%且20日跌≥5%；黑天鹅 K=单日跌≤−4.5%或20日跌≤−12%且非顶部；超跌 R=5日跌≤−6%）：中证1000 年均触发 L 2.01 次（20日反弹中位 +2.4%）、K 2.29 次（**+8.8%**）、R 3.08 次（10日 +4.1%），合并去重后**年均下单 5.27 次**；沪深300 年均 3.78 次（K 20日 +4.9%）；上证50 年均 3.70 次（K 20日 +3.4%）；中证500 K 20日 +8.9%；中证2000 K 20日 +7.3%。②**真实期权排列组合寻优（8,640 组/标的）**：账面卡玛最高组合（L虚值15%/K5%/R3%，持12/9/5天）累计 +3159.9% 但**去 9·24 净亏 −5.1 万**（单次行情依赖）；IO 去 9·24 全部亏损（−8 万 ~ −51 万），HO 样本不足。**MO 稳健甜点组合（统一 15–45 天期、5% 低虚值 Call；位置：L 分位≤5%&20日≤−5%、K 20日≤−12%或单日≤−4.5%、R 5日≤−6%；优先级 L>K>R，同持最多 1 笔，剔除分位≥85%&60日涨≥30%）**：持有 **L 9~12 天 / K 9 天 / R 3 天**，仓位 **2%~3%（1~1.5 万）**：L持9天·2%仓（54 笔胜率 48%，累计 +90.1%，**去 9·24 净赚 +10.0 万**，平仓回撤 **−7.6%**）；L持12天·2%仓（75 笔胜率 45%，累计 +216.2%，**去 9·24 净赚 +16.2 万**，回撤 −14.6%）；L持9天·5%仓（54 笔胜率 48%，累计 +227.7%，**去 9·24 净赚 +20.6 万/年化 +9.4%**，回撤 −19.4%）。注意：平仓日阶梯净值会虚高夏普，评估以收益率、去 9·24 盈亏与盯市回撤为准。

**130 万组加密网格 + 样本外验证（2026-12-12，`src/exp_dense_grid.py`，研究阶段未改线上页面）**：网格覆盖虚值 **1%~10%（10 档）**、期限 **10~100 天（8 档）**、金额 **1~5 万（7 档）**、持有 **1~10 天（10 档）**、细分回撤位置（250 日高点回撤 −10%~−40% × 分位 × 短期跌幅，约 85 组位置掩码）；三标的理论评估约 130 万组、**有效组合约 89.6 万组**，采用 **2022~2024 训练段寻优 → 2025~2026 样本外验证**（向量化加速 88 秒跑完）。①**过拟合警示**：训练段账面最猛的「60–75 天期 + 9%~10% 高虚值 + 持 10 天 + 5 万重仓」组合（训练段赚 285 万），**样本外全部亏损（−1.5 万 ~ −5.9 万）**。②**经样本外验证双盈利的 MO 规则**：**A. 稳健短线王**：5 日跌 ≥6% → **20~35 天期、3%~5% 低虚值、持 3 天、每次 5 万**：训练段 9 笔胜率 100%（+30.9 万），**样本外 8 笔胜率 50%、净赚 +133,570 元、回撤仅 −7.8%**；**B. 超短高赔率彩票王（新发现）**：距 250 日高点回撤 ≥25% 且分位 ≤10% 且 20 日跌 ≥5% → **10~25 天期、8% 虚值、仅持 2 天、每次 3 万**：全样本 36 笔胜率 44.4%、去 9·24 净赚 **+50.6 万**（PF 3.00、回撤 −11.6%），其中训练段去 9·24 净赚 +36.8 万、**样本外 12 笔胜率 42% 净赚 +12.0 万**（爆发点：2024-02-08 +9.5 万、2024-07-30 9.1 倍 +24.1 万、2026-11-26 5.2 倍 +11.8 万；平时连续小亏）。③IO·L（回撤 ≥10% & 分位 ≤5% & 20 日跌 ≥3% → 40–55 天 6%~7% 虚值持 5 天 1~2 万）样本外 4 笔微赚 +4,473~+7,154 元（回撤 −1.7%~−3.0%）；HO 样本不足且样本外亏损。

**22 年合成期权压力测试（2026-12-12，`src/exp_long_history_check.py`，2006–2026，DTE≤15 平仓，50 万本金固定下注，合成口径偏保守约 40%）**：①**推翻 4 年样本假象**：MO「A 稳健短线王」（20–35 天期 3% 虚值持 3 天、5 万重仓）22 年 80 笔胜率 41%、**累计 −51.4%（回撤 −65.2%）**，06-10 / 11-15 / 16-20 连续三时代亏损（−10.2 / −16.0 / −1.6 万），近月重仓在 2008/2011–2015/2018 被时间价值与隐波磨损拖垮。②**22 年存活规则**：**MO·B 超短高赔率**（回撤 ≥25% & 分位 ≤10% & 20 日跌 ≥5% → 10–25 天期 8% 虚值持 2 天、3 万/次）：81 笔胜率 37%、累计 **+72.0%（年化 +2.6%）**、**剔 9·24 净赚 +30.3 万**（06-10 +12.7 万 / 11-15 +4.1 万 / 16-20 −1.9 万 / 21-26 +21.2 万），回撤 −22.8%；**1.5 万/次版回撤降至 −15.3%（累计 +35.4%）**。**原短线规则 C_orig**（5 日跌 ≥6% → 15–45 天期 3% 虚值持 3 天、2.5 万/次）：**唯一在 MO / IO / HO 三标的 22 年全部正收益的规则**——MO 144 笔胜率 44%、累计 +30.5%（剔 924 +15.3 万，回撤 −22.3%）；**IO 97 笔胜率 45%、累计 +43.9%、四时代全正（+13.5/+1.7/+2.7/+4.0 万）、回撤仅 −13.4%**；HO 92 笔胜率 38%、累计 +12.3%（回撤 −24.4%）。局限：2005–2022 无真实期权行情，22 年结果仅作稳健性压力测试而非精确收益预期。****


**边缘策略正式上线（2026-12-12，`build_option.py` + `#option` + `daily_option_signal.py`）**：原「三引擎」统一更名「边缘策略」（一种策略、三种触发方式），删除 20% 高虚值激进对照线。触发三由 15% 高虚值改为 **5% 低虚值**（去 9·24 由 +3.0% 提升至 +15.1%）。真实 MO 回测（2022-07 ～ 2026-12-11，50 万固定本金）：组合累计 **+93.0%（夏普 1.25、PF 3.78、盯市回撤 −16.4%）**，**去 9·24 +61.7%（+30.87 万）**；分触发：①短线急跌反弹 +24.2%（23 笔胜率 57%，PF 2.42）；②急跌错杀修复 +22.4%（8 笔胜率 62%，PF 3.78）；③底部低虚值埋伏 +46.4%（19 笔胜率 47%，PF 6.57，去 9·24 +15.1%）。前端 `#opt-nav` 默认同时展示组合与三种触发四条累计回报曲线，业绩表新增「去 9·24 收益(净赚)」列（`web/option.js` 输出 `ex924`），`#opt-stats` 单独设 7 列宽度（不影响 CTA/Alloc 的 5 列 `.stats-tbl`）。模拟盘版本 `edge_v1`。

**22 年买 Put 与牛市加速段研究（2026-12-12，`src/exp_long_put_check.py` / `src/exp_bull_accel_put.py`，未改页面）**：合成 Put 计入真实偏度溢价（5% 虚值 Put 隐波较平值高 +1.4%~+3.7%）。①证伪：高位分位 ≥95% 直接买 Put 三指数全部亏穿本金（−100%）；高位 5 日急涨 ≥6% 左侧买 Put 胜率仅 23%~29%；无冷却追空被技术反抽打爆（中证1000 阴跌+暴涨反抽结构下所有追空规则均负收益）。②沪深300 专属有效 Put：崩盘顺势 Put（破 120 日线且单日跌 ≥4.5% 或 20 日跌 ≥12%，**10 日冷却**，2% 虚值持 5 天，单腿 +29.0%、胜率 49%）+ 高位过热破位 Put（分位 ≥85% 且 60 日涨 ≥25% 且 5 日跌 ≥3%，+17.0%）+ 牛市加速失速 Put（多头排列/强势区 10 日涨 ≥12% 后首次单日跌 ≥2% 或破 5 日线且 3 日跌 ≥3%，17 笔胜率 47%、PF 1.53）。四腿组合在沪深300 上 22 年夏普 0.32→0.64、最大回撤 −13.4%→−9.8%，但上证50 与中证1000 上加加速段 Put 反而拖累。


**海外指数与商品期货数据源修复（2026-12-13）**：①新增 `src/overseas_util.py`（`load_index(code)`）：`指数/K线导出_*.xlsx` 是一次性 Choice 导出文件（停在 2026-11-18），现统一以 xlsx 末值为锚、用 `ml_data/index_global`（Tushare，至 2026-12-11，注意道指代码 `DJI` 非 `DJIA`）日收益链式延伸；`build_home.py`（世界地图）、`build_web_data.py`（美股/日股周期页、SPX hero）、`build_global.py`（跨市场验证）已全部接入，带进程内缓存。**未接入**：新加坡 STI（Tushare 无，新浪 `b_STI` 与 Choice 价差约 5%，暂不混用，仍停在 2026-11-18）。②**布油已切换为新浪期货（用户 2026-12-13 确认）**：`fetch_gold_brent.py` 自 `2016-12-13`（新浪 OIL 日线起点）起改用新浪国际期货布伦特主力连续 `OIL`（与 XAU 同接口），更早期保留 FRED `DCOILBRENTEU` 现货；弃用 FRED 近期值（12-08 报 101.36 异常跳涨，期货同期 90.75、12-11 收 84.46）。注意：商品页「原油」按钮仍 disabled，布油目前用于首页商品条、收益与风险表、相关性矩阵与周报。③`fetch_cmdty.py` 原逻辑存在两个缓存坑：`map_*.parquet` 存在即不更新（漏新换月合约）、已缓存主力合约不补最新日线、`carry_panel/curve_panel.parquet` 不失效——已改为增量补拉映射 + 补抓近 20 日在持合约 + 自动清除派生缓存，并注册进 `run.py`（位于 `build_cta.py` 之前）。④**备份轮换**：`update_tushare.py` 新增 `_backup_rotating(path, keep=1)`，index/valuation/margin/limit/basic/panel 更新备份均只保留最新 1 份；`update_tushare.py all` 在无新交易日（`written` 为空且面板已存在）时跳过 822 MB 面板重建。此前积累的 `.bak` 备份共 30.19 GB，2026-12-13 经用户确认已按「每文件留最新 1 份」清理 125 个旧备份，释放 25.07 GB（`资产数据/` 57 GB → 34 GB）。


**本周变动总览独立页（2026-12-16，`#weekly`）**：首页保持原样（地图下方仍为「资产相关性 / 收益与风险」两个手风琴），仅在主标题副标题下加蓝色胶囊按钮「本周变动总览 →」跳转 `#weekly`（`renderWeekly()`，数据源 `src/build_weekly_changes.py` → `web/weekly_changes.js`，已注册 `run.py` 在 `build_weekly_report.py` 后）。页面三块：① 全球主要资产本周变化（22 项横向涨跌条形图 + 分类筛选表：本周/上周涨跌、YTD、52周分位）；② 当前观察页变化（7 指数+黄金白银的阶段周变化、六维等权总分周变化、变动最大 2 个维度）；③ 不同策略变化（指数策略 Top2 调仓、CTA Top8 多空池新进/离场/转向、边缘策略埋伏距离变化与本周成交）。**注意**：`build_cta.py` 原先硬编码 `cal <= "2026-11-30"` 导致 12 月信号与周五池停滞，已改为跟随 `latest_day`，并输出 `pool_history[-3:]`（含最新日快照，周报取「最新日 vs 最近周五」对比）；回测统计仍固定截到 2026-11-30。


**股指期权策略更名 + 金银定位阶段统一 + #weekly 精修（2026-12-16）**：①全站「边缘策略」统一更名「股指期权策略」（导航、#option、#weekly、`build_option.py`、`daily_option_signal.py`）。②**阶段术语统一**：`build_phase.py` 新增 `price_stage_series(s)`（纯价格规则：52 周线 + 26 周动量 ±3% 定牛/熊/震荡市，13 周动量与距 52 周高点分子状态，2 周确认），`build_gold.py` / `build_silver_six.py` 的 `pos` 新增 `main/sub/prev_main/prev_sub/stage_weeks/stage_n/stage_fwd_med/stage_fwd_win`，替代原「扩张/回落/修复/收缩 + 高波动」展示口径；`#goods` 页 hero 徽章、副行及右栏「同阶段历史周数/13周中位/上涨概率」与 `#weekly` 观察表全部对齐（当前黄金、白银均为「熊市 · 趋势下行」，同阶段样本 749 / 965 周）。③`#weekly` 调整：资产图与表删除全部 ETF（仅剩 A股7 + 海外7 + 商品加密4），加国旗/资产图标（条形图用 ECharts 双 token `{ic}{tx}` 防背景图压字，表格用 `<img>`）；统计区间锚定最近完整周五，显示「统计区间 YYYY-MM-DD ~ YYYY-MM-DD（周一至周五）· 每周六更新」；去掉板块右上说明、表格「数据日期/类别」列和策略表「长期回测参考」列。


**金银差异化阶段框架 + 周报左对齐（2026-12-16，`src/metal_stage.py`）**：废弃将 A股价格相位硬套金银的做法，改为贵金属「长期周期位置 + 当前驱动」双层标签（`metal_stage_series(s, dims, kind, ratio)`，2 周确认，组合样本 <30 周回退到长期位置统计）：①长期位置按 10 年（520 周）价格分位 + 40 周均线（≈200 日）+ 52 周收益 + 距 10 年高点回撤划分（牛市上行 / 高位调整 / 高位深调[白银回撤≤−40%] / 底部修复 / 长期熊市 / 震荡整理）；②当前驱动：黄金按货币信用(RAT/CRD/FX)、避险(RSK)、趋势(TEC)组合（如「避险信用托底 · 利率压制」），白银按金银比区间（≥80 深度低估 / 65–80 中性 / <65 趋于均衡）× 工业需求(IND)。前端 `#goods` 徽章配色与解读文案、`#weekly` 观察表与注脚已同步，**页面不出现任何券商/基金/海外投行名称**（当前黄金「高位调整 · 避险信用托底 · 利率压制」n=58、中位 +6.2%/68%；白银「高位深调 · 金银比深度低估 · 工业需求偏弱」n=405）。另 `#weekly` 条形图国旗与资产名改为左对齐（`rich` 中 `tx` 固定宽 74px + `align:'left'`）。


**#weekly 补齐世界地图全部股指 + STI 东财尾段（2026-12-16）**：`build_weekly_changes.py` 的 `G_IDX` 扩至 15 个海外股指（新增道琼斯 DJI、台湾加权 TWII、印度SENSEX、法国CAC40、新加坡STI、加拿大TSX、巴西IBOVESPA、澳洲ASX200，共 26 个资产，图表高度 520px），国旗映射 `FLAG_MAP` 同步补全。`overseas_util.py` 新增 `read_eastmoney_sti()`（东财 `secid=100.STI` 直接 HTTP 拉取，与 Choice xlsx 同口径，2026-11-18 收盘 5054.89 完全一致），新加坡 STI 已可更新至最新交易日，首页地图同步受益。**央行购金数据源调研（2026-12-16）**：WGC 官网 `gold-reserves-by-country` 的公开 xlsx 仅为免责声明空壳；实测可用主源为 ① akshare `macro_china_foreign_exchange_gold()`（中国央行月度黄金储备，万盎司，2008 起，已测通至 2026-09）与 `macro_china_fx_gold()`（黄金储备美元价值至 2026-11）；② IMF IFS（WGC 全球央行月度持仓的底层来源，滞后约 2 个月）；③ WGC Gold Demand Trends 季报（含未报告购金估计）。**白银六维分时代诊断（2026-12-16）**：近 10 年择时 +18.4% vs 持有 +10.1%（多头占比 65%，CRD/REL 长期正分）；1980–2000 择时 −2.2%/年（20 年商品熊中 REL 金银比反复抄底接飞刀）、2000–2010 择时 +16.2% 跑输持有 +21.1%（牛市被利率/美元维度震下车）；且 1990 年前缺铜价/STLFSI、2003 年前缺 DFII10、2006 年前缺广义美元，早期维度残缺且状态权重多处于等权回退，近 10 年超额收益含样本内学习偏差。


**黄金白银新规则 vs 原六维回测对比（2026-12-16，`src/exp_metal_new_framework.py`，央行购金缓存 `应用数据/pboc_gold_reserves.csv`）**：统一周五信号次周生效、单边万五、空仓 0 收益，窗口 2009–2026 与近 10 年。①**白银：简单新规则全面跑输原六维，勿推倒重做**——原六维 2009–2026 年化 +13.6%（夏普 0.50、回撤 −36.5%、多头占比 56%、调仓 73 次）vs 买入持有 +7.6%（夏普 0.19、回撤 −73.7%）；近 10 年原六维 +18.4%/0.70。所有固定规则均大幅落后：40周均线+5.2%、S1趋势+铜价+5.4%、S2趋势+金银比≥65 +5.8%（回撤−41.2%）、S4 20周线+金银比≥60 仅 +2.0%（调仓 136 次被高波动反复打脸）、最好的 S6（26周动量+金银比≥60+铜涨）也仅 +7.1%/夏普 0.30。②**黄金：原六维胜在回撤控制，央行购金因子有增益但样本短**——2009–2026 原六维年化 +7.3%、夏普 0.52、回撤仅 −19.3%（vs 持有 +8.4%/0.43/−43.8%）；G2（40周线+实际利率+央行购金）年化 +7.9%/夏普 0.47/回撤 −35.1%，G3（20周线+央行购金）近 10 年年化 +11.4%/夏普 0.73（略高于原六维 +9.9%/0.70，仍低于持有 +12.2%），但 PBoC 数据 2008 年起且增益主要来自 2022 年后购金范式，样本外期短。**结论：金银六维的价值在于「回撤减半、夏普提升」而非跑赢满仓；白银保留原六维，黄金可保留六维并以 20 周趋势+央行购金作辅助参考。**


**商品当前观察页（#goods）大幅精简（2026-12-16，模型不动）**：白银保留原六维体系，仅重构前端展示。首屏只保留：① 阶段徽章 + 56px 决策大字 + 一行同阶段统计 + 一句白话解读；② 右栏同阶段三数字 + 六维雷达图；③ 近 10 年 vs 全历史「六维择时 vs 买入持有」净值图与对比表（`#P-perf`）；④ `.metal-limit` 说明卡——白银明确解释「近 10 年跑赢而早期偏弱」主因是**早期指标欠缺**（1990 年前缺铜价/金融压力、2003 年前缺实际利率、2006 年前缺广义美元）及长熊市金银比接飞刀；黄金说明「以部分收益换取回撤减半」。其余分位条、分档表、指标明细、完整历史事件图、历轮熊市/相似形态全部收进 `#P-doc`「研究细节与长历史 ＋」（`renderMetalExtra` 懒加载初始化 ECharts）；删除回撤进度条、各指标历史走势 6 小图、双因子对照表及标题中的「海外投行」字样。


**商品定位页 1:1 对齐 A股定位页布局（2026-12-16）**：`#view-goods` 完全复用 `#a-view-pos` 骨架——顶部 sticky chips（`#goods-chips`：黄金/白银）→ Hero 左（kicker + `.ph-main` 长期位置胶囊 + 38px 当前驱动大字 + 已持续/同阶段统计 + 一句结论 + 金银比/综合分小字）/ 右（同阶段三数字表 + 六维分位条 + 「各指标历史走势 ＋」展开 6 张维度历史小图 `#P-gcharts`）→ `.eds-sec`「历史走势对比」（左历轮大回撤叠加 `#P-hist`、右相似形态 `#P-sim` + `.metal-limit` 早期指标欠缺说明）→ `.eds-sec`「近 10 年阶段时间带」（`#P-band/#P-years/#P-legend`，数据来自 `build_gold.py`/`build_silver_six.py` 新增 `pos.band` 近 520 周 `main` 序列）→ 「六维回测与研究明细 ＋」（`#P-rdoc` 懒加载净值图、近10年/全历史对比表、指标明细、分档表、完整历史事件图）→ `.ph-foot`。


**商品页说明改为分时代数据对比表（2026-12-16）**：`#goods` 的 `#P-limit` 去掉空泛文字描述，改为由 `G.chart` 净值实时计算的四段对比表（统计区间 ｜ 指标数据完整度 ｜ 六维年化 ｜ 持有年化 ｜ 六维回撤 ｜ 持有回撤）：近 10 年（2017 起，指标齐备）、2004–2016（有实际利率，2006 前缺广义美元）、1991–2003（有铜价，缺实际利率/广义美元）、1971–1990（缺铜价/实际利率/广义美元），表下仅留一行结论。样式已按用户要求去除 `.metal-limit` 蓝底框与左侧竖条，改用与投资策略页一致的 `.eds-sub` 小标题 + 纯 `.ind-table`（无底色、无高亮行）。


**商品页表格全宽 + 「指标说明」修复（2026-12-16）**：①修复「各指标历史走势」点击无反应：原因是第 762–763 行残留旧 `bindDocToggle`（调用已不存在的 `renderDimTrend`），与第 1109 行新增 click 监听双重触发导致展开后立即收起；已删除旧绑定，统一改为 `bindDocToggle(P+'-gbtn', P+'-gdoc', '指标说明', ...)`。②按钮更名「指标说明 ＋」，展开区 `#P-gdoc` 顶部新增 `#P-dimdoc`（复用 `.doc-params` 两列卡片，解释黄金 6 维 / 白银 6 维的含义与利多利空方向），下方保留 6 张近 10 年维度历史走势图。③分时代回测表 `#P-limit .ind-table` 改为 `width:100%` 拉满全宽。


**黄金白银利率口径显式标注「美国」（2026-12-16）**：核查确认 `build_gold.py` / `build_silver_six.py` 的 RAT 维度本就使用 FRED 美国利率（`DFII10` 美国10Y TIPS 实际收益率、`DGS2` 美国2Y国债、`FEDFUNDS` 联邦基金利率、`T10YIE` 美国10Y盈亏平衡通胀），非中国利率；因页面未写「美国」易致误解，已将指标名改为「美国 10Y 实际利率 13 周变化」「美国宽松预期（2Y 国债−联邦基金利率）」「美国 10Y 盈亏平衡通胀 13 周变化」，同步更新 `metal_stage.py` 标签「美国实际利率压制 · 避险退潮」及 `#goods`「指标说明」文案（明确黄金白银以美元计价，使用美国利率）。


**首页行业板块图（2026-12-16 已撤下，待用户重新规划）**：世界地图与「研究框架」之间的 `#sector-city-sec` 曾尝试 3D 方块、卡通/全息/等距 SVG、点阵街区、群岛、城市长卷、小型 SVG 网格、Tabler 图标拼接、unDraw 专业插画（`wind-turbines`/`houses`/`city-life`/`factory`/`container-ship` 同视角组合）等十余版，均未达用户要求，**已从 `index.html` / `app.js` / `style.css` 全部移除**（版本 `2026121645`），代码与数据文件（`web/sector_city.js`、`web/sectors_city.js`、`src/build_sector_city.py`、`web/icons/sectors/`）保留未删。调研结论：免费无署名库（unDraw / Tabler / Lucide / Kenney / SVG Repo）均无现成的「10+ 行业同比例模块化城市 SVG 套件」；若未来要做全 31 行业写实等距城市，需采购付费矢量包（Freepik / Vecteezy / Iconscout）或由用户提供素材。


**A 股当前定位页新增「指数历史走势 K 线」（2026-12-17）**：位于 `#ph-gdoc` 与「历史走势对比」之间（`#ph-kline-sec`，`renderPhaseKline()`）。日 K + 成交量副图 + MA20/MA60，数据来自 `web/data-kline.js`（`window.WAW_KLINE`，进入定位页时 `ensureKline()` 懒加载，不拖慢首页）；`build_web_data.py` 新增 `_fetch_full_history()`（东财接口），为缺本地 Excel 的 **上证50（1.000016）** 补齐 2005 年起 5332 条真实 OHLC，并补全 `中证2000` 腾讯代码 `sh932000`。交互：默认高亮当前阶段区间（取 `phase.band` 末尾连续同 `m+s` 的起点，刚确认不足 5 日的阶段给最小 5 日可视宽度）；**鼠标悬停当前阶段高亮区**（`zr mousemove` + `convertFromPixel` 判定）或点击「高亮相似区间」锁定，即点亮 `phase.analog[pWin]` 全部相似段（蓝底 + 相似度%）及其后续 L 日（浅蓝点线框）；底部相似段胶囊可点击缩放到该历史区间，「回到最新」复位。窗口切换与 `#ph-win` 联动，另有近1年/3年/10年/全部快捷缩放。


**修复投资策略页空白（2026-12-17）**：工作区 `web/app.js` 曾被覆盖丢失三个函数定义——`renderCTA()`（路由 `#cta` 调用）、`renderOption()`（路由 `#option` 调用）、`renderPaper()`（`renderAlloc()` 末尾调用），导致点击 CTA/期权页抛 `ReferenceError` 整页空白。已从 `HEAD`（`088ed40`）逐字提取补回，保留本会话新增的 K 线、相关性排序等功能；`app.js` 升至 `2026121714`，三个策略页均已实测渲染正常。


**黄金 / 白银新增「同一阶段对比」K 线图（2026-12-17，已拉长至 1971 年）**：`src/build_metal_kline.py`（已注册 `run.py`，位于 `build_silver_six.py` 后）生成 1971-01-01 以来约 1.46 万根 K 线（`web/metal_kline.js`，约 1.1 MB，现货无集中成交量故不显示量柱）：**2006-12-18 起**用新浪伦敦现货 XAU / XAG 真实日 K OHLC（剔除未收盘当日 bar）；**2006-12 以前**用与 `build_gold.py` / `build_silver_six.py` 一致的重叠月比例拼接（黄金 1975-01 起为 `gold_brent.csv` 日度定盘收盘、更早及白银 2006 年前为 `wb_metals_monthly.csv` 世界银行月频按工作日铺开），早期以 `o=h=l=c` 平线蜡烛如实呈现、不虚构日内影线，图例注明「2006-12-18 前为定盘价拼接（无日内高低）」。`web/app.js` 将原 A 股 K 线抽取为通用引擎 `mountTerminalKline(opts)`（十字光标、行情卡左右避让、MA5/10/20/60、当前阶段高亮、悬停/锁定相似段、近1/3/10年/全部缩放），A 股 `renderPhaseKline` 与金银 `renderMetalKline` 共用；金银相似段在前端按周五归集周线后做 13 周 Pearson 相关匹配（≥95% 优先、不足两段放宽至 ≥90%，非重叠间隔 ≥13 周，后续窗口 65 个交易日）。注意：函数内避免声明与全局 `W` 同名的局部常量（曾因子状态窗口 `const W = 13` 遮蔽 `WAW` 触发 TDZ 报错）。


**本周变动总览新增「A股板块」子页（2026-12-17，`#weekly/sector`）**：`src/build_sector_weekly.py`（已注册 `run.py`，位于 `build_weekly_changes.py` 后）输出 `web/sector_weekly.js`（约 543 KB，前端 `ensureSectorWeekly()` 懒加载，不影响首页与其他页面）。①**增量更新**：用 Tushare SDK（读 `~/.ashare_env`，第三方镜像需走 SDK 自带 gzip）自动补齐 `alt_top_list_tushare.csv`（龙虎榜）、`alt_limit_cpt.csv`（涨停概念）、`alt_dc_hot.csv`（东财人气榜）至最新交易日，断网/无 token 自动回退本地文件；个股大单+超大单净流入（`alt_moneyflow_tushare.csv`）按行业/主题聚合缓存至 `cache/sector_flow_daily.parquet`（`v2:` mtime 标记，含 `kind` 列区分行业与主题，避免「银行」同名主键冲突）。②**五维评分（0–100）**：RS 相对强度 25%（20/60 日相对沪深300 超额横截面分位）+ CAP 资金趋势 25%（20 日主力净流入/成交额分位 + 近 4 周净流入周数）+ VAL 估值位置 15%（自身近 5 年 PE 分位反向）+ CAT 事件催化 15%（20 日龙虎榜净买强度 + 涨停概念关键词 + 政策事件关键词）+ POS 拥挤安全 20%（100 − 20 日成交占比近 3 年分位）；≥68 且拥挤度 <85% 为「重点配置」，≥56「积极关注」，≥44「中性观察」，其余「暂避偏弱」。**注意单位**：板块 `amount` 为元、主力净流入为亿元，计算占比须先 `/1e8` 统一。③**页面位置与版式（2026-12-17 定稿：`#a-share/sector`，已从 `#weekly` 迁出并去除卡片大框）**：A股「当前观察」页头右侧为 **指数 / 板块 / 个股** 子菜单（`#a-obs-nav`，取代了原 `A股/美股/日股` 切换栏；`#a-share/stock` 为建设中占位页，旧链接 `#weekly/sector` 自动重定向到 `#a-share/sector`）。板块页复用全站 `.eds-sec` 开放式白底分节（无外框卡片）：4 栏 KPI 条（SVG sparkline / 评分条 / 资金流柱 / 拥挤度条）→「相对强度与资金流向」（四象限气泡图 + HTML 双向资金流列表）→「板块配置价值排行」（状态点徽章、综合分迷你条、近 24 周 SVG 迷你走势、点击行展开 `.wks-inspector`，右侧图表支持「净值 vs 沪深300 / 相对强弱 / 周度资金流」切换）→「热门概念与政策催化」（点击板块标签 `wksJumpTo()` 直达评分）。当前（2026-12-16）重点配置为汽车（82.7）、食品饮料（74.0）；家用电器（96%）、半导体电子（90%）、银行（87%）触发高拥挤预警。④**阶段文案修正**：`renderPhase()` 中熊市持续周数 ≥ 历史均值 1.05 倍时，结论写「已超历史均值 X% · 仍偏防御，等待企稳」（修复科创50「17 周 > 均 12.9 周却写已接近均值」的矛盾）；整段口径写为「本轮熊市已持续 X 周 · 历轮熊市中位 Y 周」。


**首页「全球资产地图」与「中国产业地图」（2026-12-17 定稿）**：
- **全球资产地图（ECharts 2D 微浮雕点阵，`renderWorldMap()`）**：使用 `world-dots.json` 渲染 3 档地势起伏圆点 + 高地微阴影层，国旗/商品胶囊与 SVG 折线引线锚定经纬度；WebGL 波浪方案已按用户要求撤下并移除代码。resize 断点统一为 900px。
- **中国产业地图（2D 点阵 + 微浮雕，全 20 大主题标注）**：`src/build_china_dots.py`（输入缓存 `应用数据/china_provinces.json`）生成 `web/china-dots.json`（4,344 个陆地点，含地势等级 `elev` 0~3、省界折线 `outlines` 与南海虚线 `jd`）。前端 `.cn-map-stage` 宽 1180px、`aspect-ratio: 1180/660` 对应坐标轴 `96×53.7` 严格 1:1 等比例；描出省界细线、**不显示省份名称**、无经纬度标注。`CN_PIN_CFG` 覆盖全部 **20 大主题**（左 9 右 11 按像素排布，纵向间距 ≥48px 不交叉），以评级色圆点（红=重点配置 / 金=积极关注 / 灰蓝=中性偏弱）+ 白色图标胶囊标注（新增 `house/crane/steel/flask/gear.svg` 与 `oil.svg`），下方 `.cn-legend` 展示三色图例。点击调用 `wksGoSector()` 跳转 `#a-share/sector` 并自动选中展开该板块。窄屏（≤900px）隐藏地图，显示两列产业评分列表（注意 `#cn-map` 隐藏时 `clientWidth=0`，移动端分支须在 `clientWidth` 判断之前执行）。**标签格式（2026-12-18 简化）**：`图标 + 板块名 + 今年涨幅(YTD) + 综合分数(取整)`，引线偏移 ×0.92 收紧。**悬浮交互升级（2026-12-19）**：中国地图悬浮框 `cnTipHtml()` 精简为仅「板块名 · 得分 + 今年涨幅」；世界地图（含商品点，系列名 `commodities`，key 前缀 `cmd:`）与中国地图均支持**圆点 ↔ 胶囊标签 ↔ SVG 引线双向高亮**（`mouseover/mouseout` 联动 `.map-pin.hl` 与 `path.hl`，蓝边+浅蓝底+文字加粗，不用 `transform: scale` 以免破坏左侧 `translate(-100%,-50%)` 定位）。**引线统一规范（2026-12-19）**：世界地图与中国产业地图共用 `LEAD_STROKE='#8B9BB8'`、`LEAD_WIDTH='1.15'`、`leadMarkerDef()`（同色系小箭头）与 `roundedOrthoPath()`（4px 微圆角直角折线，箭头距圆点 9px）；中国地图不再对拥挤板块使用金色虚线引线（拥挤提示仅保留在胶囊边框），悬停时引线统一变为 `#2F6BFF`。


**板块评分轮动回测与板块配置页重排（2026-12-18）**：新增 `src/build_sector_rotation.py`（已注册 `run.py`，位于 `build_sector_weekly.py` 后）→ `web/sector_rotation.js`（约 49 KB，与 `sector_weekly.js` 并行懒加载）。**回测口径**：20 大主题市值加权日收益，2016 年预热、2017-01-20 ~ 2026-12-17（501 周）；每周五用当时可见数据计算五维分（RS 25% + CAP 25% + VAL 15% + CAT龙虎榜 15% + POS 20%），**周五收盘成交（尾盘竞价可执行）、持有完整下周一至周五**，单边万五按换手双边扣除。**核心结果**：沪深300 年化 +0.97%（回撤 −46.0%）、20主题等权 +4.07%（−30.9%）、≥68分重点配置 +6.42%（−32.6%，夏普 0.43）、**Top3 周频剔拥挤 +13.58%（−31.1%，夏普 0.78）**、**Top5 周频剔拥挤 +9.99%（−27.8%，夏普 0.65，卡玛 0.36）**、Top5 4周频 +6.99%（−23.7%）；不剔拥挤 Top5 为 +11.30%（−29.2%），说明剔拥挤主要降回撤而非增收益；周度 Spearman IC 仅 0.018（样本内框架回测，须如实提示）。**注意**：早期版本曾每周跳过周一收益，导致基准年化虚低至 −2.9%，已修正为完整周收益。`#a-share/sector` 页面重排为：① Hero（本期 Top5 持仓 + 回测结论 + 年化/回撤/夏普三 KPI）→ ②「评分轮动回测」（可切换 Top5周频/Top3周频/Top5·4周频/≥68分 的净值+回撤图、对比表、分年度表、近 8 期调仓记录）→ ③ 配置价值排行表（原四象限散点与资金流图收进「相对强度 × 资金趋势分布图 ＋」懒加载展开）→ ④ 热门概念与政策催化。


**板块两层进攻策略（主线 Top1 + 细分 Top2·周频）正式上线（2026-12-18，`#sector`）**：顶部「投资策略 → 板块策略」为 `#sector`（`view-sector`，`renderSectorStrat()`），页面完全复用 CTA / 股指期权策略模板（Hero 持有结论 + wbar + kvr 主线/评估/回撤 → 8 格 mrow 指标条 → 业绩回测与模拟盘（净值/回撤/对比表/分段稳健性展开）→ 策略怎么工作（左 hrow 参数 + 右主线内细分得分条形图 + 规则展开）→ 持仓与调仓（arank 主线内细分排行 + 近期调仓/板块贡献/分年度收益 Tab）→ 局限折叠）。
- **构建脚本**：`src/build_sector_strat.py`（已注册 `run.py`，位于 `build_sector_rotation.py` 后）→ `web/sector_strat.js`（约 123 KB，随 `index.html` 直接加载）；市值加权细分行业指数缓存 `cache/sub_industry_mv_daily.parquet`；模拟盘状态存于 `应用数据/sector_strat_state.json`（`version: v2_two_stage`）。
- **策略规则（2026-12-18 由双周宽主题 Top1 升级）**：
  1. **第一层定主线**：20 大主题（市值加权）`进攻得分 = 80% × 120日相对沪深300超额分位 + 20% × 20日相对超额分位`，只选第 1 名（网格验证主线分散到 Top2 会大幅稀释收益并放大回撤）。**参数来源与稳健性（2026-12-18 补测，`src/exp_sector_param_robustness.py`）**：80/20 与 120/20 日最初为动量文献经验先验（非网格寻优产物），补测 72 组参数后恰为全网格最优（同口径年化 +30.96%/夏普 1.06/回撤 −30.43%，前段 +31.60%、后段 +30.39%）；纯 120 日 +25.73%/回撤 −40.83%，纯 20 日 −4.02%。注意该点属于**较窄山脊而非宽平台**：长窗改 180/250 日降至 +9.25%/+19.61%，短权重升至 40% 降至 +7.17%~+25.09%（60:40），存在对 2019–2021 白酒新能源与 2023–2025 AI 行情的阶段性依赖，勿为追网格峰值频繁调参。
  2. **第二层选细分**：在该主线内部按同一得分选前 2 个细分板块，权重 **60% / 40%**；主线仅有 1 个细分时（如银行/煤炭/家电），余仓 40% 留现金（比补配宽主题回撤更小）。
  3. **数据混合口径**：细分 ETF 上市满 120 日且近 20 日日均成交额 ≥0.5 亿元前，用 `panel_csi_all_full.parquet` 聚合的**市值加权细分行业指数**（39 赛道映射见 `GROUP_TO_IND`）；满足条件后切换为真实 ETF 复权收益（`close/pre_close - 1` 含分红）。本地 `alt_etf_daily.csv` 截至 2026-08-28，此后自动回退细分指数。
  4. **调仓**：每周五收盘评估并按收盘价成交，单边万五按换手双边扣除（每日监控实测年化降至 +16%~+23%，周度过滤噪音最优）。
- **回测表现（2017-01-06 ~ 2026-12-17）**：年化 **+32.07%**、最大回撤 **−28.36%**、夏普 **1.09**、卡玛 **1.13**、年单边换手 13.6 倍；前段 2017–2021 年化 +30.7%/夏普 1.06，样本外 2022 至今 +30.9%/夏普 1.05。当前（2026-12-17）：主线**食品饮料** → **白酒 60% + 食品饮料 40%**。
- **研究排雷结论**：110 个细分行业动量回测全部亏损（游资 A 字反转），只在 20 大主题做；追放量、资金流加速度单因子为负收益；200 日均线总开关在 A 股 V 型底部严重滞后踏空；全站 `.seg-btn` / `.ph-win .seg-btn` 尺寸已统一为 `padding: 5px 14px; font-size: 12.5px`（与 `#a-obs-nav` 一致）。离线研究脚本保留在 `src/experiment_rotation_v2.py` 与 `src/experiment_offense.py`。

**板块页更名「板块观察」+ 板块策略定稿「同花顺信号篮子 + 去重ETF执行」（2026-12-18，`#a-share/sector` + `#sector`）**：原「板块配置」更名「板块观察」（`#ahead-title` / `#ahead-kicker` 随子页联动为 `板块观察 / Sector`），**页面彻底剥离策略回测内容**（移除 `renderSectorBacktest` 及 `sector_rotation.js` 加载），「板块评分排行」标题右侧放置「查看板块轮动策略 →」直达 `#sector`。曾尝试真实行业摄影拆解图（`.obs-*` + `web/industry/*.jpg`），用户反馈不符合预期，**已全部撤除并清理样式与图片**。
- **细分口径对比与最终选择（2026-12-18，`src/build_sector_strat.py`）**：
  1. 排查发现 515170 食品饮料ETF 含 ~51% 白酒，与 512690 酒ETF 实盘重复严重；而同花顺信号指数中「食品饮料」本就是食品+乳制品+软饮料（非酒），改用 **159151（中证全指食品ETF，0%白酒）** 即可让实盘与回测严格一致，且回测收益不变（`SECTOR_GROUPS` 中食品饮料仅匹配 `全指食品`）。
  2. 曾测试改用 `ml_data/index_member/index_member_all.parquet` 的**申万 2021 L2/L3 严格互斥细分（`src/experiment_sw_subsectors.py`）**：全周期年化从 +32.07% 降至 **+27.04%**、夏普 1.09→0.92、2022 后 +31.01%→+19.85%。原因是同花顺行业划分更贴合 A 股资金主线篮子（光模块/服务器、铜金稀土等），申万拆分后易选到主线内的弱势分支（锂钴、消费电子等）。
  3. **100% Top1 单押测试**：同花顺口径 Top1 100% 年化 +32.79%（仅多 0.7pp）但最大回撤扩大至 **−39.42%**（卡玛 0.83）；申万口径 Top1 100% 为 +26.32%/−36.70%，均不如 **Top2 60/40 周频**。
  4. **定稿**：保留同花顺细分信号篮子（60/40 周频，年化 **+32.07%**、回撤 **−28.36%**、夏普 **1.09**、卡玛 **1.13**），实盘 ETF 执行层去重（食饮→159151，半导体设备→159516/588170 与芯片→159995 区分）。页面通过 `GROUP_ETF` 展示实盘 ETF 简称与代码（Hero 标题为「持有：酒+食品」，小字带 512690.SH / 159151.SZ）。
- **策略页图表与标题规范（2026-12-18）**：四个策略页 Hero 标题统一由 CSS `#av-act, #ss-act, #cta-act, #opt-act { font-size: 32px !important; }` 锁定，JS 不再覆盖字号；大类资产权重条小字带 ETF 代码（`ETF_CODES`）。「实盘持仓与成交」展开按钮（`*-ppbtn`/`*-ppdoc`）统一放在业绩区对比表与注脚（`*-note`）之后，勿放在净值图上方。
- **动态事件驱动框架评估（2026-12-18，用户提议「每日早晚检索宏观/政策/产业/企业家新闻 + 筹码/位置/相对强度动态调仓」）**：实证约束——①`build_sector_weekly.py` 已测过「RS25%+CAP25%+VAL15%+CAT15%+POS20%」混合评分，回测年化仅 +6.4%~+13.6%（周度 IC 0.018），远低于纯 120/20 动量 +31%；②每日监控调仓年化降至 +16%~+23%（A股消息脉冲 A 字反转，短线新闻易被量化抢跑）；③历史新闻无干净时间戳存档，LLM 回测极易引入未来函数。可行路线：**周频量化动量作主引擎，新闻事件层只做「结构化催化剂日志（`catalyst_log.csv`）+ 正向共振加分（≤10分，须20日相对强度确认）+ 逻辑证伪否决（政策/产业逻辑逆转且相对强度破位时提前降仓）」**，先以影子信号运行 4–8 周样本外验证，不直接驱动日内交易。**多主线分散实证（`src/exp_sector_catalyst_pool.py`）**：用户进一步提议「持有多个候选主线 + 持续催化去弱留强」，回测证伪了仓位分散——Top2 等权 +14.34%（回撤 −37.25%）、Top4 排名缓冲持有 2 条 +12.68%、60%Top1+40%缓冲卫星 +15.53%，均大幅跑输 Top1 集中（+30.96%/−30.43%）；即便只选 1 条但在动量前 3 名中优先选「等权20日收益>加权20日收益（广度扩散）」的主线，年化也降至 +22.48%（A股主线常由权重龙头先涨，等广度确认已偏后段）。结论：**去弱留强应用于「Top3~5 观察池的主线筛选与换仓触发」，而非同时持有 2~3 条主线**；事件催化的价值在于验证当前第 1 名逻辑延续（避免过早被震出）或识别逻辑证伪（在 120 日得分尚未回落前提前切换）。

**主线观察池与桌面「量化策略」同步上线（2026-12-18）**：①新增 `src/build_catalyst_pool.py`（已注册 `run.py`，位于 `build_strategy_monitor.py` 后）→ `web/catalyst_pool.js`：读取桌面 `~/Desktop/量化策略/05_信息收集/catalyst_log.csv`（事件日志单一事实源，字段 `date,slot,category,title,summary,direction,strength,themes,source_name,source_url`，`themes` 以分号分隔 20 大主题名），按「方向×强度×0.5^(天数/7)」计算 7/30 日催化热度，结合 `sector_strat` 动量 Top5、`rs20` 与 `marg_buy20` 拥挤分位输出共振状态（催化共振·留强 / 纯价格动量·待催化 / 催化先行·待价格确认 / 逻辑证伪·去弱预警）、池外催化关注（动量未进前5但 |催化热度|≥1）及影子调仓信号，逐日存档 `cache/catalyst_shadow_log.csv` 供 4~8 周样本外对比；`#sector` 新增 `#ss-s-pool`「主线观察池与催化确认」面板（`renderCatalystPool()`，影子信号不直接驱动调仓）。②新增 `src/export_quant_desktop.py`（已注册 `run.py`，位于 `build_catalyst_pool.py` 后）：把四个实盘策略（`01_指数策略` / `02_板块轮动策略` / `03_CTA商品趋势策略` / `04_股指期权策略`）的当前信号、模拟盘状态、回测摘要、分年度收益、调仓与成交记录及 `策略说明.md` 同步到 `~/Desktop/量化策略/`，`05_信息收集/` 存放 `catalyst_log.csv`、`主线观察池.csv`、`观察池快照.json` 与 `每日简报/`。注意：网站单一事实源仍为 `应用数据/*_state.json` 与 `web/*.js`，桌面目录为只读导出镜像（`catalyst_log.csv` 除外，由每日信息采集追加）。

**海外新闻自动采集与策略页 UI 统一（2026-12-18）**：①新增 `src/fetch_catalyst_news.py`（已注册 `run.py`，位于 `build_catalyst_pool.py` 前，异常时仅告警不中断）：实测 Tushare 镜像支持 `news(src="wallstreetcn")`（海外快讯约 500 条/天）、`news(src="sina")`（全球 7×24 约 1500 条/天）、`major_news()`（长篇约 800 条/天）与 `cctv_news(date)`（新闻联播）；按标题强关键词规则（宏观政策/美联储/工信部/马斯克机器人/英伟达算力/创新药/消费/原油/黄金/稀土煤炭）自动映射 20 大主题并追加至 `catalyst_log.csv`（`slot="自动"`，标题前缀去重，单次上限 10 条），候选池存 `05_信息收集/raw_news/YYYY-MM-DD.json`；注意必须只匹配标题并过滤个股公告/听证会/多主题汇总，否则会引入大量噪音。②四个策略页展开按钮统一命名为「实盘持仓记录」（`av-ppbtn`/`ss-ppbtn`/`cta-ppbtn`/`opt-ppbtn`）；板块策略删除模拟盘「本金 X 万·起始日」文字与「分段稳健性检验」展开项。③`src/build_cta.py` 新增 `SYM_CN` 25 个商品期货中文名映射（`sig_rows[].name_cn`），CTA 持仓表、仓位条形图与新挂单说明均显示中文名+代码。④`#ss-s-pool` 改版为「主线观察池与去弱留强」：顶部复用首页研究框架风格的四步 SVG 流程卡片（候选筛选→催化确认→留强持有→去弱替换），下方动量 Top5 与池外催化关注合并为**一张固定列宽 `.pool-tbl` 表格**（分组分隔行展示池外关注，统一单元格 `padding: 9px 12px` 保证共振状态列间距一致），近期重大事件同表式展示。⑤新闻采集补充（2026-12-18）：默认回溯 7 天快讯，单主题单次限 3 条、同品种日内价格快讯（`flash_group`）去重，过滤大盘盘面播报（`三大指数/涨幅居前`）与娱乐八卦（`代言人`），避免 Top5 主线催化因宏观新闻占满名额而显示为 0。**板块划分核查**：同花顺无独立「机器人」一级行业——三花智控属家用电器、拓普/双环/贝斯特属汽车配件、埃斯顿/绿的谐波属机械基件、汇川技术属电器仪表、鸣志电器属电气设备；中证机器人指数（`H30590.CSI`）前 15 大权重横跨专用机械 23.5%、家电 13.6%、电器仪表 13.5%、汽配 10.2%、软件 9.8%、机械基件 9.3%、工程机械 5.9%。当前 `GROUP_TO_IND["机器人"]=["专用机械","电器仪表"]` 仅覆盖约 37% 权重（尚未改，待用户确认是否纳入机械基件/汽配）。**39 赛道全量审计（2026-12-18，`src/audit_sector_mapping.py`，缓存 `cache/sector_mapping_audit.csv` 与 `etf_benchmark_weights.parquet`，尚未改线上）**：①完全同质代理（ETF 上市前收益 100% 相同）：`半导体设备=芯片=['半导体']`（北方华创/中微/拓荆在同花顺均归半导体）、`人工智能=云计算软件=['互联网','软件服务']`、`电池=光伏=新能源=['电气设备']`（宁德/阳光/亿纬/隆基均归电气设备）。②严重错配：`主要消费(159928)` 篮子误用零售 `['百货','超市连锁','商品城']`，与真实指数（白酒36%+农业20%+食品15%+乳制品12%）权重覆盖 **0%**；`人工智能(159819)` 覆盖率 **18.4%**（漏半导体 40%：寒武纪/海光/澜起）；`新能源车(515030)` 覆盖率 **19.5%**（漏电气设备 38% 宁德时代、小金属 15%、电器仪表 8% 汇川、家电 6% 三花）；`非银保险(512070)` 覆盖率 **39.6%**（真实为证券 60%+保险 39%，与证券ETF高度重叠）；`稀土(516150)` **40.1%**（漏矿物制品 14% 金力永磁、普钢 6% 包钢、铝 6%）；`军工国防(512660)` **49.9%**（漏军工电子元器件/通信 23%）；`传媒影视(512980)` **48.3%**（漏互联网游戏 47%）；`旅游(159766)` **55.5%**（漏航空 29%+机场 12%）；`油气石化(561360)` **56.2%**（漏油运水运 15%+油服化工机械）；`新能源(516160)` **59.3%** / `光伏(515790)` **63.4%** / `基建(516950)` **63.9%**（漏工程机械 24% 三一/中联/徐工）；`医疗(512170)` **72.4%**（漏 CXO 药明康德/康龙化成在同花顺归化学制药）；`生物医药(512010)` **77.9%**（漏迈瑞/联影归医疗保健）。③20 大主题层面：`电器仪表`（汇川/中控工控）误归 `半导体电子`；`通信设备`（光模块）与软件互联网混在 `计算机软件`；`新型电力`（核电/水电运营商）与 `电气设备`（制造）混在 `新能源设备`；`船舶` 混在 `军工农业其他`；另有 28 个证监会行业名（约 70 只新股，如 `专用设备制造业`、`电力、热力生产和供应业`）未映射落入「其他」。**行业映射保持原样 + 概念穿透与真实 ETF 计价修正（2026-12-18 最终定稿，已上线）**：①用户澄清本意是「事件催化要穿透到跨行业概念关联，而非改动策略行业划分」，已将 `src/theme_map.py` 与 `build_sector_strat.py` 的 `GROUP_TO_IND` **还原为原版映射**（上述审计结果仅存档于 `audit_sector_mapping.py` 供参考，不改动策略篮子）。②**修复持仓显示「指数」的问题**：根因是 `alt_etf_daily.csv` 的板块 ETF 行情停在 2026-08-28，且 `159151.SZ` 等 8 个赛道 ETF 近 20 日日均额低于 0.5 亿门槛。已在 `update_tushare.py` 中新增 `_load_env_file()`（自动解析 `~/.ashare_env`，兼容 `export` 前缀与后行覆盖前行，避免直连旧默认镜像）与 `sector_etf_universe()`（39 赛道各自历史成交额前 2 的 ETF + `GROUP_ETF` 代码，共约 65 只纳入 `update_etf()` 每日更新），已补齐 6142 行至 2026-12-18；同时将 `build_sector_strat.py` 的 ETF 启用门槛从 `amt20 >= 0.5` 亿降至 **`>= 0.05` 亿（500 万/日）**，确保已上市 ETF 一律用真实 ETF 复权收益计价（仅未上市前用行业指数）。当前持仓：**酒ETF 60%（512690.SH）+ 食品ETF 40%（159151.SZ）**（均为 `src="ETF"`），回测（2017–2026）年化 **+31.21%**、最大回撤 **−29.54%**、夏普 **1.06**、卡玛 **1.06**。③**概念穿透映射（`fetch_catalyst_news.py` 的 `CONCEPTS`）**：机器人/Optimus/减速器/丝杠/执行器 → `机械装备;汽车;家用电器`（穿透至三花智控、拓普、双环），AI/算力/光模块/存储/英伟达 → `半导体电子;计算机软件`，创新药/CXO → `医药生物`，消费/以旧换新 → `食品饮料;家用电器`，军工/商业航天 → `军工农业其他;机械装备`；现有机器人事件已重打标签，家用电器与汽车因此正确显示为「催化共振·留强」。④**高重大性新闻过滤（文献依据）**：参考 RavenPack（Relevance 相关度 + Novelty 新颖度 + Materiality 重大性）、Loughran-McDonald (2011) 金融语境词典、Tetlock (2007) 新颖度衰减、Cohen-Frazzini (2008) 供应链传导、华泰金工《舆情因子和BERT情感分类模型》(2020) 与《LLMRouter-GRU：“舆情分诊台”》(2025)、中泰证券《基于新闻舆情数据的选股因子》(2020，强相关且去重后高情绪多头年化 31.22%)，新增 `LOW_MATERIALITY` 词库剔除营销公关软稿（投放、量价平衡、前景依然向好、品牌500强、智能工厂入选、座谈会等）及无关 SpaceX 动态。⑤`#ss-pool-table` 的「共振状态」列改为居中显示，消除右对齐数字与左侧徽章的视觉拥挤。⑥`run_sector_paper()` 修复：未成交挂单在目标代码集合变化时即使同一信号周也会自动刷新。业绩图采用动态网页交互版式（`mountPerfPair(navId, ddId, navOpt, ddName, cumRets, dates, unit)`，HTML 中每个 `*-dd` 上方配 `<div id="*-dd-bar" class="dd-bar">`）：主净值图保持纯净（自然 `scale:true` 刻度，不画文字/点位标注），与回撤副图通过 `echarts.connect('perf-'+navId)` 联动十字光标；`calcDdWindows()` 计算最大回撤与最长水下区间，渲染为副图上方的 `.dd-chip` 胶囊开关（默认高亮最大回撤，悬停/点击切换高亮区间，`ddBandMarkArea` 无边框淡色带，画布内零文字遮挡；副图高 120px，`grid.top:12`）。

**周度评分单一口径清理 + 策略检验看板上线（2026-12-18，`#monitor`）**：①`src/build_indexsix.py` 彻底移除慢频（slow）指标、慢频状态加权、`equity_pct`（战略权益仓位）、`tactic_weight/cash/threshold` 及 `radar/dims/detail/backtest.slow`，综合分 = 周度评分（`scores.fast = scores.combined`），`sixdim.js` 由 154 KB 精简至约 106 KB；前端与下游脚本（`build_paper`/`build_alloc`/`build_weekly_changes`/`build_mp_report`）均只读 `scores.fast`/`radar.fast`/`detail.fast`，已实测兼容。②新增顶部一级导航第 4 键「策略检验」看板（路由 `#monitor`，`view-monitor`，`renderStrategyMonitor()`，已删除头部「数据截至/每日自动对账」及「同一时间段口径」注记）：`src/build_strategy_monitor.py`（已注册 `run.py`，位于 `log_recommendation.py` 前）→ `web/strategy_monitor.js`，汇总板块轮动（`sector_strat_state.json`）、大类资产（`paper_state.json`）、CTA（`cta_paper_state.json`）、股指期权（`option.js` paper）四个模拟盘，对比同期回测收益差、回撤比、跟踪相关性（≥8 期重叠才计算）与年化跟踪误差，输出「样本积累中/正常/关注/预警」评级及近 2 年回测+实盘锚定对比图；评估纪律：每日对账、每 4 周体检、每季度初评/半年定论、期权每 20~30 笔平仓评估，样本未满不调参。

**ETF/LOF 四维通用筛选器（2026-12-18，`src/select_etf.py`，已接入 `run.py` 位于 `build_alloc.py` 前）**：所有大类资产 ETF 统一按「①规模适中（各类别 min/max AUM + 上市满120日）→ ②近20日日均成交额 ≥0.3亿 → ③综合费率（管理+托管）≤ 同类最低+0.20% → ④近60日跟踪误差（相对同类中位数收益年化偏离）→ ⑤近20日溢价率（close/unit_nav−1）」筛选，综合分 = 40%费率 + 30%低溢价 + 30%低跟踪误差（同类内分位），结果缓存 `应用数据/cache/etf_selections.json`（当日有效，`run.py` 每日刷新一次），入选新 ETF 的全历史日线缓存在 `应用数据/cache/selected_etf_daily.parquet`（并加入 `update_tushare.py` 的 `PORTFOLIO_ETFS`）。当前入选：**纳指ETF `513390.SH`**（博时，费率 0.65%、规模 55.2亿、20日溢价 +16.51%、跟踪误差 0.072%，替换原 `513100.SH`）、**黄金ETF `518660.SH`**（工银瑞信，费率 0.20%，替换原 `518880.SH`）、国债ETF `511260.SH`、短融ETF `511360.SH` 不变。`build_alloc.py` 通过 `load_etf_ret()` 将新 ETF 上市前历史用原默认 ETF 收益拼接，保证 10 年回测不断档，并在 `alloc.js` 输出 `etf_codes` / `etf_meta`；`build_paper.py` 自动读取 `alloc.js` 的 `etf_codes` 映射并在标的代码变化时挂出下周一开盘换仓单；前端权重条代码优先读 `A.etf_codes`。注意：Tushare `etf_basic.csv` 中同类 ETF 跟踪不同指数（如 5年/10年/30年国债）时，跟踪误差以同类中位数为代理基准，跨久期比较仅供参考。

**大类资产策略重构上线（2026-12-19，4 风格替代 7 宽基 + QDII 溢价风控）**：①`src/build_alloc.py` 资产池由「7 宽基+金债纳银」改为 **8 资产：红利低波（H30269.CSI → 512890.SH）、创成长（399296.SZ → 159967.SZ）、创业板指（159915.SZ）、中证1000（512100.SH）+ 黄金ETF（518660.SH）+ 国债ETF（511260.SH）+ 纳指ETF（513390.SH）+ 白银（161226.SZ）**；`EQ = ["红利低波","创成长","创业板指","中证1000"]`。风格指数长历史缓存 `cache/style_indices_daily.parquet`（ETF 上市后拼接真实 ETF 复权收益含分红），纳指溢价缓存 `cache/nasdaq_premium_daily.parquet`。②评分改为**三因子截面等权 z 分**（52周RPS + 13周低波 + 距3年高点），**移除宽基 PE 分位**（避免红利/成长估值失真）；保留 Top2 各半仓、跌出前4换仓、**沪深300闸门（2026-12-24 起改为三级缓冲，见第 18 条）**；新增 **QDII 风控：纳指ETF 20日平均溢价 >12% 时暂停买入/调入**（`score["纳指ETF"]=NaN`，滞后1周无未来函数）。③近10年回测：**年化 +16.4%、夏普 1.43、最大回撤 −9.4%、卡玛 1.74**（原线上 +12.5%/1.23/−14.0%），rank IC 0.105（近2年 0.138），年换手 1.7 倍；当前纳指20日溢价 +17.37% 触发过滤，信号为「国债ETF + 红利低波」，沪深300 评分 −0.32 触发减半闸门 → **国债ETF 50%（511260.SH）+ 红利低波 25%（512890.SH）+ 短融ETF 25%（511360.SH）**，模拟盘已挂 2026-12-21 开盘单（卖出 513100.SH 换入 512890.SH）。④同步修复：`build_paper.py` 未成交挂单在目标权重变化时自动刷新且 note 显示完整权重；`build_strategy_monitor.py` 周频策略相关性改为按周五对齐、满 8 个周度收益才计算（修复此前 8 个日度点误报「预警」）；前端 `renderAlloc()` 分级闸门权重与后端完全对齐，保持原排版/字号/配色不变。⑤`update_tushare.py` 的 `PORTFOLIO_ETFS` 已加入 512890.SH / 159967.SZ / 159915.SZ / 512100.SH。

**大类资产引入风格指数可行性评估（2026-12-19，`src/exp_alloc_style_pool.py`，离线回测，未改线上 `build_alloc.py` 与网站）**：①单资产（近10年或上市起）：上证红利(510880) 年化 +7.0%/回撤 −22.0%，180价值(510030) +7.8%/−23.6%，红利低波(512890，2019起) +11.8%/**回撤仅 −12.9%**，创业板成长(159967，2019起) +14.6%/−60.3%，自由现金流(159201，2025-02起) 样本过短。②同一套 Top2+沪深300闸门规则下：**风格替换宽基方案（去掉中证2000/1000，加入上证红利、红利低波、180价值、创业板成长）年化 +17.50%、夏普 1.33、回撤 −10.8%**，显著优于线上 11 资产池（+14.30%/1.19/−15.3%）；2023 年 +8.3%（线上 +1.9%）、2026 年至 12 月 +34.3%（线上 +7.8%）。③完全剔除纳指的纯境内风格池年化 +13.0%~+13.7%（夏普 1.13~1.24），与线上池相当但损失海外科技弹性。④纳指 QDII 高溢价风险：513390 当前 20 日溢价 +16.5%，50% 仓位买入若溢价归零将额外拖累净值约 8.2pp（历史回测吃到了溢价扩张收益而未反映此风险）；后续若重构，建议采用「宽基+创业板成长进攻、红利低波/180价值防御（红利低波可豁免A股闸门）、纳指保留但加高溢价过滤（如溢价>10%暂停新买）」。另：全指食品ETF对比实测（2026-12-18）华夏 159151（规模1.66亿/日均620万/费率0.60%）综合优于广发 563850（0.95亿/日均250万）与南方 515840（0.25亿迷你基，费率0.20%），维持 159151 不换。**长历史风格指数替代宽基回测（2026-12-19，`src/exp_alloc_style_long.py`，缓存 `style_indices_daily.parquet`，未改线上）**：Tushare `index_daily` 有中证红利/红利低波(H30269)/国证成长(399372)/国证价值(399371)（2005起）、创成长(399296，2013起)、巨潮小盘(399316)、国证自由现金流(980081，2012起) 全历史；`index_dailybasic` 镜像仅返回 `pe/pe_ttm/pb`（无 `dv_ttm`，且仅中证红利有值，2014-08起）。近10年同一套 Top2+沪深300闸门下：**精简4风格替代宽基（红利低波+国证成长+创成长+巨潮小盘+黄金+国债+纳指+白银）年化 +16.10%、夏普 1.24、回撤 −10.3%、卡玛 1.56**，优于线上 11 资产池（+14.30%/1.19/−15.3%/0.93），且当前持仓同为国债+纳指；5风格全替代（加中证红利/国证价值）年化 +11.40% 但回撤仅 −9.8%。**红利豁免A股闸门实测无增益（反而略降），维持统一闸门即可**；风格池无 PE 分位仅靠 52周RPS+低波+距高点已有效，新维度体系非必需（若加估值，红利类宜用股息率−10Y国债利差替代PE分位）。

**新数据源与新因子检验结论（2026-12-18，`src/fetch_test_factors.py` / `src/eval_new_factors.py`，未接入策略）**：新 Tushare 镜像（`~/.ashare_env` 配置，`SLEEP=0.62s` ≤100次/分）实测支持全量 Pro 接口。对近一年（2025-11～2026-12，约 52 周）`limit_list_d`（涨停封单/炸板）与 `report_rc`（券商 EPS 预测/评级/研报覆盖度）做了周度 Rank IC 与对进攻动量正交后的增量 IC 检验：**均未达到接入门槛**——封单成交比 IC -0.038（增量 -0.012）、涨停家数占比 IC -0.053、开板次数增量 +0.035；EPS 上调广度 IC +0.021（增量 -0.007）、评级上调增量 +0.032、研报覆盖热度全样本 IC -0.107（且在不同市场状态符号相反，震荡市盈利上修有效、上行市覆盖扩张有效）。结论：现有价格/资金/拥挤框架已吸收这些信息，不硬加因子。新接口另有本地缺失的 `ths_member`/`dc_member`（题材成分）、`fund_portfolio`（公募持仓）、`etf_index`、`stk_surv`、`hsgt_top10` 等接口可用。

**未利用本地数据与新接口因子检验（2026-12-18，`src/eval_untapped_factors.py`，缓存 `cache/new_factors/untapped_{sector,index}_panel.parquet`，未改线上策略）**：对本地沉淀多年但未入模的 6 类明细数据做了周频无未来函数检验（2017～2026）：①**融资余额 20 日变化率 `marg_bal20`（个股 `ml_data/margin_detail` 聚合）最强**：指数 13 周时序 IC 沪深300 **−0.104**、中证500 **−0.129**、中证1000 **−0.096**（杠杆快速扩张=中期过热反向指标）；板块端 1 周/4 周 IC −0.029/−0.043、动量正交增量 IC **−0.040**，前后半段稳定。②**融资买入额/成交额 `marg_buy20`**：板块端 1 周/4 周 IC **−0.038/−0.053**、动量增量 IC **−0.035**（反向拥挤）；指数端方向随时长不稳定。③**北向持股 20 日变化 `hk_chg20`**：板块端 1 周/4 周 IC +0.031/+0.041、动量增量 +0.028，指数 4 周 IC +0.045/+0.066/+0.073，**但港交所 2024-08 起取消个股日度持股披露**（本地年行数 88 万→22 万），无法用于周频实盘（替代：`hsgt_top10` 每日十大成交股，接口已验证可用）。④**筹码获利比例 `winner`**：板块端 +0.030（趋势同向），指数 13 周 −0.085~−0.091（宽基高获利盘中期偏空），截面与时序方向相反，暂不接入。⑤**产业资本净减持 `insider20`、回购 `buyback60`、解禁 `unlock20`**：事件稀疏或 IC 不稳定，未达标。新接口实测：`block_trade`（大宗交易，2017 起）、`stk_surv`（机构调研，2022 起）、`fund_portfolio`（公募持仓，季频）、`dc_index`/`dc_daily`（东财概念行情/换手/涨跌家数）、`ths_daily`/`ths_member`、`hsgt_top10`/`ggt_top10` 均可用；`fund_share` 不支持仅按 `trade_date` 查询（需传 `ts_code`）。后续若接入，优先将 `marg_bal20` 作为挑战者（权重 ×0.5）纳入指数 CAP 维度与板块 POS 维度。

**换仓频率、细分 ETF 池与两层筛选研究（2026-12-18，`src/experiment_etf_pool.py`，未改线上页面）**：
1. **换仓机制（20 主题 2017–2026）**：固定周频（+27.17%/−30.3%）≈ 固定双周（+25.93%/−28.6%）> 固定 4 周（+16.72%）；**每日监控得分衰减/反超全部跑输固定周五调仓**（日度排名噪音引发频繁假切换）；若需「每周五评估但不固定周期」，最优为**四维投票 ≥3 项才换仓**（①排名跌出前3 ②得分周降>12分 ③20日相对强度转负 ④相对净值破50日均线），年化 +22.75%/−30.11%，年换仓仅 4.5 次；Top2/3/5 排名缓冲带会稀释龙头收益，不推荐。
2. **20 主题真实 ETF 回测（复权 `close/pre_close-1` 计分红）**：20 只高流动性行业 ETF 全部上市的纯 ETF 窗口（2023-11～2026-08）年化 **+42.93%**（同期主题指数 +43.79%）；近 5 年（2021-08～2026-08）ETF 年化 +29.15%（指数 +38.94%），差距主因煤炭 ETF（中证煤炭偏中小焦炭股 +29.6% vs 市值加权主题含神华/陕煤 +55.9%）与计算机 ETF（不含光模块）。
3. **细分 ETF 池（39 赛道、237 只 ETF，上市≥120日且20日日均额≥0.5亿）**：合格细分 ETF 从 2018 年 1 只、2020 年 20 只、2022 年 68 只增至 2026 年 177 只。**但纯细分池动量直接回测大幅跑输宽主题**（固定双周仅 +3.36%/−51.0%），因题材 ETF 20 日短动量易被消息脉冲劫持（2024-03 追光模块、2024-10 卖证券追芯片、2024-12 追游戏），加长上市期/过热过滤后最好变体也仅 +18.27%/−44.6%。
4. **最优两层模型（主线定方向 + 细分选工具）**：**先用 20 大主题进攻分选出第 1 名主线，再在该主线内部选得分最高的细分 ETF，双周五调仓**——2022-01～2026-08 年化 **+42.14%**、回撤 **−30.46%**、夏普 **1.19**、卡玛 **1.38**、年换仓 9.9 次，逐年全正（22 +18.6% / 23 +20.0% / 24 +36.2% / 25 +42.5% / 26 至 8 月 +84.9%，最新主线半导体电子→半导体设备 588170）。注意样本仅 4.7 年且含 20cm 科创 ETF 高波动。
5. **数据坑**：`index_daily.csv` 沪深300 在 2005 基日前有 `0.0` 占位，全序列算收益率前须先 `px = px[px > 0]`，否则 `pct_change` 产生 `inf` 污染全历史。
6. **个股 Top5 下沉实验（2026-12-18，`src/experiment_stock_top5.py`，未改页面）**：以板块两层模型第 1 名主线为闸门，过滤上市≥120日、非停牌、20日日均额≥0.5亿、非北交所个股，股票成本单边千1（来回千2，含印花税+滑点）。**①细分60/40→市值龙头3+2只等权（各20%）最优**：2017–2026 年化 **+23.88%**、回撤 **−29.61%**、夏普 **0.89**、卡玛 0.81、年换手 12.5 倍（前段 +22.64%/0.86，后段 +25.20%/0.91；当前持仓：贵州茅台/五粮液/山西汾酒/伊利股份/海天味业 各20%）。②主线内纯市值 Top5 等权 +18.81%/−42.9%；③**主线内或细分内追个股动量 Top5 严重亏损（−6.5%~−9.9%/回撤 −72%~−81%）**——小盘游资股脉冲后 A 字杀；④在大市值池内再筛动量或推迟到下周一开盘买入均显著拖累收益（强势股周一高开）。个股版收益低于板块混合指数版（+32.07%/夏普 1.09），主因是错过中盘领涨股与单股事件风险。
6. **全周期两层模型（2026-12-18，`src/experiment_two_stage.py`，缓存 `cache/sub_industry_mv_daily.parquet`）**：ETF 上市满120日且20日日均额≥0.5亿前用 `panel_csi_all_full.parquet` 构建的**市值加权细分行业指数**（`ret_mv = Σ(r_i×mv_i)/Σmv_i`），上市后用真实 ETF 复权收益，链式拼接相对净值。2017-01～2026-12 全周期：**两层·周频·主线内细分 Top2（60%/40%）年化 +30.77%、最大回撤 −27.80%、夏普 1.05、卡玛 1.11**（优于纯20主题双周 +25.93%/−28.57%/0.90/0.91）；前段 2017–2021 年化 +30.72%/夏普 1.06，后段 2022 至今 +30.90%/夏普 1.05，跨周期稳定。注意：本地 `alt_etf_daily.csv` 停在 2026-08-28，此后自动回退细分行业指数（最新 12-17 主线食品饮料→白酒60%+食品饮料40%）。待用户确认是否替换 `#sector` 页面策略。
7. **「每日新特征 + 逐步滚动调仓」检验（2026-12-19，`src/exp_sector_rolling.py`，未改线上）**：针对用户提出的头部量化日频滚动模式，在同花顺两层细分口径下对比：V0 固定周五调仓（年化 +30.30%/夏普 1.04/回撤 −31.21%/年换手 14.1 倍）vs V1 5仓错峰每日调1/5（+19.06%/0.72/−38.65%）、V2 每日向目标靠拢1/3（+18.89%/0.68/−44.53%/年换手 46.9 倍，单边千一成本下仅 +13.41%）、V3 每日新特征+反超6分阈值分3天调仓（+13.16%/0.54）、V4 纯短周期日频特征（−1.50%/0.12/年换手 66 倍）。结论：**日频滚动全面跑输固定周五调仓**，因 A 股行业主线由 3–12 个月产业周期驱动，日度排名噪音与 A 字反转严重，2 只 ETF 拆仓只会产生旧仓拖累与成本放大；头部量化的日频调仓依赖个股高频 Alpha + 股指对冲 + 算法执行，不适用于不对冲的行业主题多头。保留每日收盘更新数据与观察池监控，周五统一调仓。
8. **模拟盘说明精简 + 个股量化选股路线评估（2026-12-19）**：①按用户要求删除 `build_paper.py` 中 `method` 从「可交易标的：」起的全部冗长文字。②评估用户文档 `~/Desktop/金融工具及教学/量化研究/量化策略复现/ai_quant_stock_selection_frontier_2026.md`（结论：高价值，推荐路线为 Ridge/LightGBM/StockMixer 强基线 + Alpha158/基本面 → MASTER 横截面关系模型 → 中文文本经济变量（RIE/FinBERT）→ AlphaGen/RD-Agent 沙盒挖因子 → 隔离测试与因子归因；A股应做多 CSI300/500/1000 多头指数增强、5~20日横截面排序、持仓30~50只分散，而非单主线Top5集中持股或LLM直接荐股）。③**本地数据审计关键缺口**：`panel_csi_all_full.parquet` 共 5,126 只股票，但最后交易日早于 2026-06 的股票为 **0 只**（缺少已退市股，存在幸存者偏差），而 `stock_basic_all.csv` 有 5,930 只（含保留的退市行）；正式回测前必须先用 Tushare `daily` 补齐退市股历史行情，并用 `suspend_d` / `alt_stk_limit_tushare.csv` 处理停牌与涨跌停不可成交。已有优势：`fina_indicator_tushare_full.csv` 含 `ann_date`（可做 point-in-time 基本面），另有全A量价估值面板、个股大单资金流、个股两融明细、历史指数权重与新闻/研报文本。④**退市股补数已完成并合并主面板（2026-12-19，`src/fetch_delisted_stocks.py`）**：采用「4 线程并发 + 全局限速 0.64s（≤94次/分）」按 `ts_code` 抓取 804 只缺失股票 2015-12 以来的 `daily`/`daily_basic`/`adj_factor`（断点分片存 `cache/delisted_shards/`），成功补回 **712 只**（其余 92 只于 2015-12 前已退市或无交易），合成 `cache/delisted_panel.parquet`（108 万行）并原子合并进 `panel_csi_all_full.parquet`（合并前自动备份）：主面板现为 **5,838 只 / 1,150.8 万行（2015-12-01 ~ 2026-12-18）**，其中 2026-06 前已退市股票从 0 只增至 **237 只**，幸存者偏差缺口已补齐；`update_tushare.build_panel()` 已改为重建主面板时自动合并 `delisted_panel.parquet`，防止每日更新再次丢失退市股。用户约束：后续个股策略持仓上限 **10 只**、低频调仓（周频/月频）。⑤**个股选股基线 V1（2026-12-19，`src/build_stock_baseline.py`，离线评估未改网站）**：股票池剔除北交所/上市<120日/当日ST退（按 `namechange` 历史区间）/停牌/股价<2元，20日日均额≥5000万；24 个量价/估值/换手/大单资金流因子截面分位标准化，预测未来 10 日开盘到开盘超额收益；2020–2026 按年 walk-forward（purge 20 天），周五信号下周一开盘成交、Top10 等权 + Top20 缓冲、单边千一成本、精确逐日净值（注意 pandas 日收益序列须 `sort_index()` 不可 `sort_values()`，否则按收益大小复利导致回撤失真）。**结果**：Ridge 年化 **+15.40%**、夏普 0.68、回撤 −40.9%、RankIC **0.0860**（ICIR 0.57）、年换手 19.9 倍（2020 +49.6% / 2021 +33.2% / 2022 −11.3% / 2023 +4.1% / 2024 +5.7% / 2025 +30.2% / 2026 +2.9%）；LightGBM RankIC 0.0840（ICIR 0.68）但年化 **−2.66%**、回撤 −54.8%——复杂树模型偏向高波小盘彩票股，成本与风格反转侵蚀超额，验证前沿文档「先赢过线性基线再加复杂度」的纪律。预测缓存 `cache/stock_baseline_preds.parquet`，结果 `cache/stock_baseline_results.json`。待改进：叠加风格/大盘择时闸门降回撤、控制市值与换手暴露、或结合板块主线过滤。
10. **重点产业拆解图原型（2026-12-20，真实产品图版，独立预览页，未改正式网站）**：用户否决了点阵简笔画方案（`build_sector_atlas.py` / `sector-atlas.js` 已弃用），要求用真实图片。现版 `web/sector_atlas_proto.html` 以纯白底/透明底真实产品图合成爆炸拆解底图 `web/assets/atlas/auto_atlas.png`（1440×1120：上层整车、中层动力电池+八合一电驱、右侧激光雷达与超充桩、左下电动摩托车，带柔和椭圆投影与装配虚线），用 PIL + scipy 边缘连通泛洪抠纯白底（勿用带渐变/暗角的影棚图或带暗水印的图库图）。页面用相对图片容器的百分比锚点定位红点（注意：图片内部元素坐标勿加 `imgBox` 相对 `stage` 的 `ox/oy` 偏移），复用首页 `.map-pin` 胶囊标签与 `#8B9BB8` 微圆角 SVG 引线，标注汽车全部 4 个细分行业（整车→车顶、配件→电池右缘、服务→超充桩、摩托车→摩托车）的真实 YTD、得分、市值占比与龙头股，下方 4 张卡片双向高亮。待用户确认后接入 `#a-share/sector` 并扩展至食品饮料等其余重点配置板块。
9. **用户可见文案规范（2026-12-19，全站已清理）**：网站界面与生成报告（含 `report_weekly*.html`、`report_intro.html`、`pullback_stats.js`、`ptl.js`、`corr.js`、`pattern_scenarios.js`、板块观察与主线观察池）**不得出现本地路径/脚本名（桌面、应用数据、src/*.py）、第三方券商/数据商/媒体机构名称（同花顺、申万、东财、华泰、Tushare、FRED、华尔街见闻等）及重复的「截至时间」**；全站仅保留顶部导航右上角 `.nav-asof` 一个「数据截至」。回测区间（`S.start ~ S.end`）与政策主体（如央行、工信部）不属于数据商/时间戳，可正常保留。公众号版 `build_mp_report.py` 的 `asof` 改从 `home.js` 读取。
11. **每日更新排障记录（2026-12-21）**：全量更新（`update_tushare.py all` + `run.py`）已跑通，全站数据截至 2026-12-18，桌面「量化策略」已同步。修复三处：① `build_sector_weekly.py` 中 `pe_pct=None` 写入 DataFrame 后变为浮点 `NaN`，`round(NaN)` 报 `ValueError`，已改用 `pd.notna()`；② `build_sector_strat.py` 的 `build_sub_index()` 原先缓存存在即直接返回、不随每日行情更新，导致板块策略日期滞后一天，已改为按缓存最大日期向前多读 15 天做增量合并；③ `build_catalyst_pool.py` 因行情主题表含「其他」而 `heat7` 仅含 20 大主题导致 `KeyError: '其他'`，已过滤非 `THEMES` 主题并改用 `.get()`。注意：Tushare 镜像源 `fund_daily`/`fut_mapping`/`index_dailybasic` 偶有「本次请求意外失败」，重试机制可恢复；板块模拟盘东财补价接口偶发断连时会自动回退本地 Tushare 收盘价。另外 `sector_strat` 回测年化由 +31.2% 变为 +29.0%、回撤 -33.6%，原因是 `alt_etf_daily.csv` 补齐 2026-09~12 真实 ETF 行情后，两层策略后段由细分行业指数代理切换为真实 ETF 计价（含跟踪误差/折溢价），口径更真实。④**指数策略闸门与标普500候补离线实验（2026-12-21，`src/exp_alloc_gate.py`，线上维持现状未改规则）**：`build_indexsix.py` 新增导出全指数历史快频分 `cache/fast_all_indices.parquet`；补拉 513500.SH 历史净值/行情至 `cache/sp500_premium_daily.parquet` 与 `sp500_daily.parquet`。近10年回测（双边万五）：无闸门 年化16.0%/夏普1.16/回撤-13.9%；纯30/52周均线闸门（无六维）15.1%/1.16/-13.6%（几乎无风控增量）；**沪深300六维单闸门（现状）17.2%/1.48/-8.5%**（证明六维有显著非价格风控价值）；沪深300+创业板+中证1000均值复合闸门 17.0%/1.41/-9.2%（略逊，因中证1000 IC仅0.024稀释信号）；沪深300硬闸门(≥0满仓/<0空仓) 17.2%/1.63/-8.2%（备选优化，未改）；**单闸门+标普500候补(8%溢价上限) 17.3%/1.40/-9.5%/最长水下114周**（近10年纳指>12%仅23周，其中标普≤8%仅15周且全在2020年3~11月，当前513500 20日溢价+11.01%同样触发过滤；替换后回撤与水下期变差，**结论：不引入标普500候补，保留沪深300单闸门；用户已拍板改为硬闸门（≥0满仓/<0空仓），线上回测 年化+17.0%/夏普1.60/回撤-8.2%，当前沪深300 -0.39 触发空仓，12-21 挂单 国债50%+短融50%**）。⑤**风格指数矩阵评估（2026-12-21）**：本地 `cache/style_indices_daily.parquet` 已有 8 个风格长历史（中证红利/国证价值/国证成长/巨潮小盘 2005 起、红利低波 2005-12 起、质量成长 2007 起、自由现金流 2012 起、创成长 2013 起）。近5年相关性：红利/价值/现金流彼此 0.86~0.93（高冗余），创成长/国证成长/巨潮小盘 0.81~0.86（高冗余），而红利低波 vs 创成长仅 0.11（真互补）；现有 4 风格（红利低波/创成长/创业板指/中证1000）已覆盖价值与成长/小盘两极，扩充中证风格指数需防高相关堆砌。
12. **策略未来函数与过拟合系统审计（2026-12-23，离线审计未改线上规则，脚本 `src/audit_future_fn.py` / `audit_overfit.py` / `audit_sector_overfit.py` / `audit_option_only.py`）**：①**实锤未来函数（六维标签重叠）**：`build_indexsix.py` 的 `state_weights()` 在时点 k 取 `fwd.iloc[:k]`（`fwd` 为未来 4 周收益），未剔除 `k-4~k-1` 的重叠样本，导致全量回测出的历史六维分 ≠ 实盘当时分数（实盘末尾 fwd 为 NaN 会自动 dropna，回测则被填入真实未来收益）。扰动实验证明：仅改 T 之后价格，8 个重估点有 7 个改变 T 当周分数。加 `purge=4` 后沪深300 单指数规则年化从 10.0% 降至 6.2%（IC13 0.413→0.381），14 周闸门正负号不一致；指数策略硬闸门换 purge=4 六维后年化 16.8%→15.7%、夏普 1.58→1.43。另 `build_indexsix.py` 的 `to_weekly` 对 FRED 海外数据未 shift(1)（`build_factor_panel.py` 的 `wk_last` 有 lag1）。②**指数策略**：三因子与纳指溢价信号无未来函数；过拟合中等（成本极不敏感、剔除最佳年 2020 后年化仍 13.7%，但 BUFFER 缓冲档呈尖峰 3→19.7%/4→16.8%/5→11.0%）。③**板块策略**：无信号未来函数；120/20 窗口与 80/20 权重呈尖峰（90/20 年化降至 18.7%），剔除最佳年 2020（+106.5%）后年化 30.3%→23.4%，但前后段稳定（29.0% vs 31.6%）。④**CTA**：无未来函数，抗过拟合最强（通道 ×0.8~1.2 夏普 1.70~1.93 高原，分阶段稳定）；但回测每日固定加 `0.015/244` 利息（虚增年化约 1.9%）、未计主力换月移仓成本、回测 close-to-close 与模拟盘开盘成交口径不一致。⑤**期权**：无信号未来函数；按次日结算价成交+万2滑点偏乐观（加单边 5% 冲击后累计收益 92%→74%、夏普 1.24→1.03）；参数源自大规模网格寻优且阈值敏感（rebound r5=-0.05 时 2025 以来样本外仅赚 4,368 元 vs r5=-0.06 赚 12.2 万）；2025 以来 lottery 子策略仅赚 2,760 元。⑥**回测 vs 模拟盘执行时点**：指数/板块/CTA 回测均含信号日后首个交易日隔夜跳空收益（按信号日收盘成交），模拟盘为次日开盘成交；精确日度模拟显示对年化影响约 0.5~0.8pct，非主要收益来源。待用户确认是否执行修复（P0 修六维 purge 与海外 T+1 并重跑依赖链）。
13. **审计修复正式上线（2026-12-23，P0+P1+P2 全量执行并重算，桌面「量化策略」已同步）**：①**P0 六维去未来函数**：`build_indexsix.py` 的 `state_weights` 增加 `horizon=4` 剔除重叠未实现标签（时点 k 只用 i ≤ k−4 样本，`iloc[lo:hi]` 其中 `hi = k-horizon+1`）；FRED 海外数据在 `to_weekly` 前 `.shift(1)` 做时区 T+1。修复后沪深300 六维 IC13 约 0.38（原虚高 0.41），硬闸门最新信号不变（仍 <0 关闭 A 股权益）。②**指数策略回测（`build_alloc.py`）**：改为「信号周五收盘生成、下周一开盘价成交」，新增 `build_open_weekly_returns` 用复权净值×(open/close) 计算隔夜跳空与日内收益（**严禁直接用未复权 open/close 相除，否则 ETF 拆分如 513100 一拆五会出 -80% 假收益**），ETF 未上市期回退指数周收益；硬闸门组合同样按目标权重表过开盘执行。修复后近10年：**无闸门 年化+15.6%/夏普1.10/回撤-13.6%；硬闸门 年化+14.9%/夏普1.34/回撤-9.8%**（替代旧文 +16.4%/+17.0%、夏普 1.60 等含水分数字）。③**板块策略（`build_sector_strat.py`）**：主回测改为周五信号、下周一开盘调仓（旧仓吃隔夜跳空、新仓吃日内收益），method 与注释同步；回测年化约 +29.3%、夏普 1.02、回撤 −33.3%。④**CTA（`build_cta.py`）**：保留「周定方向、日频调敞口」；`exposure`（含 sec_scale/scale_cap/vol_scale）作为唯一目标敞口矩阵，回测在 T 日开盘执行已 shift(1) 的 `exposure[T]`（勿再额外滞后一天）；去掉每日固定 `+0.015/244` 利息；补主力换月移仓成本（`map_*.parquet` 切换日按敞口计 COST）；模拟盘挂单 `weights_now` 改用同一 `exposure`（原漏乘 sec_scale/scale_cap）并补扣换手成本。修正后回测 **年化 +23.93%/夏普 1.51/回撤 −14.8%**（替代旧 30.48%/1.88/−10.8%）。⑤**期权（`build_option.py`）**：滑点常量 `SLIP=0.025`（单边权利金 2.5% 盘口冲击），成本 2 元/张 + SLIP；回测组合累计 +81.9%（年化 14.6%、夏普 1.12、回撤 −17.0%、去9·24 净赚 25.7 万）。注意：周中（非周五）更新时 `sixdim/alloc` 的 `asof` 为本周五标签，`paper.js` 挂单的 `signal_date` 会显示本周五日期，周五收盘自动刷新为真实周五信号。
14. **「基于板块得分的个股 2~5 天调仓」离线证伪（2026-12-23，`src/exp_sector_stock_fast.py`，仅离线未改线上）**：用含退市股全 A 面板（剔北交所/ST/上市<120日/价格<2元/20日均额<5000万），Top3 强板块内选 ≤10 只个股、T 日收盘信号 T+1 开盘价成交（注意：区间收益须按不重叠日区间 `[ei+1, ei_next]` 拼接，否则重叠端点覆盖收益会导致 -95% 假回撤）。结果（2019–2026，单边千一）：**板块内追 20 日动量个股**在 2/3/5 天/周频调仓下年化全为负（-43%~-52%，零成本下亦 -32%/年），核心原因是 A 股个股 2~5 日尺度为强反转市场（20 日动量最高 Top10 多为连板妖股，次日开盘追高即接盘，极简验证其 5 天平均收益 -1.16%、年化约 -43.5%）；**强板块内回调低吸**（均线之上买 3 日跌幅最大）稍好但仍年化约 0% 或负、回撤 -45%~-60%。叠加年均 300~1100 笔换手，手动不可执行且成本年蚀 10%~22%。结论：**板块中期动量有效不等于板块内个股短炒有效，看好主线应直接用板块 ETF 配置而非替代为个股短炒**。另注：主面板 `panel_csi_all_full.parquet` 北交所(.BJ)股票存在部分分片 `adj_factor` 跳变为 1 的脏数据（如 920047.BJ 2026-08-31 复权价跳 -99.8%），非北交所股票前复权序列经核查干净连续；后续个股回测务必剔除 .BJ 或用 `pct_chg` 复权收益重建。
15. **两份研报精读与本地复现评估（2026-12-23，仅离线测试未改线上策略；脚本 `src/eval_style_rotation.py` / `src/eval_margin_residual.py`）**：①**浙商《融资数据的行业轮动应用》（2026-07）**：核心为「仅聚合近期涨幅较大个股的融资变化/流通市值 → 120日时序标准差 → 对近期涨跌幅横截面回归取残差（异常融资流入），方向负向反转」，多头用流通市值加权、空头用等权，叠加ETF资金流后多头超额20.8%（2020-2026.7），但年化双边换手达38~48倍、未披露具体交易成本与平滑超参。本地20大主题复现：异常融资残差方向确为负（周RankIC -0.026/月RankIC -0.027，ICIR约-0.9），但远弱于研报-0.07；残差最低Top5周频多头年化超额 **-1.2%**（未复现研报+10.9%）；将「残差分位>80~90%回避换次优」用于现有120/20动量主线排雷，年化从27.3%**降至23.2%**（夏普0.94→0.84），因主升浪主线常伴随融资持续加仓。结论：不宜作为交易信号或动量排雷过滤器，仅可作主线过热的辅助观察列。②**东吴《如何构建统一的风格轮动和行业配置框架？》（2026-11）**：四模块（成长景气25%+估值25%+趋势动量25%+微观结构25%）月度超额9.26%，但依赖Wind一致预期（本地`alt_report_rc_tushare.csv`仅2026-05后无长历史）；附录表20显示次日收盘+10bp成本后周度超额从8.42%降至4.58%（二级周度3.66%），估值/微观单模块扣费后超额≈0或负；风格调整后周度超额回撤从-11.3%扩大到-24.3%，ETF化后相对行业等权超额回撤达-26.7%~-33.7%。其风格信号（5宏观投票[较60月中位数]+中证800成长/价值126日动量）本地用真实社融存量同比（Tushare `sf_month` 已缓存 `cache/sf_month_raw.parquet`）、真实中证800成长/价值全收益指数（`cache/zz800_style.parquet`，代码H20355/H20356）严格按「月末+20天发布滞后」复现：年化超额 **-0.61%**（正超额8/13年，超额回撤-32.2%），完全不滞后也仅+2.86%（超额回撤-26.3%），**未复现研报+6.46%及连续14年正超额**（2021年超额实测-12.3% vs 研报+3.93%，宏观数据处理细节与正文简式不一致）。③**可借鉴的结构思想（未上线，待后续可选验证）**：东吴「风格方向 × 行业对(价值−成长)的252日滚动Beta暴露」映射式调整（`BASE + 0.8*S*E/(0.5+|E|)`）在方法论上解决了风格与行业不混池的统一问题，但其`S_t`宏观信号本身在我们数据上无效，若要测试可用自证有效的风格动量替代`S_t`并做小样本周频离线测试，切勿直接照搬。
16. **华创《趋势加速度升波模型》（2026-12）对指数策略的评估与离线复现（2026-12-23，未改线上）**：模型规则：EMA12/EMA26 趋势>1 且 趋势/EMA9(趋势)>1 且 多周期 ATR 动量(MOM)至少一个>0 做多，否则空仓；ATR 平滑周期与升波周期列表 p 正文未披露（关键参数不全）。脚本 `src/eval_trend_wave.py`（沪深300/中证500 OHLC 已缓存 `cache/index_ohlc_000300.parquet` / `_000905.parquet`）与 `src/eval_wave_in_alloc.py`。①单指数表现：合理参数（ATR 14/20、p=(5,10,20)等）下沪深300 全周期（2005~2026.11，收盘成交万三）年化 10%~12.5%、回撤 -13%~-16%，控回撤有效但 alpha 严重前重后轻——**近10年（2017起）年化仅3%~5%，近5年（2021起）年化仅1.66%（夏普0.23）基本失效**，与研报净值图2021后横盘一致；多头平均持有4.5天属超短脉冲择时。②放入指数策略跨资产 Top2（同一脚本日度份额法、次日开盘成交、单边万五）对比：A 现状六维周频硬闸门 **年化19.2%/夏普1.57** 最优；B 仅升波日频信号 13.8%/1.14；C 六维与升波双确认(AND) 15.9%/1.41（漏掉缩量慢牛段）；D 并联(OR) 17.0%/1.31（放入假突破噪音）。结论：**不适合用于指数策略的择时闸门或叠加条件**，现有六维周频硬闸门明显更优（时间尺度匹配）。
17. **华源证券《叙事经济学：寻找A股投资解析解》（2026-10-20）量化选股评估（2026-12-23，离线未改线上）**：原文 PDF 在 `~/Desktop/资产数据/股票-指数周期/`，项目已有笔记 `notes/01_叙事经济学.md` 与全文 `raw_pdf/...txt`。核心主张：超额收益只发生在「天花板 m 上修或折现率 r 下修的瞬间」（叙事重估），业绩兑现期个股与沪深300 走势重合无超额；折现率 >10% 安全、<8% 撤离；涨幅取决于原有叙事起点低。作者自承：未定义「重合度」量化口径、多数行业算不出天花板 m、缺事前热度指标、信号为低频定性政策/产业事件。本地将其可编程思想转为 4 类个股价格代理规则（`src/exp_narrative_stock.py`，2019~2026，≤10只、周频、次日开盘成交、单边千一，非北交所/ST，剔除上市<120日/<2元/均额<5000万；已核查非北交所 OHLC 前复权连续无假跳空）：叙事偏离稳定性年化 -9.8%（回撤-72.7%）、低起点新叙事年化 -14.1%（回撤-80.7%）、反泡沫相对强度年化 -21.1%、低协方差低波年化 -12.0%，加大盘20线闸门后年化仍全负（-5.6%~-18.3%）；纯20日动量追高年化 -57%。结论：**不宜单独基于价格形态搭建「叙事经济学」自动个股选股策略**（价格超额高≠产业叙事重估，妖股博弈污染严重，且原文低频定性信号不适合短调仓）；文章的「叙事兑现后与大盘重合进入垃圾时间」与「避免泡沫折现率」更适合作为板块主策略的周期认知/辅助过滤研究（先离线测，未改线上）。
18. **指数策略（大类资产轮动）三级缓冲闸门上线（2026-12-24，替代硬开关）**：`build_alloc.py` 新增 `GATE_FULL_TH=0.0`、`GATE_HALF_TH=-0.4`、`GATE_HALF_MULT=0.5`，仅作用于 `EQ` 四个 A 股风格（红利低波/创成长/创业板指/中证1000）：F≥0 → ×1.0，−0.4≤F<0 → ×0.5，F<−0.4 → ×0 清仓转短融；黄金/国债/纳指/白银不乘此闸门，未配权益余仓进短融。回测（周一开盘成交、万五）：**本策略 年化 +16.0% / 回撤 −10.2% / 夏普 1.33 / 最长水下 74 周**，满仓轮动 +15.6% / −13.6% / 1.10（原硬开关为 14.9% / −9.8% / 1.34）。`alloc.js` 新增 `signal`（最近已完成周五的 `date/picks/f_score/gate_mult`，用 15:05 cutoff 判断避免周中把本周五未完成信号当正式信号），`build_paper.py` 与 `app.js` 的模型目标权重、`av-signal`（显示信号日+F+闸门档位）、权重条（按名称合并短融、权重和恒为 100%）全部改读它。前端表头/图例统一为「本策略」，持仓色条支持半仓浅蓝格（`#A9B8D0`），`index.html` 的 `#hero-doc` 周度评分说明已同步三级缓冲口径。
19. **开源证券《成长价值轮动的全景式框架》（2026-08-22）对板块策略评估（2026-12-24，仅离线未改线上，脚本 `src/eval_ky_gv_style.py`）**：原报告 9 子信号中本地缺 4 项精确数据（超大单占比差、成长/价值相对融资买盘比、股息率 dv_ttm、PIT 净利润增速差），可近似复现 5 项（20日价格动量、成长/价值主题成交额占比变化代理、PPI-CPI 60月分位、FAI 6月平滑同比方向、M1-M2 60月分位）；宏观统一月末+20 自然日发布滞后，信号周五收盘生成、下一交易日起持有并扣双边万五。①国证成长(399372) vs 国证价值(399371) 2010–2026 二选一轮动：扣费后年化超额 价格动量 +2.06%、成交额代理 −2.98%、PPI-CPI +1.27%（仅 7 次切换、胜率 71.4%、次均 583 天，唯一正的超慢变量）、FAI −1.57%、M1-M2 −0.79%；等权 5 信号综合超额 **−1.98%**（超额回撤 −37%），120 周 6%~16% 约束动态赋权超额 **−2.80%**（比等权更差）。②报告头号「创业板+科创50 vs 红利低波」组合（2021.1–2026.7，基准 50/50 年化仅 5.2%）：本地等权信号年化仅 +15.0%（扣费超额 +9.3%）、纯 20 日动量 +22.1%（超额 +16.1%），远低于报告 +45.4%/+33.9%（原报告周五收盘信号按周五收盘价成交、未扣费、部分用价格指数漏股息、两端波动率极不对称且样本仅 5.5 年）。③映射到现有板块策略：以 252 日滚动 Beta 暴露将风格信号 `S` 按 `score + K·S·E/(0.5+|E|)` 倾斜第一层主题分（基线精确复现 34.65% / −21.81%）：等权 5 信号 K=5/10/15 年化降至 28.13%/27.62%/26.01%，纯 20 日风格动量降至 33.48%/30.92%/28.31%，全部跑输基线。结论：**并入板块策略无增量（与此前东吴宏观风格信号、浙商异常融资残差复现失败一致）**；现有 120/20 截面动量本身已内嵌风格选择。唯一可留作未来观察页背景展示的是 PPI-CPI 剪刀差分位（慢周期、非交易信号）；超大单因子原报告单因子超额 6.18%/IR 0.94 为最佳，但本地无分级超大单历史，未能验证其原版组合全貌。
20. **华安证券《成长因子的“节气表”：日历效应与动态增强》（2026-12-10）评估（2026-12-24，仅离线未改线上，脚本 `src/eval_huaan_calendar.py`）**：该报告本质是**个股截面基本面选股因子**（Growth=单季归母/扣非/营业利润同比+预告快报，行业+市值中性化取 Top10% 个股月度调仓），利润基数得分=GY(累计归母同比)+LV(TTM 归母对前三年均值中点增长率) 取负，固定日历 LHN 为 2/9/11 月 `Growth_L`（+低基数）、1/6 月 `Growth_H`（−低基数）、其余月中性 `Growth_N`（Growth 对低基数回归残差）；报告自承 LHN 固定月份来自全样本观察（有样本内后见之明），滚动版（每年初用过去 6 年同月增量选方向，2019~2026.10 样本外）扣费后多头超额 11.52%，t≥1 门槛版扣费后 11.58%（月均换手 42%~52%，买卖各 10bp）。宽基指增部分也是**全市场选股增强组合**（80% 成分权重约束、月末调仓、双边 20bp），不是指数择时。本地无归母净利绝对额/扣非净利序列表（`fina_indicator_tushare_full.csv` 仅 2018 起且只有 or_yoy/op_yoy），未能 1:1 复现个股因子；改测可迁移日历假设：①风格指数 2013–2026 月均超额（成长−对照）：仅 **6 月**在风格层面也显著强（国证成长−国证价值 +2.70%/月 t=2.14，2020后 +5.16% 6/7 年正；创成长−红利低波 +7.57%/月 t=2.80，2020后 +12.92% 7/7 年正），11 月偏弱（创成长−红利低波 2020后 −2.58%/月），但 **1 月/2 月/9 月方向不一致**（1月国证成长−价值 −0.88%，2月创成长−红利 +2.61%，9月 +1.16%）——个股利润基数效应 ≠ 风格指数日历。把 LHN 直接映射为「2/9/11 持红利低波、1/6 持创成长、其余 50/50」（次日生效扣万五）年化仅 **3.16%**（回撤 −35.9%），低于 50/50 持有（3.52%）与 20 日风格动量（15.83%）。②叠加到线上指数策略（精确复现基线 16.0%/−10.2%/夏普 1.33）：对创成长/创业板指在 2/9/11 月减 K、1/6 月加 K（K=0.25/0.5 z 分），年化降至 12.5%/11.6%、夏普降至 1.04/0.95；仅 2/9/11 减分也降至 13.0%/12.6%。③叠加到线上板块策略（精确复现基线 34.65%/−21.81%/夏普 1.39）：对 3 个核心成长主题或泛成长 6 主题做 ±3/±6 分倾斜，年化全部降至 33.59%~34.21%，回撤反而扩大到 −23.41%~−23.49%，夏普 1.35~1.38。结论：**对指数策略与板块策略均无帮助、维持现状**（报告全程行业+市值中性化，alpha 设计为行业内部个股分化，跨行业被对冲）。若未来重启个股策略，此篇机制与样本外设计优于前几篇（财报披露节奏+利润基数，滚动/t≥1 版本可参考），但需补拉 `income` 归母/扣非净利绝对额（按 ann_date 入库）等全历史 PIT 数据，且其 Top10%（数百只等权）组合与 10 只集中持仓不匹配，不能直接照搬超额。
21. **浙商证券（陈奥林/徐忠亚）《贝塔配置：风格行业轮动体系化方案》(2026-03-09) 与《量化轮动：锁定高胜率交易池》(2025-09-15) 评估（2026-12-25，仅离线未改线上，脚本 `src/eval_zs_beta_pool.py`）**：两份均为框架宣传短文，**未披露任何具体因子公式与权重、调仓频率、交易成本与换手率**（贝塔配置第 2.1 节直接引用未提供的《权益指数配置方案：风险控制视角》黑箱信号；量化轮动列了基本面/分析师/量价/高频共 300+ 因子数量表与 16 子策略名称，称向上聚合个股信号+锚定中证全指约束行业/风格偏离，但未给筛选和权重规则）。原文亮点数据：贝塔配置 TOP10 等权组合 2020–2025 年化超额 31.48%（超额波动 12.88%、超额回撤 17.97%、超额卡玛 1.75）、稳健组合超额 24.58%（超额回撤 7.81%、超额卡玛 3.15）——**均为相对中证全指的超额口径、理论指数组合（非 ETF 实盘收益），不是绝对收益/绝对回撤**；且其自身表 1 显示行业 R² 28.0%、风格 26.4%、合并仅 32.9%（风格边际解释力仅 +4.9pp）。量化轮动仅有 2025.1–8 共 8 个月样本外（绝对 +32%、超额 11.5%、超额回撤 2%），其第 4 章实测承认**纯 ETF 组合整体跑输目标指数组合**（因许多细指数无 ETF），需引入主动基金拟合（带来风格漂移与不可周频开盘执行问题）。本地离线测试：①行业切大小盘（109 个行业）后半边篮子持股中位数仅 **7.9/8.9 只**，57.4%/53.7% 的行业半边持股 <10 只（退化成小股票篮，失去指数分散特质风险的意义）；交叉扩充后池内平均两两相关未降反微升（0.451→0.466），同一透明 120/20 动量满仓轮动下 109 行业 Top10 年化 −1.41%，218 交叉池 Top10 降至 **−11.0%（回撤 −77.8%）**，同行业限选 1 个也 −11.05%（纯满仓无闸门池子对比，不与含国债闸门基线直接比）。②行业（20 主题）内部风格二次筛选（跨主题严格等权隔离行业配置、扣万五、次日持有）：**大小盘 20 日相对动量选强年化 7.06%**（对照主题内 50/50 混合 4.67%、原主题等权 4.22%，有约 +2.4pp/年微弱正超额，回撤 −34% 未改善；反转选弱 −2.24%）；股息高低动量无效（4.01%）。但「某行业的大盘组/小盘组」无对应 ETF 可买，无法落入 ETF 实盘。③当前线上板块策略改为多主线 TopM 等权分散（M 主线各配其前 2 赛道 60/40，F 三级闸门与国债余仓不动）：Top1 精确复现 **34.65% / −21.81%**，Top2 主线降至 **18.74%（回撤 −24.79%）**，Top3 降至 **16.69%（回撤 −27.38%）**——多主线分散同时砍半收益并放大回撤。结论：**两份对指数策略与板块策略均无落地增量，维持现状**；若未来做个股/自定义篮子策略，「主题/行业内部 20 日大小盘相对强弱」可作为一个弱辅助因子再单独检验。
22. **东吴金工（高子剑团队）“技术分析拥抱选股因子”6 篇系列评估（2026-12-25，仅离线未改线上，脚本 `src/eval_dw_tech_factors.py`）**：包含系列二 UBL（蜡烛上_std+威廉下_mean）、系列四 UTD（分钟量日内波动跨日变异系数）、系列十五 CTR（次日隔夜聪明钱切日内换手；原版含下月首日竞价「次日未来信息」，补丁为 JumpCTR）、系列十六 CPV 分时版（`PV_corr_std_1430` 最后 30 分钟价量相关 std，均值版 PV_corr_avg 2020 后样本外失效）、系列十七 KPLUS（`PLUS - NRet = (2C-H-L-O+C昨)/C昨`，20 日均值市值中性化）、2026年10月更新（STR/TPS/SPS/RPV/GTR/Turbo/UTD 等 13 因子样本外跟踪）。**本地数据限制**：有全 A 日频 OHLC+换手率（`panel_csi_all_full.parquet` 2015-12 起），无长历史分钟量与单独开盘集合竞价换手率 → UTD、CPV分时、mom_1430_smart、RCP、原版 CTR 不可精确复现；本地精确/近似复现了 UBL、KPLUS、PLUS20、DRet20、STR、GTR、STR_Turbo、TPS（非负化用减最小值归一近似）、RPV（用全天换手近似日内换手）。回测口径：月末信号、次月首日开盘成交（O.ffill 估值停牌），剔北交/当前名称 ST/上市<60 日，对数市值一元中性化；成本按单边千 1.5（双边千 3）扣费。**核心发现**：①多空与 RankIC 量级可信（STR 本地毛多空 30.3%/RankIC -10.27% vs 报告 35.24%/-11.1%；KPLUS 本地毛多空 23.5% vs 报告 25.87%；GTR 11.4% vs 11.84%；RPV 13.7% vs 15.2%），但**收益主要来自空头端**：报告 KPLUS 表 7 多头超额仅 3.28%（空头 21.97%），CTR 表 11 多头 7.49%（空头 30.92%），UBL 表 7 多头 7.81% 但超额回撤 28.88%。②**本地纯多头扣费后全段（2016–2026）大多归零/转负**：TPS +5.86%（唯一全段和近段都正：近段 +4.83%，月单边换手最低 0.46，RankIC -10.31%，但与 Turn20 相关 0.96）、STR +4.38%（近段 2024+ 扣费 **-2.28%** 已衰减）、STR_Turbo +2.93%（近段 -2.26%）、Turn20 +3.26%（近段 -3.06%）；而 KPLUS 扣费 **-0.30%**（毛 2.73%，近段扣费 +8.69%）、PLUS20 -0.33%（近段 +9.28%）、UBL **-0.78%**（月换手 0.93 最高）、RPV -0.58%、GTR -1.25%、`KPLUS_deRet20`（正交 Ret20）纯多头毛 **-0.25%**/扣费 **-3.18%**（多空仍有 15.8%/IR 1.77，但与 KPLUS 截面相关 0.89，正交增量全在非多头端）。③**Top10 只集中持仓完全兑现不了**：全段 UBL Top10 年化 7.9%（回撤 -43.1%）、KPLUS Top10 年化 10.1%（回撤 -52.9%）、KPLUS_deRet20 Top10 年化 -12.5%（回撤 -81.9%）；近段 PLUS20 Top10 年化 65.8% 而 KPLUS Top10 仅 16.9%（相关 0.89 但收益差 4 倍，运气主导）。④**截面相关矩阵仅 3 簇**：换手率水平簇 TPS/Turn20/STR（两两 0.90~0.96）、影线反转簇 KPLUS/PLUS20/DRet20（0.74~0.89）、独立弱簇 UBL/GTR。⑤10 月更新揭示真实样本外状态：2026 上半年多数价量因子大幅回撤下半年才收复；10 月大跌时所有因子多头组仍亏 -8.3%~-12.2%，多空正收益全靠空头组跌更多；吹捧的「几乎从未回撤」GTR 全样本多空年化仅 11.84%、10 月 RankIC -0.029 近零。⑥**板块迁移实测全败**：20 主题截面周频 RankIC 极弱且 KPLUS 方向与个股相反（反向因子 RankIC -0.031），板块策略（基线精确复现 34.65%/-21.81%）掺入第一层主题得分：KPLUS 反向分位 w=0.15/0.30 → 年化崩至 **19.41% / 4.22%**（回撤 -34.98% / -56.87%）；STR 量稳分位 w=0.15/0.30 → 年化 **24.28% / 23.77%**（回撤 -26.36% / -27.32%）。**结论：指数策略与板块策略均不采纳**（个股短期反转+低换手与板块 120 日趋势动量方向冲突，且跨资产无换手率语义）。若未来重启个股策略：仅值得进一步打磨 **TPS**（或 TPS+KPLUS 正交组合）并压换手、把预期设为净多头超额 3%~5%/年；分钟类因子暂不碰。
23. **东吴“技术分析拥抱选股因子”第二批 8 篇评估（2026-12-25，仅离线未改线上；脚本 `src/eval_dw_turnover_chain.py` 与干净几何超额核验脚本 `src/eval_dw_turnover_clean.py`）**：四(2021版 UTD 与已评估 2024 版同因子，分钟量；2021 版纯净 UTD 多空年化仅 6.09%/IR 1.07)、五 CPV 移位版（分钟价格差分自相关 ΔP 按正负拆 4 象限再合成 CDPDP/CDPDP′，报告多空 31.9%/IR 3.68 为 5 分组口径；作者自承错 1 分钟「价先/量先」与不错位高度相关无增量，且原 PV_Corr 2019.4 后失效）、六 CPV 抢跑版（分钟 ΔV_t 与 ΔP_{t+1} 量先价行差分相关 CDPDV_V，多空 27.0%，纯净版降至 7.55%）。**关键交叉证据**：五、六的 CDPP/CDPDP/CDPDV 系列与十四的 RPV 聪明版 SRV 均**未进入团队 2026 年 10 月常规跟踪的 13 因子名单**（名单保留 STR/RPV/GTR/UTD/TPS/mom_1430_smart 等），说明这些复杂分钟改进后来被团队自己边缘化，存在大样本多组合搜索后的选择偏差与样本外淘汰。七 STR（20 日日换手 std，报告 2006–2021.4 表 9 多头超额 17.80%/IR 2.23、多空 42.99%）；八 UTR1.0（分段秩优加：STR 升序得分 1 + 量稳前 50% 内按 Turn20 从大到小打 1..N/2、后 50% 按从小到大打分，报告多头超额 14.99%）；九 SCR（20 日 STR / 40 日 STR − 1，「要比别人稳也要比自己稳」，报告多头 7.38%）；十二 UTR2.0（`STR_z + softsign(STR_z)*Turn20_z`，报告多头 10.67%，多空 35.24% 低于 UTR1.0 的 38.43%，作者自承收益略降换 IR/胜率提升，并在第 4 节公开「优加法失败案例」：TPS/SPS 无 U 型双重分组，UPS 合成未打过 SPS）。本地 2016–2026 分段复现（月末信号次月开盘成交、市值中性化、单边千1.5）：①时间分布极不均匀：STR 多头毛超额（对全 A 等权）在 2016–2021.4 仅 2.41%（对沪深300 为 −3.94%），2021.5–2023 抱团瓦解小票低波行情中飙至 22.16%，2024–2026 题材/流动性行情中归零（毛 −0.13%、扣费 −2.28%，Turn20 近段扣费 −3.06%）——RankIC 近段仍 −8.7% 全靠空头端，说明报告 2006 起的高多头超额很大程度吃了 2006–2015 小市值时代红利。②SCR 月单边换手高达 **0.97**、本地毛多空仅 7.0%（报告 20.58%）、多头扣费超额 **−3.28%**，无效。③正交多头灾难：`STR_deTurn` 本地多头毛超额 −6.76%（扣费 −8.95%，超额回撤 −55%）、`STR_deVol` 报告多空 32.98% 本地仅 16.1% 且多头扣费超额 −5.14%——剔除换手率水平/波动率后多头超额即消失。④UTR1.0/UTR2.0 与 STR 截面相关 **0.89 / 0.98**，UTR2.0 与 STR 全段多头扣费超额几乎一样（+5.75% vs +6.09% 几何口径）；但 **UTR1.0（允许量稳侧量大）月度调仓在近段 24+ 扣费超额仍 +3.80%**（其余 STR/UTR2 转负）。⑤干净几何净值比口径（超额=组合净值/全A等权基准净值，扣单边千1.5，Top10% 约400只等权）下，双月调仓显著降换手并改善近段：STR 双月全段/近段超额 +6.60%/+4.53%（月度近段为 −0.94%）；UTR2.0 双月 +6.49%/+5.79%；UTR1.0 双月近段 +8.73%（但双月近段仅约 16 个独立期，统计样本很少）；TPS 月度全段/近段 +7.26%/+4.61%（双月降至 5.96%/3.01%）；**TPS+UTR1.0 等权组合**月度全段/近段 **+7.72%/+4.85%**（年单边换手约 8.4 倍），双月全段/近段 **+7.08%/+7.83%**（年单边换手约 4.6 倍、IR 0.93/0.75）。注意：此类组合仍需约 200–400 只分散持股、超额相对全 A 等权（风格上偏小市值低波，大盘核心资产行情会跑输沪深300），压缩到 10 只后超额无法兑现（STR Top10 全段回撤 −40%），对线上指数策略与板块策略均无增量、维持现状。
24. **全站数据更新与宏观增量合并（2026-12-25）**：全量更新补齐 12-24/12-25 全 A 行情面板、指数、估值、ETF、期权、资金流至 12-25（两融/涨跌停至最新完整日 12-24），`run.py` 全量 55 步通过。修复 `import_afg_macro.py` 原硬编码读 `~/Desktop/AFG中国宏观数据.xls`（实际不存在导致 run.py 每次跳过）问题：源优先级改为 `/Users/kunrongcai/Desktop/资产数据/A股-宏观数据/AFG中国宏观数据_merged.xlsx`（1952 历史主表+用户新导出增量的合并工作表，保留 Datayes 4 行元数据格式）→ 桌面 xls → 同目录原始 `.xls` 主表（保留原文件不动）。本次合并补入 11 月工业增加值 4.6%、PPI 5.3%、CPI 0.6%、M1 4.2%、M2 7.1% 等缺失值，并重跑因子面板→六维→alloc/paper→factorlab→sector_strat 等下游保证口径一致。更新后沪深300 六维 F=-0.42（<−0.4 触发指数策略清仓 A 股），指数策略模型目标=国债ETF 50%+短融ETF 50%，与模拟盘持仓偏差<2% 无需交易（下周一不动）；板块策略因全收益指数 12-25 值尚未发布暂维持 12-18 信号（酒ETF+食品ETF、半仓），已挂一次性补算脚本 `/tmp/sector_late_patch.py`（当晚 20:40 起每 20 分钟检查一次全收益指数发布情况，发布后自动更新缓存并跑板块策略/周变动/看板/桌面导出）。
25. **指数策略文章升级版（2026-12-25）**：旧版为 `scripts/gen_strategy_article.py` → `web/report_strategy.html`（保留未覆盖，仍是旧 11 资产宽基口径）。新版脚本 `scripts/gen_strategy_article_v2.py` 直接读 `web/sixdim.js`、`web/alloc.js`、`web/factorlab.js`、`web/paper.js` 动态生成正文数字与 6 张表，并用本地 ECharts 渲染后经无头 Chrome 截 4 张高清图（`web/report_assets/strat_v2_{assets,radar,bands,perf}.png`），输出公众号复制友好的 `web/report_strategy_v2.html`（全 section 内联样式、一键复制按钮、`asset-cycle-atlas.pages.dev` 卡片，标注「策略信号周五生成 · 网站数据每周六更新」）。重跑命令：`/usr/bin/python3 scripts/gen_strategy_article_v2.py`。注意 `build_indexsix.py` 指标方向可从源码正则 `\("id","DIM",±1\)` 自动提取（含挑战者循环列表），不要手填方向（融资余额变化为 −1）；权重用的市场四状态（涨/跌/震荡/高波动）与展示用周期阶段标签（扩张/回落/修复/收缩）不同，写作时需区分。
26. **板块策略页排版精简与信号切换说明（2026-12-27）**：①12-25 晚 23:14 `/tmp/sector_late_patch.py` 在中证全收益指数发布 12-25 收盘值后自动补算成功，**12-25 正式周信号切换为石油石化**（96.0 分 vs 食品饮料 88.0 分，领先 8 分 > 3 分缓冲），模型目标=油气ETF 30%（561360.SH，单赛道基准 60% × 半仓 0.5；国债ETF 在 MA60 下故余仓为短融现金 70%）；**模拟盘已成交持仓仍为酒ETF 60.5% + 食品ETF 39.5%**，`sector_strat_state.json` 挂 `exec_date=2026-12-28`（下周一）开盘单，目标 `{'561360.SH': 0.3}`（其余卖回现金）。②前端（`#view-sector`）去掉可见长段解释：`#ss-hline` 删除、底部重复的「规则、成本与已知局限」折叠区并入整页宽的「规则说明 ＋」（`#ss-doc`，内含 `#ss-doc-live` 当前参数与精简为 3 条的 `#ss-method` 已知局限），「本策略怎么工作」左侧改为 320px 宽 5 行单行 KV（13px 标签、14px 数值、不折行、细分隔线，值精简为「半仓（×0.5）」「关闭」等），「规则说明 ＋」按钮紧跟其下。③Hero 大字改为 `模型目标：...`（避免误读为已成交持仓），色条下新增 `#ss-live-line` 单行对照（信号日 → 执行日 + 实盘当前持仓，CSS `white-space:nowrap` 保证桌面单行）。`style.css` 与 `app.js` 版本号升至 `2026122703`。
27. **四个策略页统一模板规范（2026-12-27，对齐板块策略页）**：适用页面 `#view-sector`（板块策略）、`#view-cta`（CTA）、`#view-option`（股指期权）、`#a-view-alloc`（指数/大类资产策略）。共享 CSS 类在 `style.css` 末尾：`.strat-kv-wrap`（左列 320px、垂直居中、间距 56px）、`.strat-kv-col`（5 行 `.hrow`：13px 标签 nowrap、14px 数值右对齐 nowrap、细底线）、`.strat-live-line`（Hero 色条下 12.5px 单行对照行，桌面 nowrap）、`.strat-meth`（规则说明内要点样式）。统一结构：①Hero 左侧大字 + 色条 + `*-live-line` 对照行（区分模型目标生效日与模拟盘实盘当前持仓；指数策略保留「持有：」因其目标与实盘常一致，其余写「模型目标」或明确状态），右侧精简为 3 行短 KV（阈值解释不塞右栏）；②「本策略怎么工作」左列 5 行短 KV + 紧跟其下的「规则说明 ＋」按钮（13px 字号），右图统一 300px 高（指数策略保留专属六维评分+雷达布局但按钮统一叫「规则说明 ＋」）；③所有规则解释、`#xx-doc-live` 当前参数状态、精简为 3 条要点的口径与已知局限全部放进整页宽规则说明展开区，**删除底部重复的「策略说明与局限」折叠区**（期权页仅保留有数据价值的「历史底部大涨统计」表格区并删去长 meta）；④业绩区下方 note 精简为一行短注或动态 QDII 状态提示；待执行黄标签统一写 `待执行：日期 开盘 → ...`（去掉 `note` 开头重复的「调仓至/调仓」）；⑤期权页所有残留「边缘策略」字样（表格行名、净值图 series 与图例、分年度表头、注脚）已全部清理为「本策略」，CTA 图例/表头行名统一为「本策略」。`style.css`/`app.js` 当前版本 `app.js` 为 `2026122707`、`style.css` 为 `2026122705`。

**期权「本策略」切换 C 方案（2026-12-29，已上线）**：`src/build_option.py` 选合约窗口由 15–45 天改为 **20–60 天最近到期月**（近月剩余不足 20 天自动选下月，`dte=(20, 60)`），`MIN_DTE_EXIT` 由 15 改为 **7**；固定持有 3/9/9 个交易日不变。已刷新 `ml_data/opt_basic/opt_basic_all.parquet` 中 MO（`OP000852.SH`）合约档案（含 `MO2702`，原文件备份 `.bak_20261229`；MO 日线仍截至 2026-12-25）。切换后真实 MO 回测：组合累计 **+69.0%**、最大回撤 **−15.0%**、50 笔胜率 46%、去 9·24 **+39.4%**（触发一 +21.5% 胜率 57%、触发二 +6.6% 胜率 50%、触发三 +40.9% 胜率 32%）。`web/index.html` 规则说明与实时推送脚本选合约口径已同步 20–60 天。牛散分批止盈规则（权利金 +50% 平 1/3、+100% 再平 1/3，余仓拿满原期）离线回测 C 窗口组合可达 +85.1%/回撤 −9.2%，**目前未上线**（仅记录备选）。


**期权策略正式替换为「股指抄底 + 黄金趋势」（2026-12-29 晚，已上线替换原股指期权策略）**：
- **过拟合检验结论（替换前提）**：① 黄金趋势腿（40 日新高 + 20 日涨 ≥4% → 15–35 交易日窗口 5% 虚值 Call 持 15 天）通过全部检验：T+2 延迟买入 E_rec 仍 2.35、滑点翻倍至买 20% 仍 3.05、预算 1.5–4 万不变形、邻域宽高原，且蒙特卡洛 600 组随机日期对照中 E_rec 超过 100% 随机组（随机中位仅 1.27）；少参数先验对照亦在 95%–100% 分位。② **白银腿未通过检验被剔除**：其 E_rec 仅超 89.5% 随机组（净利仅超 58.7% 随机组，属牛市 beta），套到铜/铝/锌上全亏，禁止混入线上策略。③ 股指 MO 纯彩票 987 组无一过「去 Top1>0 且前后半段均赚」，故股指模块保留原 MO 三触发 C 方案不变。
- **线上组合**：共用 50 万本金现金池、固定金额下注不滚复利、同一子线最多 1 笔；MO 三触发预算 2.5 万/2.5 万/0.5 万（原口径 2 元+2.5% 滑点、DTE≤7 强平），黄金腿每次预算 2.5 万（成本 5 元/手 + 买 8%/卖 6% 滑点、按系列对应期货算 S_und、合约成交量≥5 手、预算不足整手则跳过、持有 15 交易日或 DTE≤3 平）。统一回测区间 2023-03-01～最新（当前截至 2026-12-29）：组合累计 +258.2%、最大回撤 −17.2%、61 笔 PF 5.30、去最大一笔净赚 +75.7 万。子模块独立曲线：MO +60.0%、黄金 +198.2%。
- **黄金数据与自动更新**：独立目录 `ml_data/opt_cmdty_au/`（`au_opt_YYYY.parquet` 期权日线、`au_basic.parquet` 合约到期日主表、`au_fut_daily.parquet` 全部期权标的月份期货日线、`au_fut_mapping.parquet` 主力映射），**严禁混入 `ml_data/opt_daily`（会污染 PCR 因子）**。`src/update_au_opt.py` 已接入 `update_tushare.py` 的 `au_opt`/`all` 分支；注意：① 本网关 `fut_daily` 传 `start_date/end_date` 会返回空，必须只传 `ts_code`；② 不要调用 `ut.call` 拉大批量慢请求（25s 超时线程不取消，重试会在网关叠加并发触发 429/超时），改用 `update_au_opt._safe_call` 单次 requests timeout=60 + 75s 冷却；③ 期权标的期货必须包含非主力月（不能只用主力映射合约列表）。
- **实盘账本重置**：新账本 `APP_DATA/option_paper_state.json`（version `combo_mo_au_v1`）自 **2026-12-29 收盘净值 1.0** 起按新组合目标持仓逐日真实记账，旧账本已备份为 `option_paper_state.json.bak_20261229`（同日 C 方案回测源码备份在 /tmp 未入仓库）。`build_strategy_monitor.py` 中期权名称与实盘曲线同步显示「期权策略 / 样本积累中」。
- **页面与兼容修复**：`#option` 首屏/业绩表/曲线改为组合+股指+黄金三行三曲线，买卖点图支持「中证1000 / 沪金主力」按钮切换，全站入口与策略检验名称改为「期权策略」，手机端已加防溢出规则；顺带修复原 `run_strategy` 因 `i+1 < len(cal)` 导致最后一天信号不进入待买展示的问题（现单独按最后交易日信号计算 `pending_orders`，不改回测净值口径）。`daily_option_signal.py` 已适配并同步更新黄金数据。

**期权页改为纯中证1000 MO 买 Call 四腿组合（2026-12-29 深夜，已上线，替代同日「股指+黄金」组合）**：
- **规则**：左侧保留原 MO 三触发 C 方案参数与成交口径不动（T+1 收盘/结算价口径、预算 2.5万/2.5万/0.5万、DTE≤7 平、2元+2.5%滑点）；新增第四腿 `ignite`（`IGN_STRAT`）：中证1000 收盘 > MA60 且 20 日涨幅 ≥0.8×HV20×√20、当日涨幅 ≥1.1×HV20日度 → **次日开盘以真实开盘价买虚值 3% Call**（自然日 15–50 天窗口、目标 dte=28 到期月），持有 3 个交易日收盘平（自然日 DTE≤6 提前平）；每注预算 1 万元（单手权利金 ≤2 万时至少 1 手），**最多同时在途 4 注**（实测 max4 与 max6 历史结果完全相同）；过滤开盘权利金 ≥3 点、信号日合约成交 ≥20 手（前一日无记录则放行）；成本按保守 **3% 滑点 + 15 元/手手续费**核算（单独读 `opt_daily` 真实 open/close 构建 `load_mo_open_chain()`，不走 `load_underlying` 的 settle 口径）。**Put 经 12 年真实期权检验失败已明确放弃**（50ETF 12 年 Put 破位 PF 0.5–0.85）；黄金腿移除（`load_gold_ctx`/`run_gold_leg` 源码保留但 `main()` 不调用，`daily_option_signal.py` 已同步去掉 `update_au_opt`）。
- **回测结果（2023-03-01～2026-12-29，与 option.js 精确对账）**：组合累计 **+83.8%**、年化 17.3%、最大回撤 **−16.2%**、80 笔（原三触发 46 笔 + E 腿 34 笔）、胜率 48%、PF 2.88；去最大 1 笔收益 **+53.8%**（原三触发基线仅 +29.9%）；滑点 6% 压力下累计仍 +78.6%。E 腿同规则长样本验证：50ETF 12 年（2015-02～2026-12）与 300ETF 7 年同参数正收益（50ETF 上最低权利金过滤 150/200 元档有差异：+23.7万 / +12.5万）。E 与左侧三触发历史同日信号重叠为 0 天。
- **账本与页面**：新账本 version `mo_call4_v1`（`build_mo_paper_from_model`），自 **2026-12-29 收盘 nav=1.0** 起按四腿模型真实净值增量与持仓同步记账（不再按收盘价二次对齐，杜绝账本与模型错位；旧 `combo_mo_au_v1` 账本备份 `option_paper_state.json.bak_pre_mo4_20261229`）。`#option` 页面去掉沪金按钮与黄金行，曲线精简为组合 / 左侧三触发 / 趋势点火 3 条，买卖点图仅中证1000，手机端 `#opt-stats` 横向滚动修复截断；已跑 `bump_asset_versions.py`、`build_strategy_monitor.py`、`build_weekly_changes.py` 并通过 CDP 点击/桌面/手机截图验收。`src/export_quant_desktop.py` 的 `export_option` 引用早已不存在的 `strat_defs` 键，属历史遗留未修脚本，不要直接运行。- **沪金期权 2020–2022 历史补齐与买 Call 七年评估（2026-12-30，离线未改线上，线上仍为纯 MO 四腿）**：新目录 `ml_data/opt_cmdty_au_hist/`（`au_opt_2020_2022.parquet` 2019-12-20～2022-12-30 共 736 个开市日全齐、0 重复、`AUxxxxC/Pnnn.SHF` 解析行权价与 `au_basic` 误差 0、到期日按月份系列最大交易日与 `au_basic` 已到期合约匹配 100%；`au_fut_2019_2023.parquet` 对应月份期货日线含全部非主力月）。**不要放进 `ml_data/opt_cmdty_au/`**（该目录 `au_basic` 只覆盖 2023+ 且 `load_gold_ctx` glob 合并）。七年真实期权回测（`run_gold_leg` 原口径：T+1 收盘、预算 2.5 万、买 8% 卖 6% 滑点+5 元/手；新 ctx 在 2023-03+ 与原线上 G0 对账 15 笔 / +990,839.60 元完全一致）：①原 G0（40 日新高+20 日涨≥4%、15–35 交易日 5% 虚值持 15 天）2020–2022 非单边牛 **−8.53 万**（7 笔、胜率 14.3%、最大单笔回款仅 1.1 倍），2023–2026 大牛 **+99.08 万**（15 笔、最大单笔回款 23.8 倍、去最大 1 笔 +45.73 万、超随机日期对照 100% 分位），全段 +90.55 万但利润全靠大牛市 beta。②典型教训：2022-03 地缘冲突 Call 收盘浮盈曾达 13.5 倍（账户权益峰值 70.25 万），固定持 15 天后跌回 1.3 元倒亏 775 元；但测固定止盈（2 倍/3 倍）与峰值回撤止盈均砍右尾，全段总盈亏反降至 +17～24 万（彩票腿不宜提前止盈）。③低虚值变体（同信号、20–45 交易日窗口、3% 虚值、持 10 天）两段均正：2020–2022 +12.23 万（ROI +54%，但去最大 1 笔 −4.91 万）、2023–2026 +34.52 万（胜率 62.5%、回撤仅 −5.32 万），全段 +46.75 万、胜率 50%、回撤 −8.19 万；远端 40–90 交易日 4% 虚值持 20 天全段 +25.3 万（爆发力弱）；超调反弹抄底 Call 两段均亏。结论：**黄金不适合作为主策略腿加回线上；若未来做黄金彩票仓，仅低虚值 3% 持 10 天方向值得继续观察**。
- **板块策略扩池与一级桶拆分离线评估（2026-12-29～30，均未改线上）**：①向 37 赛道第二层扩 4 个新细分（中药 560080 / 电网设备 159326 / 船舶 560710 / 航空航天 159638；新指数信号通过 `_emp_pct` 映射到原 37 赛道标尺，**必须显式掩码 `rs120.isna()` 为 NaN，因为 `_emp_pct` 会把 NaN 输入算成约 1.35 分**，叠加汽车大类只有新能源车 1 条赛道时会被无数据赛道白占 40% 权重）：类内补充 7 种归属组合全部 **0 次入选**（公用环保、军工农业其他在 20 大主题原始得分拿第一仅 1 次/3 次、加 3 分缓冲后当选 0 周，桶内还有农业/环保大市值拖累；医药生物/新能源设备拿主线周原赛道分数压过新赛道）；跨大类同场竞争：中药（年化 29.71%、回撤 −31.22%）与航空航天（29.45%、−33.35%，且与军工相关 **0.986**）明显拖累，船舶与电网设备虽略正（33.53% / 33.81% vs 基线 33.37%）但有效信号分别只有 2025-12 / 2025 年中以后短样本，证据不足不上线。②拆一级桶与换一级收益（脚本 `/tmp/eval_bucket_split.py`，基线精确复现 **34.60% / −21.81% / 夏普 1.32 / 换手 13.2x**）：仅把一级信号换成桶内赛道全收益等权（不拆桶）年化即崩至 **16.06%（回撤 −36.59%）**；拆军工/农业 + 赛道全收益等权 **15.55%（−41.67%）**；再叠电网设备独立一级桶 **13.14%（−38.84%）**；保留官方 20 桶 THS 收益只加电网设备为第 21 个一级桶也降至 **30.56%**（2026 年收益 66.4%→23.7%，电网设备自身 2026 年 −13.5%，多次冲高抢走主线却挤掉大涨板块）。参数邻域检验（W长 0.5~1.0 × 缓冲 0/3/6 共 12 组）：官方 THS `theme_daily.ret_mv` 邻近主流参数年化 27%～34% 平台稳定，赛道全收益等权口径 12 组全部只有 8%～18% 年化、回撤 −26%～−42%。**结论：线上第一层篮子划分与同花顺 `theme_daily.ret_mv` 收益口径是策略收益的重要来源，不能拆桶或替换；未来若做非 20 行业细分机会，应另立独立卫星策略单独回测展示，不改本策略第一层。**
- **股吧/雪球期权高手策略调研与 50ETF 末日轮 11.8 年回测（2026-12-30，离线未改线上，脚本 `/tmp/test_guba_expiry.py`）**：代表流派与方法（均有原文核验）：①轻量组冠军吾剑（袁永健，2025 大赛 1035 元起步 169 倍）：95% 买方但核心是**远月不活跃合约价格倒挂/盘口错价预埋单「捡芝麻」**（单笔盈利常几十～1680 元、5000+ 笔、单笔亏损≤500 元、单合约≤10% 资金、避开到期前 11–20 天合约、日终按结算价做「当日利润−持仓权利金」风控），远月利润养近月趋势仓（翻倍走一半回本）——属盘口微观流动性错价套利+极小基数效应，容量极小不可日线回测；②李永强：震荡末期刚突破买虚值、行情走一段后转实值，拒绝浮盈加仓（一锤子买卖），越涨越分批减仓，先出本金用利润博；③雪球「大象咖啡」：平值双卖跨式，保证金占总资金 5%–20%（实盘平均仓位 14.18%），2024.2–2025.1 年化 6.35%/回撤 −1.10%/夏普 2.63，IV 升破所有均线或标的技术破位/净值回撤 0.5%–1% 即砍——低回撤靠极低仓位与高频主观止损，方向与用户「只要赔率」不符；④许哲：批评纯买虚值定投/双买跨式时间损耗吃不消，核心是**用客观 Carry（期现升水套利等外围收益）养正 Gamma（虚值期权）**——对组合最有启发的思路是「用余仓国债/固收收益补贴彩票权利金预算」；⑤股吧唯强科技 2019-02 末日轮 7 万→160 万晒单（真实交割单图，自承运气成分大、次日上午不走下午少一半）：2019-02-22 盘中买 1902 购 2650（43 元/张）/2700（59 元/张），当日 50ETF 收 2.618（虚值约 1%–3%），周一标的暴涨 7.55% 至 2.816 直接拉成实值。**50ETF 末日轮量化实测（2015-02～2026-12 真实开盘价，每次 5000 元预算、滑点 5%+5元/张、窗口内每日独立下注允许重叠）**：到期前 3–4 天盲买 3% 浅虚值持 1 天权利金 ROI **−36.4%**（309 笔胜率 17.5%）；持 2 天 ROI −10.5%、去最大 1 笔（2024-09-24 行情 67 倍）亏 49 万、63% 交易亏超 80%；买 10% 深虚值 ROI **−71%、胜率仅 1.3%、97.1% 交易亏超 80%**；大涨日（≥2% 或 ≥3%）且距到期≤7 天追买末日轮全亏（ROI −36%～−80%，大涨时 IV 已被抢高）；到期前 5–10 天买 5% 虚值持有到期 ROI −26%。**结论：股吧末日轮暴利是个案幸存者偏差，12 年统计期望稳定为负；可借鉴到线上的只有「余仓固收收益补贴彩票预算」这一资金层思路。**
- **危机抄底极简买 Call 单腿离线评估（2026-12-30，未改线上，脚本 `/tmp/eval_crisis_round2.py`、`/tmp/bs_crisis_longhist.py`）**：用户要求去掉追涨、只做小盘流动性危机/关税冲击/连续暴跌等少数大机会。最优过滤规则是**市场宽度踩踏而非单纯指数跌幅**：`跌停家数≥500 或 (跌停≥200 且 中证2000单日跌≤-3%)`（`limit_daily.csv` 有效自 2016-01；阈值在 400/500/600 邻域触发数 15/15/12 次几乎不变，天然覆盖 2024-02-05 微盘危机、2025-04-07 关税、2019-05-06 关税、2020-02-03 疫情，而不混入 2019-04-25 类半山腰普通大阴线）。规则：信号日收盘 → T+1 收盘买中证1000 MO **3% 虚值 Call**（自然日 20–60 天最近到期月、DTE≤7 提前平、持 **15 交易日**平、预算 B 元/注、保留线上单手权利金≤0.08×EQ0 的 1 手回退上限、单边 2.5% 滑点+2 元、单仓不重叠+平仓后冷却 10 交易日）。真实 MO 结果（与线上 `run_strategy` 单元核对 20 笔/0.00 差）：2022-07 MO 上市起至 2026-12-25（与 2023-03 起窗口相同，因 2022 下半年～2023 全年 0 触发）**仅 5 笔**（2024-02-05 / 2024-04-16 / 2024-10-09 / 2025-04-07 / 2026-07-20 各一次），B=2.5 万净赚 **+82,048 元**（50 万账户 +16.41%）、最大回撤 −28,502 元、去最大 1 笔 +39,851 元；B=5 万净赚 **+168,614 元**（+33.72%）、最大回撤 −46,474 元、去最大 1 笔 +84,220 元。**跨周期稳健性警示**：MO 样本只有 5 笔且避开 2016/2018 连续熊市，不能外推 100% 胜率；2016–2026 中证1000 BS 模型补测（恐慌 IV=1.15×HV20、退出 IV=HV20）线上单手 4 万上限版 12 笔去最大 1 笔 +11.5～+11.9 万为正，即使去掉上限硬买 2016 两笔高 IV 合约总盈亏与去 1 笔仍正；「等首根+1.5%阳线确认买」在 MO 5 笔小样本更好但在 11 年长历史明显更差（反抽高点接盘），**推荐危机次日直接买不等确认**；同一宽度信号买 50ETF 标准期权（须过滤 mult=10000 非标准分红合约并按 `ts_code` 跟踪，`(mat,K)` 在 ETF 期权会串合约）与 IO 收益差或为负，**必须锁死中证1000 MO**。若用户确认上线需同步重写 `build_option.py` 主结构、`daily_option_signal.py` 触发提醒与前端规则文案。

- **期权策略正式替换为「中证1000 MO 事件博弈抄底单腿」（2026-12-30 凌晨已上线，替代同日早前 `mo_call4_v1` 四腿组合，线上唯一最新期权口径）**：用户要求不做高频追涨、只博弈事件与连续下跌反弹、不等确认阳线、预算每注 **5 万**。
  - **规则**（`src/build_option.py` 已整体重写，旧四腿源码备份 `/tmp/build_option_pre_crisis_4leg.py`）：通道一「事件恐慌踩踏」= 全市场跌停 ≥500 家，或（跌停 ≥200 家且中证2000 当日跌 ≤−3%）；通道二「股指连续下跌」= 中证1000 10 日跌幅 ≤−12%。两通道任一收盘触发 → **T+1 收盘直接买 3% 虚值 Call**（自然日 20–60 天最近到期月，`pick_call`），持满 **15 个交易日**平（自然日 DTE≤7 提前平，不做提前止盈）；单仓不重叠、平仓后冷却 **10 个交易日**；成本单边 2.5% 滑点 + 2 元/手、单手 ≤0.08×EQ0（4 万）保底 1 手回退、每注预算 5 万固定不滚复利。只买 Call，黄金与 Put 均不纳入。
  - **数据要求**：宽度信号读 `LIMIT_DAILY_CSV`（`应用数据/cache/limit_daily.csv`），**严禁 ffill 跨日填充跌停数**（缺失日该通道为 False；若最新交易日跌停数据未覆盖，显示 `ld_lag` 数据待更新、不触发宽度信号）。已用 `update_tushare.py limit` 补齐跌停至 2026-12-29（当日跌停 15 家）。`update_tushare.py all` 含 `index/limit/opt` 且在 `auto_run.py` 的 `run.py` 之前跑，周六自动更新链路已兼容。
  - **回测与账本**：MO 上市起 **2022-07-22～2026-12-29** 真实期权回测：累计 **+60.6%**（50 万账户净赚 **+30.28 万**）、年化 11.3%、最大回撤 **−7.7%**、**7 笔**（年均 1.6 次，2022 下半年～2023 全年 0 交易）、胜率 85.7%、最大单笔回款倍数 5.74x、去最大 1 笔仍净赚 **+8.24 万**；`option.js` 的 `dates/curves` 已改为**日频**（保证回撤图角标 MDD 与顶部指标一致为 −7.7%，水下时长单位传 `'交易日'`）。当前（2026-12-29）空仓、无待执行（10 日 −4.23% 距阈值还差再跌 8.11%，跌停 15 家）。新实盘账本 `option_paper_state.json` version **`mo_crisis_v1`**、inception **2026-12-29** 收盘 nav=1.0（旧账本备份 `option_paper_state.json.bak_pre_crisis_20261229`；旧 `option.js` 备份 `/tmp/option_pre_crisis.js`）。
  - **信号与前端**：`src/daily_option_signal.py` 重写：增量更新 `update_opt → update_index → update_limit` 后重算，**仅在出现次日买入待执行信号时弹 macOS 通知**（支持 `--no-update`、`--quiet`）。`web/index.html` `#view-option` 与 `web/app.js` `renderOption()` 已重写精简（Hero「空仓等待危机信号」、8 格指标、本策略 vs 中证1000 双曲线、按信号归属 3 行小表、买卖点位图、`规则说明 ＋` 折叠区放详细参数与局限）；`build_weekly_changes.py` 的 `option.fired` 与 `build_strategy_monitor.py` 期权说明文案已同步。`option.js` 的 `stats` 现只保留 `combo`（另设 `channel_stats` 与 `trades[].strat_key ∈ {w, r10, both}`），不要再用旧的 `stats.mo / stats.ignite`。已升版本号并通过 CDP 桌面/手机截图与零异常验收。
- **期权页加入「地量彩票」小注副腿（2026-12-30 凌晨已上线，替代同日早前单腿 `mo_crisis_v1` 记录，当前线上唯一最新期权口径）**：用户拍板保留主腿不动，按「小预算赌彩票、注重地量位置、不等右侧确认」加左侧地量埋伏副腿（方案B）。
  - **22 年指数规律研究（`000852.SH` 官方日线 2005-01～2026-12，5340 交易日）**：20 日均成交额处年内最低 12% 分位的独立低位地量簇（价格 250 日分位≤20%）年均不足 1 次（约 15–16 轮）；从刚进低量区到放量走强中位约 14 个交易日（P25–P75 6–16 天）；从最深地量极值日到均线转强中位 8 个交易日、10 天内占 69%、20 天内占 94%；地量极值后 **10 天内快速走强**的后续 20 日胜率 90%（均 +5.8%），**拖到 40 天以上才走强**的全部亏损（均 −5.2%、胜率 0%）。左侧直接买地量极值后 40 日均 +11.3%（胜率 87%）但承受二次探底风险（2024-01 后最深再跌 −20.3%、2011-10 后跌超 20%）。另发现原底部埋伏加「年度最多 2 注」硬上限会把 2024 年前两次假底用掉额度、错过 9 月真底，故**不设年度注数硬顶，改用 1 万小预算 + 25 个交易日长冷却**隔离假信号（回测中冷却规则自动隔掉 2024-08-29 假启动、留子弹到 9-13 信号）。
  - **线上最终双腿规则**（主腿代码与成交与 `mo_crisis_v1` 完全一致：5 万/注、3% 虚值、持 15 天、冷却 10 天，7 笔净赚 +30.28 万）：**副腿「地量彩票埋伏」**＝中证1000 `pct250 ≤5%` 且 `r20 ≤−5%` 且 **量比 `20日均成交额/250日均成交额 ≤0.78`**（全部当日收盘 PIT 可算）→ T+1 收盘直接买 **5% 虚值 Call**（20–60 自然日最近月），持 **20 个交易日**平（DTE≤7 提前平），单仓 1 笔、平仓后冷却 **25 个交易日**，名义预算 **1 万元/注**（单手≤4 万保底 1 手原规则，历史 5 笔实际成本 0.69–1.31 万），成本单边 2.5% 滑点+2 元。参数高原：冷却 25 天时量比 0.78/0.80 × 虚值 3%/5% × 持有 20/22/25 天 12 格全部抓到 9·24 且 11 年 BS 模型副腿全部净赚为正。
  - **成交量数据链路（关键）**：中证1000 成交额存新缓存 `应用数据/cache/zz1000_daily_amount.parquet`（`date, close, amount` 千元，2005 起 5340 行已预置）。`src/update_tushare.py` 新增 `update_zz1000_amount(pro)` 并在 **`update_index(pro)` 函数体最开头**调用（try/except 容错，规避 `update_index` 「已最新即 return」分支跳过更新），因此 `update_tushare.py index/all` 和 `daily_option_signal.py` 都会自动增量刷新成交额；`build_option.py` 离线只读缓存、成交额滞后（`amt_lag`）时当日彩票信号不触发并显示待更新。
  - **合并方式与回测数字**：双腿独立 50 万账本各自记账，**合并净值 = 1 + (主腿盈亏 + 彩票腿盈亏)/50万**（固定预算不滚复利、互不挤占）。回测 2022-07-22～2026-12-29：合并 **12 笔**（年均 2.7 次）、累计 **+108.0%（净赚 +53.98 万）**、年化 18.1%、胜率 67%、去最大 1 笔仍净赚 **+31.43 万**、最大回撤（峰值口径）**−20.5%**（发生在 2024-10-08～10-17，系 9·24 彩票浮盈从峰值 124 万回落并叠加主腿开仓，权益谷值仍约 98.7 万，相对初始 50 万本金最大浮亏仅 −172 元）。副腿独立 **5 笔**：净赚 +23.71 万（独立 50 万口径 +47.4%）、胜率 40%、最大 25 倍（2024-09-18 买 `MO2410-C-4600` 3 手成本 9908 元，10-11 平赚 +22.55 万），去最大 1 笔仍净赚 **+1.15 万**（2022-10-11 那笔 6.19 倍赚 3.41 万）。`option.js` `stats` 现含 `combo/main/lottery`，`curves` 含 `combo/mo/lottery/bench`（图例前两条分腿默认隐藏可点开）。
  - **账本/信号/验收**：新账本 version **`mo_crisis_lottery_v1`**，inception **2026-12-29** 收盘 nav=1.0（`mo_crisis_v1` 账本备份 `option_paper_state.json.bak_pre_lottery_20261229`）。**重要实时状态：彩票腿于 2026-12-29 收盘触发新买入信号**（分位 3.2%、20日 −5.29%、量比 0.606），`pending` 挂 **2026-12-30 收盘买入**地量彩票 Call（参考 `MO2702-C-6200` 1 手、预算 1 万；主腿未触发空仓）。`daily_option_signal.py` 已展示双腿距离、弹窗按各腿预算写金额（仅新待买信号弹窗）；前端 Hero 写「明日收盘买」、业绩表 3 行（合并/主腿/副腿）、监控表 3 列两行、图例 `type:'scroll'` 单行防手机端压线、宽表加横向滚动容器。已通过 CDP 桌面与 390px 手机端截图验收，零运行时异常、无横向溢出，版本号已升。
- **期权策略改为「动态减仓、不固定持仓天数卖出」（2026-12-30 凌晨已上线，替代同日固定 15/20 天版，当前线上唯一最新期权口径）**：用户要求去掉固定持有天数全平、加入动态减仓。
  - **实验方法（防路径蝴蝶效应）**：原规则用「持仓期间丢弃信号 + 平仓后冷却」，导致任何退出规则改动都会改变后续信号入选名单（此前测试发现 7 月持仓平仓差 2 天会改变冷却结束点、恰好挡掉或放入 8-29 假信号从而决定 9·24 是否被抓）。线上新版改为**固定信号名单**：同一腿两次入场信号日间隔 **`SIGNAL_GAP_DAYS = 45` 个交易日**（由信号间隔决定、与平仓早晚无关），信号独立排队次日 T+1 收盘执行、每腿最多 **`MAX_POS_PER_LEG = 2`** 笔在途（独立预算池），使退出规则只影响持仓与手数、不偷改信号名单。曾验证：权利金 −50% 止损会因 IV 回落在 9·24 启动前误杀彩票单；单纯 2 倍/4 倍阶梯止盈会砍主腿右尾使收益减半，均放弃。
  - **线上最终规则**（`src/build_option.py` 中 `run_dynamic_leg` + `precompute_signal_dates` + `sell_lots`）：
    - 入场触发条件、预算、虚值度不变：主腿 5 万/注 3% 虚值（事件踩踏 或 10 日跌≤−12%），彩票腿 1 万/注 5% 虚值（分位≤5% + 20日跌≥5% + 量比≤0.78）；信号日收盘确认 → T+1 收盘买（20–60 自然日最近月），单手 ≤4 万保底 1 手规则不变。
    - **动态减仓/清仓（两腿统一，当日收盘/settle 价卖出）**：①**破 MA5 减半**：持仓满 3 天且中证1000 曾在持仓期站上 MA5 后跌破 MA5、剩余 ≥2 手时卖出一半手数（每回合仅一次，`p["flags"]` 加 `m5half` 防重复减半）；②**峰值回撤清尾**：权利金最高曾达买入价 1.3 倍后，从最高收盘价回撤 ≥35% 清全部剩余；③**弱势清理**：持仓满 10 个交易日未回本（r_mult<1）清剩余；或满 3 天跌破 MA10 且未回本清剩余；④**保护约束**：DTE≤7 自然天必平、最长 40 个交易日极端兜底（**无固定持有 N 天全平规则**）。分批减仓不另计笔数，`mult_ret` 为该回合总回款÷初始成本（综合回款倍数），`reason` 记录减仓/清仓过程（如 `破MA5减2手/10日未回本清`）。
  - **回测结果（2022-07-22～2026-12-29）**：合并 **10 回合**（年均约 2.3 次）、累计 **+92.8%（净赚 +46.41 万）**、年化 16.1%、最大回撤 **−19.0%**（优于固定版 −20.5%）、去最大 1 笔仍净赚 **+20.97 万**；主腿 5 回合净赚 +21.02 万（累计 +42.0%），彩票腿 5 回合净赚 +25.39 万（独立 50 万口径 +50.8%）、胜率 **60%**（固定版为 40%）、9·24 彩票拿到 **26.68 倍**（比固定持有拿的 23.8 倍更多）。参数邻域：信号间隔 40/45/50 × 峰值回撤 35%/40% × 弱清 8/10/12 天共 18 组全部抓到 9·24（26.7 倍）、合并净赚 +46.3～+51.1 万、回撤 −18.8%～−19.1%（注意峰值回撤 30% 太紧会把 9·24 洗出，勿收紧）。
  - **边界坑已修**：`run_dynamic_leg` 里排次日买入信号时**不能写 `i+1 < len(cal)`**，否则最后一个交易日的新信号不会进入 `pending`（会把当前实时信号吞掉）。去掉该条件后，12-29 地量彩票信号照常进入明日待买。
  - **账本与实时状态**：新账本 version **`mo_dyn_scale_v1`**，inception **2026-12-29** 收盘 nav=1.0（`mo_crisis_lottery_v1` 账本备份 `option_paper_state.json.bak_pre_dynexit_20261229`，旧构建源码备份 `/tmp/build_option_pre_dynexit.py`）。**实时待执行不变**：12-29 地量彩票信号触发，**明日（2026-12-30）收盘买入**参考 `MO2702-C-6200` 1 手（名义预算 1 万，主腿未触发空仓）；只是买入后的退出方式从固定 20 天改为动态减仓。`positions` 中 `lots` 现为**剩余手数**（`lots_orig` 为初始手数），附 `watch_note` 跟踪提示。旧 `run_crisis_leg`/`run_lottery_leg` 函数保留在源码中但 `main()` 不再调用（只调 `run_dynamic_leg`）。前端 KV/规则说明/逐笔「减仓/清仓过程」列与 `daily_option_signal.py` 持仓提示已同步，版本号已升并通过 CDP 桌面/手机截图零异常验收。
- **板块策略页访问打码与数据加密门禁（2026-12-30 已上线本地，源码与构建链路均已改造）**：用户要求板块策略页只有本人和获授权者可看，其他人只显示「策略抢救中」。
  - **双层保护（不只是前端遮罩）**：
    1. 公开文件 `web/sector_strat.js` **不再包含明文** `window.WAW.sector_strat`，改为 `window.WAW.sector_strat_enc={"v":1,"iter":100000,"b64":...}` 密文（PBKDF2-SHA256 100k 轮 + AES-256-GCM 加密，AAD `waw-sector-v1`）。源码不含任何明文口令。
    2. 私有明文单独写入项目外 **`A股数据/应用数据/sector_strat_plain.json`**（`build-static.mjs` 只复制 `web/`，git 仓库与部署包都不含私有 JSON，也不含口令文件）。
  - **口令管理（不进源码、不进 git）**：`src/encrypt_sector_data.py` 统一处理生成口令、加密、写私有明文与自检。口令优先级：环境变量 `SECTOR_GATE_PASSWORD` > 本地文件 **`~/.ashare_sector_gate`**（首次自动生成 10 位随机无歧义字符，`chmod 0600`）。**换口令无需重跑回测**：编辑 `~/.ashare_sector_gate` 后依次运行 `/usr/bin/python3 src/encrypt_sector_data.py` 和 `/usr/bin/python3 src/bump_asset_versions.py`（前者会读私有明文 JSON 重新加密公开 JS）。切勿把口令写进任何 `src/`、`web/` 或 git 跟踪文件。
  - **下游 Python 兼容**：`build_sector_strat.py` 末尾已改为调用 `encrypt_sector_data.save_sector_outputs(payload)`（每次重算自动产出新密文与私有明文，周六自动更新兼容）；`build_strategy_monitor.py` 和 `export_quant_desktop.py` 的板块读取均改为优先读 `APP_DATA/sector_strat_plain.json`（回退旧 `load_web_js`）。`build_strategy_monitor.py` 已重跑验证通过。
  - **前端门禁（`web/index.html` + `web/app.js` 内 `SectorGate` 逻辑）**：
    - `#view-sector` 默认带 `sector-locked` 类（CSS 隐藏真实面板），门页面中央大字「**策略抢救中**」（系统 sans 字体避免衬线子集缺字方框），下方小字与口令输入框；`W.sector_strat` 在解密成功前为 undefined，`renderSectorStrat()` 自带 `if (!S) return` 不渲染。
    - 解密用浏览器原生 WebCrypto（PBKDF2-SHA256 100k + AES-GCM 256bit，需 secure context：`https://` 或 `localhost`/`127.0.0.1` 均满足）。验证通过后才把数据挂到 `window.WAW.sector_strat` 并渲染。
    - **三种解锁方式**：① 口令框输入正确口令 → 写入本机 `localStorage['waw_sector_gate_pw_v1']`，以后刷新/重进自动静默解锁；② **专属授权链接** `.../web/index.html?sector_key=<口令>#sector` → 自动验证解锁、写本机记忆，并用 `history.replaceState` 擦除地址栏 `sector_key` 参数（其他 query 与 hash 保留）；③ 解锁后右上角小字按钮「复制专属授权链接」（一键复制带 `?sector_key=` 的完整 URL 发给获授权者）与「锁定本机」（清 localStorage 并 reload，清空内存与 DOM 中的明文）。`route()` 中已挂 `syncSectorLockUI()`，SPA 内已解锁会话切换 tab 保持解锁。
  - **已验证（CDP 全新无缓存 profile）**：未授权打开 `#sector` 只见「策略抢救中」且 `WAW.sector_strat` 不存在；错口令拦截；正口令解锁显示真实内容；刷新自动解锁；专属链接自动解锁且 URL 参数消失；公开 `sector_strat.js` 无任何中文字符；全项目仓库 grep 不含明文口令；零 JS 异常。桌面与手机纯净访客截图均确认显示「策略抢救中」。
  - **注意**：本地已生效；公网需用户照常 push/部署后才生效。git **历史旧提交**中仍存有旧日期明文 `sector_strat.js`（若公开仓库历史被翻可看旧快照，新信号已加密）。其他策略页（CTA、指数、期权）未加锁，照常公开。
- **补记：板块策略「盘中/日频动态调仓」回测实验与期权盘中实时监控脚本位置（12-29 做，此前漏记）**：三组实验均为只读离线回测，**未接入线上正式策略**（线上板块仍是周五收盘信号 → 下一交易日开盘调仓）。
  - ① 每日评估+主线触发调仓：`src/exp_sector_daily_trigger.py`，保存结果 `项目/cache/exp_sector_daily_trigger_result.json`。全样本（2017-01～2026-12）：周频基准年化 **+33.10%**、最大回撤 **−21.81%**、夏普 1.29、年换手 **13.23x**、调仓 228 次；日频触发年化 **+24.81%**（−8.3pp）、回撤反而扩大到 **−28.95%**、夏普 1.04、年换手 **126.76x**、调仓 518 次（近3年周频 51.1% vs 日频 43.4%）。
  - ② 周频主线 + 日频仓位修正：`src/exp_sector_weekly_daily_position.py`（`build_common()` 纯本地秒级返回，结果 JSON `项目/cache/exp_sector_weekly_daily_position_result.json`）。原脚本文件结果为周频三档 +37.76%/回撤 −21.11%/换手 13.31x、日频三档 +38.10%/−21.20%、日频连续 +35.14%/−20.56%。**注意原脚本有两处口径瑕疵（12-30 复核确认）**：① `run_model` 在当天 `dt` 先算 `f_val`、`b_ok` 和主线权重 `w_new` 后立刻当天成交（用当天 `hyb_gap`/`bond_gap` 和开盘到收盘收益结算），存在「用当日收盘信号按当日开盘价成交」的前视（导致周频基线虚高至 37.76%，真实官方 T+1 为 33.10%）；② `d["fast"]` 来自 `fast_hs300.parquet`（578 个索引 **100% 是周五**）再 `ffill`，周内 `gm` 完全不变，日频多出的 37 次调仓全部来自国债 60 日均线 `b_ok`（用当天收盘算）引发的余仓国债↔短融切换。**按官方严格 T+1（当日收盘信号→次日开盘成交）重跑无未来函数对照**：官方周频年化 **+33.10%** / 回撤 **−21.81%** / 换手 12.77x；日频三档修正年化 **+32.84%** / 回撤 **−22.24%** / 换手 14.50x；日频连续年化 **+28.52%** / 回撤 −22.74% / 换手 14.33x——日频三档在真实可执行口径下同样无增量（年化更低、回撤更大、换手更高）。
  - ③ 盘中沪深300 跌阈值止损安全阀：`/tmp/sector_sv_test.py`（12-29 脚本仍在 `/tmp`，重启易丢）。基线（该脚本口径）年化 **+37.76% / 回撤 −21.11% / 换手 12.9x**：盘中跌 2.5% 减仓年化 **35.91%**（周五恢复）/ **29.47%**（站 MA20 恢复）；跌 3.0% 为 **36.06% / 33.35%**；跌 4.0% 为 **36.64%（回撤反扩至 −22.45%）/ 31.12%**。所有止损方案最大回撤均未缩小（−21.11%～−22.45%），年化却下降 1.1～8.3 个百分点。
  - ④ **期权盘中每 10 分钟实时监控脚本（真实用过微信推送）**：位于 **`/tmp/opt_monitor_today/`**（`monitor.py`、`push_via_claw.js`、`send_wx.js`），12-28～12-29 每 10 分钟检查中证1000 点位与期权触发线距离、通过 Kimi Claw「牛马一号」推送微信。设定当日 **15:05 自动退出**，`run.log` 停在 2026-12-29 15:05，**当前无进程运行，crontab / launchd 均未挂载**（`/tmp` 下重启电脑可能丢失，若需长期复用应移入正式目录并另设 launchd）。crontab 状态（2026-12-30 已执行用户指令删除）：`crontab` 中的**锂电池日报**（`lithium_daily_trigger.sh`）与**豆粕-国债策略**（`run_trigger.sh` 三条时段任务及注释）均已删除并复核无残留、无运行中进程；`SHELL/PATH`、全球宏观简报、新宏观择时推送、`live_trading.py` 早晚任务均保留未动（删除前 crontab 备份在 `/tmp/crontab_backup_20261230_121615.txt`）。

## 板块策略门禁：改为「仅本机可见」（2026-12-30）

- 按用户要求**取消口令输入 / AES 加密 / 专属授权链接 / 锁定本机按钮**。
- 公网（GitHub Pages，任何非 localhost 的 hostname）的 `#sector` **永远只显示「策略抢救中」**（`app.js` 的 `sectorIsLocalHost()` 判定：localhost / 127.0.0.1 / ::1 / file: 才加载内容）。
- 本机明文只放 `web/sector_strat_local.js`（已加入 `.gitignore`，**不提交、不部署**）；`build_sector_strat.py` 末尾调 `encrypt_sector_data.save_sector_outputs(payload)` 同时写 `APP_DATA/sector_strat_plain.json`（项目外）与该本地 JS，并删除旧的公开 `web/sector_strat.js`。
- `index.html` 不再引用 `sector_strat.js`；`app.js` 在 localhost 动态插 `<script src="sector_strat_local.js?v=WAW_BUILD_V">`（缺失则继续显示打码页）。
- 注意：git 历史旧提交里仍有 12-24 之前的明文旧快照（本改法不重写历史）。
