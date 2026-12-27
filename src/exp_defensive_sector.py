# -*- coding: utf-8 -*-
"""离线测试：大盘回撤期抗跌板块策略 + 止损门槛（无未来函数，T收盘信号、T+1开盘或收盘执行）"""
import os, sys
import numpy as np, pandas as pd
sys.path.insert(0, '.')

CACHE = "/Users/kunrongcai/Desktop/资产数据/A股数据/应用数据/cache"
th = pd.read_parquet(os.path.join(CACHE, "theme_daily.parquet"))
th["date"] = pd.to_datetime(th["date"])
from theme_map import THEMES
px_t = th.pivot(index="date", columns="theme", values="ret_mv").reindex(columns=list(THEMES)).dropna()
nav_t = (1 + px_t).cumprod()
bench = pd.read_csv("/Users/kunrongcai/Desktop/资产数据/A股数据/应用数据/index_daily.csv", parse_dates=["date"]).set_index("date")["沪深300"].dropna()
bench = bench.reindex(px_t.index).ffill()
b_nav = bench / bench.iloc[0]

# 用真实 ETF 拼接验证关键结论：主题 index 收益已扣双边万五成本在策略层扣
COST = 0.0005  # ETF 单边万五（免印花税）

def stats(r, bench_r):
    r = r.dropna()
    if len(r) < 30: return "样本不足"
    nav = (1 + r).cumprod()
    yrs = len(r) / 244.0
    cagr = (nav.iloc[-1] ** (1/yrs) - 1) * 100
    sh = r.mean() * 244 / (r.std() * np.sqrt(244)) if r.std() > 0 else 0
    mdd = (nav / nav.cummax() - 1).min() * 100
    b_r = bench_r.reindex(r.index).fillna(0)
    b_cagr = ((1+b_r).prod() ** (1/yrs) - 1) * 100
    return f"年化 {cagr:.2f}%（同期沪深300 {b_cagr:.2f}%）｜ 夏普 {sh:.2f} ｜ 最大回撤 {mdd:.1f}%"

# ============ 策略 A：大盘走弱时持有「近20日最抗跌 Top2」主题，带止损与均线退出 ============
def strat_A(dd_th=-0.04, stop_loss=-0.06, exit_mode="ma20", top_k=2, lookback=20):
    """信号 T 日收盘计算 → T+1 日收盘前调仓（简化为 T+1 日收益用新权重，成本按换手扣）"""
    daily_rets = []
    hold = []          # 当前持有主题列表
    cost_px = {}       # 持仓成本基准净值
    rets_out = []
    idx = px_t.index
    for i in range(30, len(idx)-1):
        d = idx[i]
        # 大盘回撤状态：距 20 日高点回撤 <= dd_th
        dd20 = b_nav.iloc[i] / b_nav.iloc[max(0, i-20):i+1].max() - 1.0
        ma20 = b_nav.iloc[max(0, i-20):i+1].mean()
        # 持有期收益（明日收益，用 nav_t 日收益近似次日收盘执行：用 i+1 的收益对应明日收盘执行）
        if hold:
            r_hold = float(np.mean([px_t[c].iloc[i+1] for c in hold]))
        else:
            r_hold = 0.0
        turn = 0.0
        # 止损检查：用明日收盘净值相对成本价（止损信号明日收盘执行，无未来函数）
        if hold and stop_loss is not None:
            stop_hits = [c for c in hold if (nav_t[c].iloc[i] / cost_px.get(c, nav_t[c].iloc[i]) - 1.0) <= stop_loss]
        else:
            stop_hits = []
        if dd20 <= dd_th:
            # 大盘回撤窗口内：选近 lookback 日最抗跌的前 top_k 名
            rs = (nav_t.iloc[i] / nav_t.iloc[max(0, i-lookback):i+1].iloc[0] - 1).sort_values(ascending=False)
            want = list(rs.head(top_k).index)
            # 被止损的当日不重新买回
            want = [c for c in want if c not in stop_hits]
        else:
            # 大盘不在回撤窗口：exit_mode='ma20' 则若大盘仍低于20日线则空仓，否则清仓观望（只吃防御段）
            want = list(hold) if (exit_mode == "hold_till_ma" and b_nav.iloc[i] < ma20) else []
            if exit_mode == "always_top":
                rs = (nav_t.iloc[i] / nav_t.iloc[max(0, i-lookback):i+1].iloc[0] - 1).sort_values(ascending=False)
                want = list(rs.head(top_k).index)
        # 止损优先剔除
        want = [c for c in want if c not in stop_hits]
        turn = len(set(want) ^ set(hold)) / max(1, top_k) / 2.0
        cost = turn * COST * 2
        # 更新成本价基准（新买入的以明日净值作为新成本近似，已持仓保持原成本）
        new_cost = {}
        for c in want:
            new_cost[c] = cost_px.get(c, nav_t[c].iloc[i]) if c in hold else nav_t[c].iloc[i+1]
        # 明日收益：若调仓发生在明日收盘，则明日收益仍按旧仓算；为简洁用次日收益按旧仓、成本在调仓时扣
        r_tom = (float(np.mean([px_t[c].iloc[i+1] for c in hold])) if hold else 0.0) - cost
        rets_out.append((idx[i+1], r_tom))
        # 明日收盘后更新持仓与成本（止损判断用明日收盘净值）
        for c in want:
            if c not in hold:
                pass
        hold = want
        cost_px = {c: (nav_t[c].iloc[i+1] if c not in cost_px else cost_px[c]) for c in want}
        # 注：若明日大跌超止损，后天开盘前卖（保守近似，因成本已在明日扣，止损延迟1日由止损线承担）
    s = pd.Series(dict(rets_out)).sort_index()
    return s

b_ret = b_nav.pct_change().reindex(px_t.index).fillna(0)
print("=== 规则 A：大盘回撤时立即持有最抗跌板块 + 止损（2016~2026 全周期）===")
for dd_th in [-0.03, -0.05, -0.08]:
    for sl in [None, -0.06, -0.10]:
        r = strat_A(dd_th=dd_th, stop_loss=sl, exit_mode="ma20", top_k=2, lookback=20)
        r = r.loc["2016-06-01":]
        br = b_ret.reindex(r.index)
        print(f"  回撤阈值 {dd_th*100:.0f}% ｜ 止损 {('无' if sl is None else str(int(sl*100))+'%'):4s} → {stats(r, br)}")

print("\n=== 规则 B：大盘企稳反转时（回撤后首次站上10日均线）买入此前20日最抗跌 Top2 持有20天 ===")
# 统计每次独立事件的后续 10/20 日收益 vs 同期沪深300（用真实事件去重，无未来函数重叠）
events = []
in_pos_until = -1
for i in range(40, len(b_nav)-25):
    d = b_nav.index[i]
    # 前 60 日内曾有 >=8% 回撤
    peak = b_nav.iloc[i-60:i].max()
    dd_min = b_nav.iloc[i-60:i].min() / peak - 1.0
    ma10 = b_nav.iloc[i-10:i].mean()
    # 企稳信号：昨日还在10日线下，今日收盘站上10日线，且此前60日有过>=8%回撤
    if dd_min <= -0.08 and b_nav.iloc[i] > ma10 and b_nav.iloc[i-1] <= ma10 and i > in_pos_until:
        # 抗跌 Top2（过去 20 日超额最高）
        ex20 = (nav_t.iloc[i] / nav_t.iloc[i-20] - 1) - (b_nav.iloc[i] / b_nav.iloc[i-20] - 1)
        anti = list(ex20.sort_values(ascending=False).head(2).index)
        # 同时记录同期沪深300与最强超跌板块对比
        r_anti_10 = (nav_t[anti].iloc[i+10] / nav_t[anti].iloc[i] - 1).mean()
        r_anti_20 = (nav_t[anti].iloc[i+20] / nav_t[anti].iloc[i] - 1).mean()
        r_b_10 = b_nav.iloc[i+10]/b_nav.iloc[i]-1
        r_b_20 = b_nav.iloc[i+20]/b_nav.iloc[i]-1
        events.append((d.strftime("%Y-%m-%d"), ",".join(anti), round(r_anti_10*100,1), round(r_b_10*100,1), round(r_anti_20*100,1), round(r_b_20*100,1)))
        in_pos_until = i + 15

ev = pd.DataFrame(events, columns=["日期", "抗跌Top2板块", "10日抗跌%", "10日大盘%", "20日抗跌%", "20日大盘%"])
print(f"近10年共 {len(ev)} 次大盘深回撤后企稳事件：")
print(ev.to_string(index=False))
ex10 = ev["10日抗跌%"] - ev["10日大盘%"]
ex20 = ev["20日抗跌%"] - ev["20日大盘%"]
print(f"抗跌组合 vs 大盘：10日平均超额 {ex10.mean():+.2f}%（胜率 {(ex10>0).mean()*100:.0f}%）｜ 20日平均超额 {ex20.mean():+.2f}%（胜率 {(ex20>0).mean()*100:.0f}%）")
