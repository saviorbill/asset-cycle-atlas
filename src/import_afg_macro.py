# -*- coding: utf-8 -*-
"""AFG 中国宏观数据（Datayes 导出日历轴表，含增量合并工作表）→ 应用数据/afg_macro_monthly.csv

来源为 Datayes 导出的日历轴拼盘（日频行、月度指标按发布日落值）。本脚本：
1. 逐列提取非空点 → 重采样为月末值（月频）
2. 只保留六维候选所需列（M1/M2、社融结构、PPI 双轨、PMI、增长、利率）
3. 输出干净月频宽表，供 build_factor_factory.py 构建候选因子
文件优先级：AFG中国宏观数据_merged.xlsx（历史+月度增量合并工作表）→ 桌面 ~/Desktop/AFG中国宏观数据.xls
→ 资产数据/A股-宏观数据/AFG中国宏观数据.xls（原始主表备份）。
失败时保留旧文件，不阻断 run.py。
"""
import os
import sys

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import APP_DATA  # noqa: E402

_AFG_DIR = os.path.expanduser("~/Desktop/资产数据/A股-宏观数据")
_CANDIDATES = [
    os.path.join(_AFG_DIR, "AFG中国宏观数据_merged.xlsx"),
    os.path.expanduser("~/Desktop/AFG中国宏观数据.xls"),
    os.path.join(_AFG_DIR, "AFG中国宏观数据.xls"),
]
SRC = next((p for p in _CANDIDATES if os.path.exists(p)), _CANDIDATES[0])
OUT = os.path.join(APP_DATA, "afg_macro_monthly.csv")

KEEP = {
    "GDP:不变价:当季同比": "gdp_yoy",
    "制造业PMI": "pmi_mfg",
    "非制造业PMI:服务业": "pmi_svc",
    "工业增加值:当月同比": "ind_yoy",
    "固定资产投资完成额:当月同比": "fai_yoy",
    "社会消费品零售总额:当月同比": "retail_yoy",
    "出口金额(美元):当月同比": "exp_yoy",
    "进口金额(美元):当月同比": "imp_yoy",
    "贸易差额(美元):当月值": "trade_bal",
    "PPI:全部工业品:当月同比": "ppi_yoy",
    "PPIRM:当月同比": "ppirm_yoy",
    "CPI:当月同比": "cpi_yoy",
    "CPI:不包括食品和能源(核心CPI):当月同比": "corecpi_yoy",
    "金融机构:新增人民币贷款:当月值": "loan_new",
    "金融机构:人民币:各项贷款余额:同比": "loan_bal_yoy",
    "社会融资规模增量:当月同比": "sf_yoy",
    "社会融资规模增量:人民币贷款:当月值": "sf_loan",
    "社会融资规模增量:企业债券融资:当月值": "sf_bond",
    "社会融资规模增量:政府债券:当月值": "sf_gov",
    "货币供应量:M1:同比": "m1_yoy",
    "货币供应量:M2:同比": "m2_yoy",
    "SHIBOR:隔夜": "shibor_on",
    "贷款市场报价利率(LPR):1年": "lpr1y",
    "贷款市场报价利率(LPR):5年": "lpr5y",
    "存款准备金率:大型金融机构": "rrr_big",
    "存款准备金率:中小型金融机构": "rrr_sml",
}


def main():
    if not os.path.exists(SRC):
        print("[warn] 未找到 %s，保留旧文件（手动更新时重新导出覆盖即可）" % SRC)
        return
    d = pd.read_excel(SRC, header=1)
    d = d.rename(columns={d.columns[0]: "date"})
    d["date"] = pd.to_datetime(d["date"], errors="coerce")
    d = d.dropna(subset=["date"]).set_index("date").sort_index()
    out = pd.DataFrame(index=pd.date_range(d.index.min(), d.index.max(), freq="ME"))
    miss = []
    for cn, en in KEEP.items():
        if cn not in d.columns:
            miss.append(cn)
            continue
        s = pd.to_numeric(d[cn], errors="coerce").dropna()
        if not len(s):
            miss.append(cn)
            continue
        if en == "shibor_on":
            out[en] = s.resample("ME").mean()      # 日频利率取月均值
        else:
            out[en] = s.resample("ME").last()      # 月频/季频指标取月末落值
    out.index.name = "date"
    out.to_csv(OUT)
    print("AFG 宏观月频 → %s（%d 个月，%s → %s；缺失列：%s）" %
          (OUT, len(out), out.index.min().date(), out.index.max().date(),
           "、".join(miss) if miss else "无"))


if __name__ == "__main__":
    main()
