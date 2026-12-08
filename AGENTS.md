# AGENTS.md — 「Where are we?」项目说明书（给 AI 编辑者）

> 读者：Kimi、Claude Code 或任何接手这个项目的 AI / 人。
> **动手前先完整读一遍。** 这里写的是「当前真实行为」，不是规划。
> 最近更新：2026-12-03（A 股改为分指数 + 状态自适应评分）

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
- **黄金六维评分体系 V3（当前线上版）**：`src/build_gold.py` → `web/gold.js`。读完八份研报（浙商 2024/2025×2、国盛、申万、西南、东证、东方、平安）后收敛为六维：**CRD 信用**（财政赤字 MA12 同比+、利息支出占比同比+）/ **RAT 利率**（10Y 实际利率 13 周变化−、市场隐含宽松 −(2Y−FF)+、盈亏平衡通胀+）/ **FX 美元**（广义美元同比−、日元瑞郎走强+）/ **RSK 避险**（STLFSI+、VIX+；地缘 GPR 无公开周频数据）/ **FND 资金**（国内四大黄金 ETF 份额 4/13 周变化+，SPDR 无公开源）/ **TEC 技术**（13 周动量+、52 周线+、距 3 年高点+、波动−）。方法论与 A 股六维完全对齐：156 周滚动分位标准化 → 黄金自身四态（±3%/波动分位 0.8）状态自适应权重（分状态 expanding IC、每 4 周重估、IC≤0.02 归零、样本<30 回退等权）→ 维度内加权 → 六维等权。信号：综合分 ≥0 持有 518880，<0 换 511360，滞后 1 周、单边万五。当前（2026-12-04）：综合 −0.28、状态下跌 → 空仓（技术 −0.96/利率 −0.94 拖累，避险 +0.94 支撑）。10 年：8.8%/0.81/−21.2% vs 持有 11.1%/0.82/−33.9%，IC13 0.106，分档近似单调（"极强"档回落至 +2.5%，与过热逻辑一致，未修饰）。双因子（浙商/国盛口径）降为摘要对照行保留在 current.alloc/trade/mom_up/overheat。前端：研究支撑 →"黄金择时双因子 ＋"展开卡（renderGoldDoc：状态表+净值/综合分图+六维雷达+指标明细含当前权重+分档表）。**组合接入实验（2026-12-06，`src/exp_gold_gate.py` + `WAW_GOLD_GATE=1`，结论：不接入）**：黄金六维闸门叠加到 Top2 组合后年化 11.8→11.2、夏普 1.33→1.27、回撤不变——Top2 动量轮动已完成黄金的第一层筛选，六维闸门属重复过滤，砍掉的恰是"动量仍强但基本面分暂负"的上涨段（如央行购金驱动行情）。黄金评分卡的定位是单资产观察/研究工具，不是组合闸门；代码保留（env 默认 off）。东证 CFTC 持仓因子（样本外夏普 1.03）与 LightGBM 高阶交互因数据/复杂度未纳入；申万"见顶核心=财政赤字收缩+10Y 利率"已体现在 CRD/RAT 维度。
- 华泰路径优选（B 模型）不复刻：与状态自适应权重同构，且其周频夏普衰减至 ~1.0、自认过拟合。期权隐波/偏度因子（华泰最强）待做：需从 opt_daily 结算价反推 IV。

### AFG 中国宏观接入（2026-12-07，三个挑战者全站最强）

`src/import_afg_macro.py`（桌面 `AFG中国宏观数据.xls` 手动月更 → `应用数据/afg_macro_monthly.csv`，已注册 run.py 在 factor_panel 前）→ `build_factor_factory.py` 5 个候选 → 3 个通过检验进六维挑战者：`m1m2_gap_chg`（M1−M2 剪刀差 12 月变化，工厂全场第一 IC4 0.224）、`m1_yoy_chg`、`sf_gov12_chg`（财政发力强度，13 周 IC 0.418 全场最高、6/6 指数通过）。接入后沪深300 综合 IC 0.17→0.21。月频披露滞后统一按 3 周保守 shift（第 3 周起当月数据已全部发布）。未通过的 `m1m2_gap`（水平值，OOS≈0）与 `ppi_margin`（近年失效）留在工厂观察。**月更维护：每月从 Datayes 重新导出覆盖桌面同名 xls 即可（勿改列结构）**。宏观数据的教训兑现：变化率（边际方向）比水平值有效得多。

### 实盘模拟盘（2026-12-07 上线）

`src/build_paper.py` → `web/paper.js`（已注册 run.py，build_weekly_report 前）。规则：每周五收盘评分（信号直接读 alloc.js picks + sixdim 沪深300 闸门，与策略页口径一致）→ **下周一开盘价成交**（信号到执行隔 1 交易日，模拟真实操作）→ 双边万五、虚拟本金 100 万、允许碎股、收盘价逐日估值。股指腿映射 ETF：510300/510050/159915/588000/510500/512100/563300（中证2000 选华泰柏瑞，日均成交最大）、白银 161226——这 8 只已加入 `update_tushare.py` 的 PORTFOLIO_ETFS（用 open 价，必须随每日更新链跑）。状态持久化 `应用数据/paper_state.json`（持仓/现金/挂单/净值/成交），**幂等**：先结算开盘价已入库的挂单 → 补估值 → 再按新信号挂单；删 state 文件即重置。前端（2026-12-07 重排为五屏）：① 决策卡（持有+持仓+8 指标单排）→ ② 业绩：回测与实盘（主图叠加实盘段——按周取净值、衔接回测末值、红色粗线+实盘起点竖线；指数对照线默认全部收起；图上方 #pp-strip 信息条；成交记录收进展开键）→ ③ 策略怎么工作（六维评分+雷达，原"策略构建"上移改名）→ ④ 持仓与调仓 → ⑤ 研究支撑/策略说明（收起沉底）。renderPaper 只渲染 pp-strip/pp-trades，独立实盘区已删。顶部导航"资产"已改名"当前观察"（子菜单不变）。首笔：2026-12-07 开盘建仓国债ETF+纳指ETF（12-04 信号）。注意：跑实盘结算前必须先跑 `update_tushare.py etf`（周一开盘价入库后才能成交）。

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

- **字号阶梯（2026-12-07 统一，新增内容必须遵守）**：注脚/图例/轴标签 10.5–11.5px；标签/表头/注脚 12.5px；正文/表格 13px；强调正文 14px；小标题 15–17px；**指标数字统一 20px**（.mrow/.stat-col 等）；**决策大字统一 56px**（定位"趋势下行"/策略"持有"/商品"看多"三页同级同尺寸）；页面标题 .h1 78 / .h2 42（响应式已有）。禁止再引入 13.5/14.5/15.5/17.5 等半档字号。
- **数字规范**：所有数字列/指标数字必须带 `font-variant-numeric: tabular-nums`（表格 .ind-table td 已全局带）；涨跌色用 --up 红 / --down 绿（A 股习惯）。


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
