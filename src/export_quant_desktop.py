# -*- coding: utf-8 -*-
"""将网站四个实盘策略（指数 / 板块轮动 / CTA / 股指期权）的信息与数据导出到桌面「量化策略」。

目录结构（单一事实源仍在 应用数据/ 与 web/*.js，本脚本只读并同步导出）：
  ~/Desktop/量化策略/
    01_指数策略/
    02_板块轮动策略/
    03_CTA商品趋势策略/
    04_股指期权策略/
    05_信息收集/
"""
import json
import os
import re
import sys

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import APP_DATA  # noqa: E402

WEB = os.path.join(ROOT, "web")
DESKTOP = os.environ.get("QUANT_DESKTOP_DIR", os.path.expanduser("~/Desktop/量化策略"))

FOLDERS = {
    "index": "01_指数策略",
    "sector": "02_板块轮动策略",
    "cta": "03_CTA商品趋势策略",
    "option": "04_股指期权策略",
    "intel": "05_信息收集",
}


def load_js(name, var):
    s = open(os.path.join(WEB, name), encoding="utf-8").read()
    return json.loads(re.search(r"window\.WAW\.%s=(\{.*\});" % var, s, re.S).group(1))


def save_json(fp, obj):
    json.dump(obj, open(fp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)


def save_csv(fp, rows):
    if rows:
        pd.DataFrame(rows).to_csv(fp, index=False, encoding="utf-8-sig")
    else:
        pd.DataFrame([{"状态": "暂无成交记录（模拟盘刚建仓或空仓等待信号）"}]).to_csv(fp, index=False, encoding="utf-8-sig")


def write_md(fp, title, lines):
    with open(fp, "w", encoding="utf-8") as f:
        f.write("# %s\n\n%s\n" % (title, "\n".join(lines)))


def ensure_dirs():
    for sub in FOLDERS.values():
        os.makedirs(os.path.join(DESKTOP, sub), exist_ok=True)
    os.makedirs(os.path.join(DESKTOP, FOLDERS["intel"], "每日简报"), exist_ok=True)


def export_index():
    d = load_js("alloc.js", "alloc")
    out = os.path.join(DESKTOP, FOLDERS["index"])
    st = d["backtest"]["stats"]
    save_json(os.path.join(out, "当前信号.json"), dict(
        asof=d["asof"], picks=[r["name"] for r in d["ranking"] if r["pick"]],
        ranking=d["ranking"], etf_codes=d.get("etf_codes"), etf_meta=d.get("etf_meta")))
    save_json(os.path.join(out, "模拟盘状态.json"),
              json.load(open(os.path.join(APP_DATA, "paper_state.json"), encoding="utf-8")))
    save_csv(os.path.join(out, "回测业绩摘要.csv"), [dict(strategy=k, **v) for k, v in st.items() if v])
    save_csv(os.path.join(out, "分年度收益.csv"), d["backtest"]["yearly"])
    save_csv(os.path.join(out, "近期调仓记录.csv"), d["switches"])
    save_csv(os.path.join(out, "资产持仓周数统计.csv"),
             [dict(asset=k, weeks=v) for k, v in d["holdings"]["weeks"].items()])
    g = st["gated"]
    write_md(os.path.join(out, "策略说明.md"), "指数策略（大类资产周频轮动）", [
        "- **规则**：4 大 A 股风格（红利低波 + 创成长 + 创业板指 + 中证1000）+ 黄金 + 10年国债 + 纳指 + 白银，按 52 周相对强度 + 距 3 年高点 + 13 周低波打截面分，选前 2 名各半仓（跌出前 4 才换）；沪深300 六维评分 ≥0 满仓、−0.4~0 半仓（A股权益减半）、<−0.4 清仓转短融（三级缓冲，仅作用于 A 股风格）；纳指 20 日平均溢价 >12% 暂停买入；信号周五收盘生成、下周一开盘价成交。",
        "- **ETF 筛选**：规模适中、综合费率最低、跟踪误差较低、溢价率最低（`src/select_etf.py`）。",
        "- **当前持仓**：%s（数据截至 %s）。" % (" + ".join(r["name"] for r in d["ranking"] if r["pick"]), d["asof"]),
        "- **近10年回测**：年化 %+.1f%% ｜ 夏普 %.2f ｜ 最大回撤 %.1f%% ｜ 月胜率 %s%%。" % (
            g["cagr"], g["sharpe"], g["mdd"], d.get("month_win")),
        "- **网站**：http://localhost:8765/web/index.html#a-share/alloc",
    ])


def export_sector():
    plain_fp = os.path.join(APP_DATA, "sector_strat_plain.json")
    d = json.load(open(plain_fp, encoding="utf-8")) if os.path.exists(plain_fp) else load_js("sector_strat.js", "sector_strat")
    out = os.path.join(DESKTOP, FOLDERS["sector"])
    cur = d["current"]
    save_json(os.path.join(out, "当前信号.json"), cur)
    save_json(os.path.join(out, "模拟盘状态.json"),
              json.load(open(os.path.join(APP_DATA, "sector_strat_state.json"), encoding="utf-8")))
    save_csv(os.path.join(out, "回测业绩摘要.csv"), d["stats_table"])
    save_csv(os.path.join(out, "分年度收益.csv"), d["yearly"])
    sw = []
    for r in d["switches"]:
        cfg = " + ".join("%s %d%%(%s)" % (p["label"], p["weight"], p["code"]) for p in r["picks"])
        if r.get("cash_weight", 0) > 0:
            cfg += (" + " if cfg else "") + "短融现金 %d%%" % r["cash_weight"]
        sw.append(dict(date=r["date"], theme=r["theme"], theme_score=r["theme_score"],
                       gate_score=r.get("gate_score"), gate_mult=r.get("gate_mult"),
                       picks=cfg, fwd_ret=r["fwd_ret"]))
    save_csv(os.path.join(out, "近期调仓记录.csv"), sw)
    save_csv(os.path.join(out, "细分板块收益贡献.csv"), d["contrib"])
    m = d["metrics"]
    cash_txt = " + 短融现金 %d%%" % cur["cash_weight"] if cur.get("cash_weight", 0) > 0 else ""
    pos_txt = " + ".join("%s %d%%（%s）" % (p["label"], p["weight"], p["code"]) for p in cur.get("all_picks", cur["picks"])) + cash_txt
    lines = [
        "- **第一层定主线（含港股宽松期准入）**：20 个 A 股主题（市值加权）进攻得分 = 80%×120 日超额分位 + 20%×20 日超额分位；当美联储点阵宽松信号开启（点阵图隐含明年末降息 ≥50bp 且声明非强鹰，会议日+1天生效）时，6 个港股细分主题组（科技、医药、消费、汽车、红利、金融，共 12 条港股通细分赛道对应 12 只固定非 QDII 港股通 ETF）加入主线竞争，宽松信号关闭则港股退出竞争；第 1 名领先当前主线超过 3 分才切换主线，若持有港股主线而宽松信号关闭则下一信号周切回 A 股第 1 名。",
        "- **第二层选 ETF**：主线内按跟踪全收益指数同一得分选 Top2，基准权重 60% / 40%（主线只有 1 个赛道时配 60%，其余进短融）；实盘标的固定为该赛道指定 ETF。",
        "- **进攻型三级闸门（A 股与港股主线同样适用）**：沪深300 六维快频分 F ≥ −0.15 满仓，−0.65 ≤ F < −0.15 半仓（权益目标权重 ×0.5），F < −0.65 清仓。半仓系数保持 0.5，清仓线放宽至 −0.65 避免过早清空。余仓按国债趋势配置：10 年国债ETF（511260）高于 60 日均线时余仓买国债ETF，线下退回短融（511360）计息，国债买卖同样计双边万五费用。",
        "- **收益与成交口径**：信号始终用全收益指数计算；ETF 上市后收益取固定那只 ETF 的复权日收益（含分红除权），上市前用同一全收益指数收益补齐。周五收盘出信号、下一交易日开盘价成交，单边万五按换手双边扣除；闲置资金按短融ETF（511360）日收益计息。",
        "- **当前信号（信号日 %s）**：主线 %s（得分 %.1f，20 主题第 %d，最大追赶分差 %.1f）｜ 闸门：%s（六维分 %.2f）→ %s。" % (
            d.get("eval_date", ""), cur["theme"], cur["theme_score"], cur.get("theme_rank", 1), cur.get("chase_gap", 0),
            cur.get("gate_label", "满仓"), cur.get("gate_score", 0), pos_txt),
        "- **回测（%s ~ %s）**：年化 %+.2f%% ｜ 夏普 %.2f ｜ 最大回撤 %.2f%% ｜ 卡玛 %.2f ｜ 最长水下 %d 交易日 ｜ 年单边换手 %.2f 倍。" % (
            d["start"], d["end"], m["cagr"], m["sharpe"], m["mdd"], m["calmar"], m["max_uw"], m["turnover"]),
    ]
    hg = d.get("hk_gate") or {}
    lines.append("- **港股准入开关当前状态**：点阵宽松信号 %s（点阵隐含明年末降息变动 %s bp，最近议息 %s %s）；港股标的仅在对应 ETF 上市满约 60 个交易日后可入选。" % (
        "开启" if hg.get("s1_on") else "关闭", hg.get("cut_y1_bp"), hg.get("meeting_date"), hg.get("meeting_action")))
    lines.append("- **网站**：http://localhost:8765/web/index.html#sector")
    write_md(os.path.join(out, "策略说明.md"), "本策略", lines)


def export_cta():
    d = load_js("cta.js", "cta")
    out = os.path.join(DESKTOP, FOLDERS["cta"])
    in_pool = [s for s in d["signals"] if s.get("in_pool") or s.get("weight")]
    save_json(os.path.join(out, "当前信号.json"), dict(asof=d["asof"], signals=d["signals"], blend_stats=d.get("blend_stats")))
    save_json(os.path.join(out, "模拟盘状态.json"),
              json.load(open(os.path.join(APP_DATA, "cta_paper_state.json"), encoding="utf-8")))
    save_csv(os.path.join(out, "品种信号明细.csv"), d["signals"])
    bt = d["backtest"]
    if isinstance(bt, dict):
        save_json(os.path.join(out, "回测业绩摘要.json"), bt)
    save_csv(os.path.join(out, "模拟盘成交记录.csv"), d["paper"].get("trades", []))
    save_csv(os.path.join(out, "模拟盘净值.csv"), d["paper"].get("history", []))
    write_md(os.path.join(out, "策略说明.md"), "CTA 商品趋势策略", [
        "- **规则**：多周期趋势三通道投票定方向（≥2 同向），结合基差（carry）与板块预算分配多空权重，波动率目标控制总风险；周定方向、日频调敞口，每日收盘定目标、下一交易日开盘成交，含移仓与双边万四成本。",
        "- **当前持仓品种数**：%d 只（数据截至 %s）。" % (len(in_pool), d["asof"]),
        "- **模拟盘净值**：%.4f（起始日 %s）。" % (d["paper"]["nav"], d["paper"]["start"]),
        "- **网站**：http://localhost:8765/web/index.html#cta",
    ])


def export_option():
    d = load_js("option.js", "option")
    out = os.path.join(DESKTOP, FOLDERS["option"])
    save_json(os.path.join(out, "当前信号.json"), dict(
        asof=d["asof"], monitors=d["monitors"], positions=d["positions"], pending=d["pending"], strat_defs=d.get("strat_defs", d.get("params", {}))))
    save_json(os.path.join(out, "模拟盘状态.json"), d["paper"])
    save_csv(os.path.join(out, "回测业绩摘要.csv"),
             [dict(strategy=k, **v) for k, v in d["stats"].items()])
    save_csv(os.path.join(out, "回测成交明细.csv"), d["trades"])
    write_md(os.path.join(out, "策略说明.md"), "股指期权策略（中证1000/沪深300 事件驱动）", [
        "- **规则**：短线急跌反弹（5日跌幅≤−6%）、急跌错杀修复（20日≤−12% 且 250日分位≤50%）、底部低虚值埋伏等触发式买方策略，固定小预算、次日成交（成本 2 元/张 + 单边 2.5% 盘口价差冲击）。",
        "- **当前持仓**：%d 笔；待执行：%d 笔（数据截至 %s）。" % (len(d["positions"]), len(d["pending"]), d["asof"]),
        "- **模拟盘净值**：%.4f（起始日 %s）。" % (d["paper"]["nav"], d["paper"]["start"]),
        "- **评估纪律**：每 20~30 笔平仓评估胜率与盈亏比，样本未满不调参。",
        "- **网站**：http://localhost:8765/web/index.html#option",
    ])


def export_intel():
    out = os.path.join(DESKTOP, FOLDERS["intel"])
    log_fp = os.path.join(out, "catalyst_log.csv")
    cols = ["date", "slot", "category", "title", "summary", "direction", "strength", "themes", "source_name", "source_url"]
    if not os.path.exists(log_fp):
        pd.DataFrame(columns=cols).to_csv(log_fp, index=False, encoding="utf-8-sig")
    if os.path.exists(os.path.join(WEB, "catalyst_pool.js")):
        cp = load_js("catalyst_pool.js", "catalyst_pool")
        save_csv(os.path.join(out, "主线观察池.csv"), cp["pool"])
        save_json(os.path.join(out, "观察池快照.json"), cp)
    write_md(os.path.join(out, "信息收集说明.md"), "信息收集与主线观察池说明", [
        "- **catalyst_log.csv**：结构化事件日志（date, slot[早报/晚报], category[宏观政策/产业政策/海外映射/企业家表态], title, summary, direction[+1/0/−1], strength[1~3], themes[分号分隔的20大主题名], source_name, source_url）。",
        "- **主线观察池.csv**：动量 Top5 主线 + 20 日相对强度 + 融资拥挤度 + 近 7/30 日催化热度 + 共振状态。",
        "- **去弱留强纪律**：不追日内消息、不同时分散持有 2~3 条主线；催化用于验证当前主线逻辑延续或识别证伪，统一在周五收盘评估执行（影子信号运行 4~8 周后再评估是否接入仓位）。",
    ])


def main():
    ensure_dirs()
    export_index()
    export_sector()
    export_cta()
    export_option()
    export_intel()
    print("桌面量化策略目录已同步 → %s" % DESKTOP)
    for k, sub in FOLDERS.items():
        n = len(os.listdir(os.path.join(DESKTOP, sub)))
        print("  %-24s %d 个文件/目录" % (sub, n))


if __name__ == "__main__":
    main()
