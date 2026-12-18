# -*- coding: utf-8 -*-
"""39 个细分赛道 & 20 大主题行业划分全面审计（只读，不改策略）。

1. 20 大主题：检查 110 个同花顺行业是否有遗漏、错分（如电器仪表归半导体电子、三花智控归家电）。
2. 39 个细分赛道：
   - 赛道之间的行业重叠（完全相同的收益代理或高权重重叠）；
   - 对照实盘 ETF 跟踪指数的最新成分权重（Tushare index_weight），计算同花顺行业篮子对真实指数权重的覆盖率，
     列出覆盖率 <75% 的赛道及缺失的核心行业与代表股。
"""
import os
import sys

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR, CACHE_DIR  # noqa: E402
from theme_map import THEME_MAP, industry_to_theme  # noqa: E402
import build_sector_strat as B  # noqa: E402
import update_tushare as ut  # noqa: E402
from select_etf import get_pro  # noqa: E402

# GROUP_ETF 默认代码 → 主流跟踪指数代码（用于权重覆盖审计）
ETF_INDEX = {
    "159516.SZ": "931743.CSI",   # 半导体材料设备
    "159995.SZ": "980017.CNI",   # 国证半导体芯片
    "515880.SH": "931160.CSI",   # 全指通信设备
    "159819.SZ": "930713.CSI",   # 人工智能主题
    "159852.SZ": "930601.CSI",   # 软件服务
    "512720.SH": "930651.CSI",   # 计算机主题
    "159732.SZ": "980030.CNI",   # 消费电子
    "562500.SH": "H30590.CSI",   # 中证机器人
    "159992.SZ": "931152.CSI",   # 创新药产业
    "512170.SH": "399989.SZ",    # 中证医疗
    "512010.SH": "000913.SH",    # 300医药
    "512690.SH": "399987.SZ",    # 中证酒
    "159151.SZ": "H30192.CSI",   # 全指食品
    "159928.SZ": "000932.SH",    # 主要消费
    "159766.SZ": "930633.CSI",   # 旅游主题
    "159869.SZ": "930901.CSI",   # 动漫游戏
    "512980.SH": "399971.SZ",    # 中证传媒
    "159996.SZ": "930697.CSI",   # 全指家电
    "515030.SH": "399976.SZ",    # 新能源车
    "159755.SZ": "980032.CNI",   # 新能源车电池
    "515790.SH": "931151.CSI",   # 光伏产业
    "516160.SH": "399808.SZ",    # 中证新能
    "159611.SZ": "H30199.CSI",   # 全指电力公用事业
    "515220.SH": "399998.SZ",    # 中证煤炭
    "515210.SH": "930606.CSI",   # 中证钢铁
    "516150.SH": "930598.CSI",   # 稀土产业
    "512400.SH": "000819.SH",    # 申万有色金属
    "561360.SH": "H30198.CSI",   # 油气产业
    "159870.SZ": "000813.SH",    # 细分化工
    "159745.SZ": "931009.CSI",   # 全指建筑材料
    "516950.SH": "930608.CSI",   # 中证基建
    "512200.SH": "931775.CSI",   # 全指房地产
    "512800.SH": "399986.SZ",    # 中证银行
    "512880.SH": "399975.SZ",    # 全指证券公司
    "512070.SH": "000849.SH",    # 非银金融
    "512660.SH": "399967.SZ",    # 中证军工
    "159865.SZ": "930707.CSI",   # 畜牧养殖
    "560280.SH": "931752.CSI",   # 工程机械主题
    "516910.SH": "930716.CSI",   # 现代物流
}


def main():
    sb = pd.read_csv(os.path.join(DATA_DIR, "stock_basic_all.csv"))
    print("=== 1. 20 大主题行业覆盖 ===")
    inds = sb["industry"].dropna().unique()
    missing = sorted(set(inds) - set(ind for il in THEME_MAP.values() for ind in il))
    na_stk = sb[sb["industry"].isna()]
    print("同花顺行业总数 %d ｜ 未映射行业: %s ｜ 无行业个股 %d 只" % (len(inds), missing, len(na_stk)))

    print("\n=== 2. 39 个细分赛道主题归属与重叠 ===")
    for g, th in B.SUB_TO_THEME.items():
        inds_g = B.GROUP_TO_IND[g]
        ths_set = set(industry_to_theme(i) for i in inds_g)
        if len(ths_set) > 1 or th is None:
            print("  [跨主题] %s → %s (行业: %s)" % (g, sorted(ths_set), inds_g))
    rev = {}
    for g, il in B.GROUP_TO_IND.items():
        key = tuple(sorted(il))
        rev.setdefault(key, []).append(g)
    for k, gs in rev.items():
        if len(gs) > 1:
            print("  [完全同质] %s 共用行业 %s（ETF上市前信号完全相同）" % ("/".join(gs), list(k)))

    print("\n=== 3. 对照实盘 ETF 基准指数权重的行业覆盖率 ===")
    pro = get_pro()
    cache_fp = os.path.join(CACHE_DIR, "etf_benchmark_weights.parquet")
    if os.path.exists(cache_fp):
        w_all = pd.read_parquet(cache_fp)
    else:
        w_all = pd.DataFrame()
    sb_idx = sb.set_index("ts_code")
    rows = []
    for g, (label, etf_code) in B.GROUP_ETF.items():
        icode = ETF_INDEX.get(etf_code)
        if not icode:
            continue
        sub_w = w_all[w_all["index_code"] == icode] if len(w_all) else pd.DataFrame()
        if sub_w.empty:
            df = ut.call(pro, "index_weight", index_code=icode, start_date="20261001", end_date="20261218")
            if df is not None and len(df):
                df = df[df["trade_date"] == df["trade_date"].max()].copy()
                df["index_code"] = icode
                w_all = pd.concat([w_all, df], ignore_index=True)
                w_all.to_parquet(cache_fp, index=False)
                sub_w = df
        if sub_w.empty:
            print("  %-8s %-10s 指数 %s 未取到权重" % (g, etf_code, icode))
            continue
        sub_w["ind"] = sub_w["con_code"].map(sb_idx["industry"])
        sub_w["stk_name"] = sub_w["con_code"].map(sb_idx["name"])
        cov_inds = B.GROUP_TO_IND[g]
        total_w = sub_w["weight"].sum()
        hit_w = sub_w[sub_w["ind"].isin(cov_inds)]["weight"].sum()
        cov = hit_w / total_w * 100
        ind_dist = sub_w.groupby("ind")["weight"].sum().sort_values(ascending=False)
        top_miss = sub_w[~sub_w["ind"].isin(cov_inds)].sort_values("weight", ascending=False).head(3)
        miss_txt = "、".join("%s(%s %.1f%%)" % (r["stk_name"], r["ind"], r["weight"]) for _, r in top_miss.iterrows())
        flag = "OK" if cov >= 75 else ("偏低" if cov >= 50 else "★严重缺失")
        print("  %-8s %-10s 覆盖 %5.1f%% [%s] 篮子=%s" % (g, etf_code, cov, flag, cov_inds))
        if cov < 85:
            print("      指数行业分布: %s" % ", ".join("%s %.0f%%" % (k, v) for k, v in ind_dist.head(6).items()))
            print("      漏掉权重股: %s" % miss_txt)
        rows.append(dict(group=g, etf=etf_code, index=icode, coverage=round(cov, 1), inds="/".join(cov_inds), missing=miss_txt))
    pd.DataFrame(rows).to_csv(os.path.join(CACHE_DIR, "sector_mapping_audit.csv"), index=False, encoding="utf-8-sig")


if __name__ == "__main__":
    main()
