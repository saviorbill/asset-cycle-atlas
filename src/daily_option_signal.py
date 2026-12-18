# -*- coding: utf-8 -*-
"""股指期权股指期权策略（一种策略、三种触发） · 每日盘后一键信号扫描

用法（建议每个交易日 16:00 后运行，Tushare 结算价更新完毕后）：
  /usr/bin/python3 src/daily_option_signal.py            # 更新行情 + 重算 + 打印信号
  /usr/bin/python3 src/daily_option_signal.py --no-update # 不拉行情，直接用本地数据重算

输出：当前持仓、明日待执行买卖指令、指数距离触发阈值的距离；触发新信号时弹出 macOS 通知。
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import build_option  # noqa: E402
import update_tushare as ut  # noqa: E402


def notify_macos(title, msg):
    try:
        safe_t = title.replace('"', "'")
        safe_m = msg.replace('"', "'")
        subprocess.run(["osascript", "-e", f'display notification "{safe_m}" with title "{safe_t}"'],
                       check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def main():
    no_update = "--no-update" in sys.argv
    if not no_update:
        print("[1/2] 增量更新金融期权日线（按交易所分别拉取）...")
        try:
            ut.update_opt(ut.get_pro())
        except Exception as e:  # noqa: BLE001
            print("[警告] 行情更新失败，沿用本地缓存：%s" % str(e)[:80])
    print("[2/2] 重算股指期权策略与三种触发信号...")
    out = build_option.main()

    pos = out.get("positions", [])
    pend = out.get("pending", [])
    mons = out.get("monitors", [])

    print("\n" + "=" * 68)
    print(" 股指期权股指期权策略 · 盘后信号报告（数据截至 %s）" % out["asof"])
    print("=" * 68)
    if pend:
        print("【明日待执行买入】")
        for p in pend:
            print("  ▶ %s：买入 %s × %d 手（参考价 %.1f 点，预算约 %s 元）"
                  % (p["strat"], p["code"], p["lots"], p["px"], f"{p['budget']:,}"))
    else:
        print("【明日待执行买入】无")
    if pos:
        print("【当前持仓】")
        for p in pos:
            print("  ● %s %s × %d 手｜开仓 %s｜成本 %.1f → 最新 %.1f｜浮盈 %+.0f 元"
                  % (p["strat"], p["code"], p["lots"], p["open_str"], p["entry_px"], p["last_px"], p["float_pnl"]))
    else:
        print("【当前持仓】空仓")
    print("【指数监控（距离触发阈值）】")
    for m in mons:
        reb = "已触发" if m["reb_fire"] else "未触发（再跌 %.2f%% 触发）" % max(0.0, m["dist_reb"])
        lot = "已触发" if m["lot_fire"] else ("分位差 %.1f%%" % max(0.0, m["pct250"] - 5.0) if m["r20"] <= -5 else "未触发")
        fix = "已触发" if m.get("fix_fire") else ("再跌 %.2f%% 触发" % max(0.0, m["r20"] + 12.0) if m["pct250"] <= 50 else "未触发")
        oh = "｜⚠ 高位红线回避" if m.get("overheat") else ""
        print("  %-5s 收盘 %8.1f｜5日 %+6.2f%% [触发一:%s]｜20日 %+6.2f%% [触发二:%s]｜250日分位 %4.1f%% [触发三:%s]%s"
              % (m["name"], m["close"], m["r5"], reb, m["r20"], fix, m["pct250"], lot, oh))
    print("-" * 68)
    print(" 网页查看买卖点全景图：http://localhost:8765/web/index.html#option")
    print("=" * 68)

    if pend:
        notify_macos("期权策略 · 明日买入信号", "；".join("%s %s %d手" % (p["strat"], p["code"], p["lots"]) for p in pend))
    elif pos:
        notify_macos("期权策略 · 持仓跟踪", "；".join("%s 浮盈 %+d 元" % (p["code"], p["float_pnl"]) for p in pos))


if __name__ == "__main__":
    main()
