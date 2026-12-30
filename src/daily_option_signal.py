# -*- coding: utf-8 -*-
"""中证1000 MO 买 Call 策略（事件/连跌主腿 + 地量彩票腿 · 动态减仓）· 每日盘后信号扫描

用法（建议每个交易日 16:00 后运行，Tushare 日线与涨跌停统计发布后）：
  /usr/bin/python3 src/daily_option_signal.py                 # 增量更新行情与跌停数 + 重算 + 弹窗提醒
  /usr/bin/python3 src/daily_option_signal.py --no-update      # 不拉行情，直接用本地数据重算
  /usr/bin/python3 src/daily_option_signal.py --quiet          # 不弹 macOS 通知

只在「出现新的次日买入信号」时弹 macOS 通知（主腿年均约1.6次 + 彩票腿年均约1次，不做日常噪音提醒）。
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
    quiet = "--quiet" in sys.argv
    if not no_update:
        try:
            pro = ut.get_pro()
        except Exception as e:  # noqa: BLE001
            print("[警告] 无法获取 Tushare 连接，沿用本地缓存：%s" % str(e)[:80])
            pro = None
        if pro is not None:
            for label, fn in (("金融期权日线", ut.update_opt), ("指数收盘价", ut.update_index), ("涨跌停家数", ut.update_limit)):
                try:
                    print("[增量更新] %s ..." % label)
                    fn(pro)
                except Exception as e:  # noqa: BLE001
                    print("[警告] %s 更新失败，沿用本地缓存：%s" % (label, str(e)[:80]))

    print("[重算] 中证1000 MO 主腿+地量彩票双腿策略 ...")
    out = build_option.main()

    pos = out.get("positions", [])
    pend = out.get("pending", [])
    m = (out.get("monitors") or [{}])[0]

    print("\n" + "=" * 68)
    print(" 期权策略（事件博弈抄底 · 只买中证1000 Call）· 盘后报告（数据截至 %s）" % out["asof"])
    print("=" * 68)
    if pend:
        print("【明日待执行买入（信号已触发，直接买不等确认）】")
        for p in pend:
            print("  ▶ %s：%s %s × %d 手（参考价 %.1f 点，预算约 %s 元）"
                  % (p["strat"], p.get("exec_note", "次日收盘买入"), p["code"], p["lots"], p["px"], f"{p['budget']:,}"))
            print("    说明：%s" % p.get("note", ""))
    else:
        print("【明日待执行买入】无")
    if pos:
        print("【当前持仓】")
        for p in pos:
            print("  ● %s %s｜剩余 %d 手(原 %d 手)｜开仓 %s｜成本 %.1f → 最新 %.1f（%+.1f%%）｜预估总盈亏 %+.0f 元"
                  % (p["strat"], p["code"], p["lots"], p.get("lots_orig", p["lots"]), p["open_str"], p["entry_px"], p["last_px"], p.get("float_pct", 0.0), p["float_pnl"]))
            print("      跟踪规则：%s" % p.get("watch_note", "动态减仓"))
    else:
        print("【当前持仓】空仓")
    print("【触发条件距离（收盘确认 → 次日收盘直接买入，不等确认）】")
    print("  [主腿 5万/注] 10日涨跌 %+.2f%%（阈值 ≤−12%%，还差再跌 %.2f%%）｜跌停 %s 家（阈值 ≥500，数据 %s）"
          % (m.get("r10", 0.0), m.get("w_dist_pct", 0.0),
             int(m["ld_n"]) if m.get("ld_n") is not None else "—", m.get("ld_date") or "—"))
    vr = m.get("vol_ratio")
    print("  [彩票腿 1万/注] 250日分位 %.1f%%（阈 ≤5%%）｜20日涨跌 %+.2f%%（阈 ≤−5%%）｜量比(20日/250日均量) %s（阈 ≤0.78）%s"
          % (m.get("pct250", 0.0), m.get("r20", 0.0), ("%.3f" % vr) if vr is not None else "—",
             "｜⚠ 成交额缓存滞后暂不判定" if m.get("amt_lag") else ""))
    print("  综合状态：" + str(m.get("summary", "")))
    print("-" * 68)
    print(" 网页查看：http://localhost:8765/web/index.html#option")
    print("=" * 68)

    if pend and not quiet:
        notify_macos("期权抄底信号 · 明日买入",
                     "；".join("%s 次日收盘买 %s 约%d手（预算%g万）" % (p["strat"], p["code"], p["lots"], p.get("budget", 0) / 10000.0) for p in pend))


if __name__ == "__main__":
    main()
