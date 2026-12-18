# -*- coding: utf-8 -*-
"""从 Tushare 自动采集海外（华尔街见闻）与国内（新浪/同花顺/央视新闻联播）重大催化新闻。

输出：
  1. 桌面 量化策略/05_信息收集/raw_news/YYYY-MM-DD.json（当日候选池，供复盘与 LLM 精选）
  2. 自动追加高置信度条目到 量化策略/05_信息收集/catalyst_log.csv（按标题去重，单次上限 10 条）
"""
import json
import os
import re
import sys
from datetime import datetime, timedelta

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import update_tushare as ut  # noqa: E402
from select_etf import get_pro  # noqa: E402

INTEL_DIR = os.path.join(os.path.expanduser("~/Desktop/量化策略/05_信息收集"))
LOG_FP = os.path.join(INTEL_DIR, "catalyst_log.csv")
RAW_DIR = os.path.join(INTEL_DIR, "raw_news")

NOISE = ("交通管制", "黄历", "招聘", "债券发行", "基金招募", "说明书", "天气", "地震", "事故", "包裹炸弹",
         "立案", "续展", "许可证", "减持", "质押", "担保", "回购股份", "股东大会", "异动",
         "听证会", "传唤", "起诉", "调查", "问询", "可转债", "受理通知书", "批准通知书", "夜盘期货开盘",
         "三大指数", "翻绿", "翻红", "涨幅居前", "跌幅居前", "上涨个股", "下跌个股", "概念早盘", "板块走强",
         "板块拉升", "代言人", "明星", "客服", "RRP", "逆回购协议", "SpaceX", "星舰", "Starlink")

# 低重大性公关/营销/软稿（RavenPack Relevance & Materiality：非核心业务量价、业绩、产能或政策，直接剔除）
LOW_MATERIALITY = ("投放", "量价平衡", "前景依然向好", "品牌500强", "卓越级智能工厂", "荣获", "入选",
                   "专访", "框架协议", "增长空间", "正常商业安排", "高质量发展", "座谈会", "调研组")

# 概念穿透映射（不改变行业划分，只把跨行业产业链概念映射到关联主题，如机器人→机械装备+汽配+家电三花）
CONCEPTS = [
    ("机器人", ["机器人", "人形机器人", "Optimus", "减速器", "丝杠", "执行器", "灵巧手", "Figure AI"], "机械装备;汽车;家用电器"),
    ("AI算力", ["人工智能", "算力", "光模块", "CPO", "GPU", "HBM", "存储", "英伟达", "NVIDIA", "黄仁勋", "OpenAI", "美光", "台积电", "昇腾", "AI芯片"], "半导体电子;计算机软件"),
    ("创新药", ["创新药", "CXO", "药明", "百济", "恒瑞", "FDA", "医保谈判", "生物医药", "疫苗", "礼来", "诺和诺德"], "医药生物"),
    ("消费", ["白酒", "茅台", "五粮液", "乳制品", "食品饮料", "提振消费", "以旧换新", "家电补贴", "扩大内需"], "食品饮料;家用电器"),
    ("原油", ["OPEC", "欧佩克", "布伦特", "WTI", "原油价格", "天然气价格"], "石油石化"),
    ("黄金有色", ["央行购金", "黄金储备", "现货黄金", "金价", "碳酸锂", "稀土", "铜价", "锂矿"], "有色金属"),
    ("煤炭", ["动力煤", "焦煤", "焦炭", "煤炭价格", "煤炭市场"], "煤炭"),
    ("军工航天", ["军工", "国防", "商业航天", "低空经济", "大飞机"], "军工农业其他;机械装备"),
]

# (强触发关键词列表, 主题, 类别, 强度, 默认方向)；仅匹配标题，避免长文噪音
RULES = [
    (["国常会", "国务院常务会议", "中央经济工作会议", "中央政治局会议", "降准", "降息", "央行开展", "证监会："],
     "银行;非银金融", "宏观政策", 3, 1),
    (["美联储", "FOMC", "鲍威尔", "美国CPI", "美国PPI", "美国非农", "美国GDP", "联邦基金利率"],
     "", "海外映射", 3, 0),
    (["工信部", "发改委", "国资委"],
     "", "产业政策", 2, 1),
    (["马斯克", "Musk", "Optimus", "人形机器人", "Figure AI", "机器人出货"],
     "机械装备;汽车;家用电器", "企业家表态", 2, 1),
    (["黄仁勋", "英伟达", "NVIDIA", "OpenAI", "美光", "台积电", "AI芯片", "昇腾", "算力", "光模块"],
     "半导体电子;计算机软件", "海外映射", 2, 1),
    (["礼来", "诺和诺德", "辉瑞", "FDA", "创新药", "医保谈判", "药监局", "生物医药"],
     "医药生物", "海外映射", 2, 1),
    (["白酒", "茅台", "五粮液", "泸州老窖", "乳制品", "食品饮料"],
     "食品饮料", "产业政策", 2, 1),
    (["家电", "提振消费", "以旧换新", "扩大内需", "消费板块"],
     "食品饮料;家用电器;汽车", "产业政策", 2, 1),
    (["OPEC", "欧佩克", "布伦特原油", "WTI原油", "原油价格", "天然气价格"],
     "石油石化", "海外映射", 2, 0),
    (["央行购金", "黄金储备", "现货黄金", "金价"],
     "有色金属", "海外映射", 2, 0),
    (["碳酸锂", "稀土", "铜价", "锂矿"],
     "有色金属", "产业政策", 2, 0),
    (["动力煤", "焦煤", "焦炭", "煤炭价格", "煤炭市场"],
     "煤炭", "产业政策", 2, 0),
]

POS_WORDS = ("增长", "突破", "获批", "降息", "降准", "增持", "中标", "扩产", "创新高", "超预期", "利好", "支持", "鼓励", "投产", "签约", "回升", "稳定", "涨幅达", "上涨", "走高", "飙升")
NEG_WORDS = ("下跌", "暴跌", "制裁", "处罚", "违法", "亏损", "下修", "不及预期", "加息", "关税", "管制", "担忧", "净卖出", "走低", "承压", "缩减", "跌幅达", "下挫", "大幅下降")


def infer_dir(text, default):
    pos = sum(1 for w in POS_WORDS if w in text)
    neg = sum(1 for w in NEG_WORDS if w in text)
    if neg > pos:
        return -1
    if pos > neg:
        return 1
    return default


def match_rules(title, content):
    txt = re.sub(r"\s+", " ", title).strip()
    if (any(w in txt for w in NOISE) or any(w in txt for w in LOW_MATERIALITY)
            or len(txt) > 65 or txt.count("。") >= 2):
        return None
    for kws, themes, cat, strength, dft in RULES:
        hit = next((k for k in kws if k in txt), None)
        if not hit:
            continue
        if cat == "产业政策" and not themes:
            for cname, ckws, cthemes in CONCEPTS:
                if any(k in txt for k in ckws):
                    themes = cthemes
                    break
            for kw2, th2 in [("半导体", "半导体电子"), ("集成电路", "半导体电子"), ("芯片", "半导体电子"),
                             ("新能源", "新能源设备;汽车"), ("汽车", "汽车")]:
                if not themes and kw2 in txt:
                    themes = th2
                    break
        if not themes and cat == "产业政策":
            continue
        # 用概念穿透补全关联主题（如机器人事件自动纳入汽配与家电）
        for cname, ckws, cthemes in CONCEPTS:
            if any(k in txt for k in ckws):
                merged = list(dict.fromkeys((themes + ";" + cthemes).strip(";").split(";")))
                themes = ";".join(merged)
        direction = infer_dir(txt, dft)
        summary = re.sub(r"\s+", " ", (content or title)).strip()[:120]
        return dict(category=cat, title=title.strip()[:90], summary=summary,
                    direction=direction, strength=strength, themes=themes)
    return None


def flash_group(title):
    """同一品种日内反复播报的涨跌幅快讯只保留最新一条，避免催化热度被重复累加。"""
    if "WTI" in title or "布伦特" in title or "原油价格" in title:
        return "原油"
    for kw in ["现货黄金", "现货白银", "碳酸锂", "焦煤", "焦炭", "动力煤", "铜", "纳斯达克", "标普500"]:
        if kw in title and ("日内" in title or "涨超" in title or "跌超" in title or "中间价" in title):
            return kw
    return None


def main(backfill_days=7):
    os.makedirs(RAW_DIR, exist_ok=True)
    pro = get_pro()
    now = datetime.now()
    today = now.strftime("%Y-%m-%d")
    start_dt = (now - timedelta(days=backfill_days - 1)).replace(hour=0, minute=0, second=0)

    old = pd.read_csv(LOG_FP) if os.path.exists(LOG_FP) else pd.DataFrame()
    seen = set(old["title"].astype(str).str.strip()) if len(old) else set()

    fetched = []
    for src, label in [("wallstreetcn", "华尔街见闻"), ("sina", "新浪财经")]:
        df = ut.call(pro, "news", src=src, start_date=start_dt.strftime("%Y-%m-%d %H:%M:%S"),
                     end_date=now.strftime("%Y-%m-%d") + " 23:59:59")
        if df is not None and len(df):
            for _, r in df.iterrows():
                fetched.append(dict(dt=str(r.get("datetime", ""))[:10], src=label, title=str(r.get("title", "")),
                                    content=str(r.get("content", "")), url=""))
    mj = ut.call(pro, "major_news", start_date=now.strftime("%Y-%m-%d") + " 00:00:00",
                 end_date=now.strftime("%Y-%m-%d") + " 23:59:59")
    if mj is not None and len(mj):
        for _, r in mj.iterrows():
            fetched.append(dict(dt=str(r.get("pub_time", ""))[:10], src=str(r.get("src", "长篇新闻")),
                                title=str(r.get("title", "")), content=str(r.get("title", "")), url=str(r.get("url", ""))))
    cctv = ut.call(pro, "cctv_news", date=now.strftime("%Y%m%d"))
    if cctv is not None and len(cctv):
        for _, r in cctv.iterrows():
            fetched.append(dict(dt=today, src="央视新闻联播", title=str(r.get("title", "")),
                                content=str(r.get("content", "")), url=""))

    candidates = []
    for item in fetched:
        m = match_rules(item["title"], item["content"])
        if m:
            item.update(m)
            candidates.append(item)

    def prio(c):
        return (c["strength"], c["src"] in ("华尔街见闻", "央视新闻联播"), c["dt"])
    candidates.sort(key=prio, reverse=True)
    added = []
    prefixes = set(t[:16] for t in seen)
    seen_flash = set()
    theme_quota = {}
    for c in candidates:
        if c["title"] in seen or c["title"][:16] in prefixes:
            continue
        fg = flash_group(c["title"])
        if fg:
            key = (c["dt"], fg)
            if key in seen_flash:
                continue
            seen_flash.add(key)
        # 单主题单次最多 3 条，防止单一宏观/产业刷屏挤掉其他主线
        tkeys = tuple(c["themes"].split(";")) if c["themes"] else ("MACRO",)
        if any(theme_quota.get(t, 0) >= 3 for t in tkeys):
            continue
        for t in tkeys:
            theme_quota[t] = theme_quota.get(t, 0) + 1
        seen.add(c["title"])
        prefixes.add(c["title"][:16])
        row = dict(date=c["dt"], slot="自动", category=c["category"], title=c["title"], summary=c["summary"],
                   direction=c["direction"], strength=c["strength"], themes=c["themes"],
                   source_name=c["src"], source_url=c["url"])
        added.append(row)
        if len(added) >= 24:
            break

    if added:
        all_df = pd.concat([old, pd.DataFrame(added)], ignore_index=True)
        all_df.to_csv(LOG_FP, index=False, encoding="utf-8-sig")
    json.dump(candidates[:80], open(os.path.join(RAW_DIR, today + ".json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("新闻采集完成（回溯 %d 天）：抓取 %d 条，命中规则 %d 条，新增入库 %d 条" % (
        backfill_days, len(fetched), len(candidates), len(added)))
    for r in added[:5]:
        print("  + [%s] %s (%s)" % (r["category"], r["title"], r["source_name"]))


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        print("[warn] 缺少 Tushare 凭证，跳过新闻自动采集（沿用现有 catalyst_log.csv）。")
    except Exception as e:  # noqa: BLE001
        print("[warn] 新闻自动采集失败（不影响策略重算）：%s" % str(e)[:120])
