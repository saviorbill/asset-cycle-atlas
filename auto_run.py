# -*- coding: utf-8 -*-
"""收盘后自动更新（电脑开着即补齐，不依赖固定钟点）：

触发方式：由 launchd 每 15 分钟唤醒一次 + 每次登录/开机唤醒一次。
执行条件（全部满足才真正运行，否则秒退，几乎零成本）：
  1. 当前时间 ≥ 15:30（A股收盘且行情已入库）；
  2. 今天是沪深交易日（读 Tushare trade_cal；接口不可用时回退本地交易日历）；
  3. 今天的成功哨兵（validation/.last_auto_run）尚未写入；
  4. 无其他更新进程持锁（fcntl 非阻塞文件锁）。
"""
import fcntl
import os
import subprocess
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR, CACHE_DIR  # noqa: E402

PY = "/usr/bin/python3"
VAL = os.path.join(DATA_DIR, "validation")
SENTINEL = os.path.join(VAL, ".last_auto_run")
LOG = os.path.join(VAL, "auto_run.log")
LOCK = os.path.join(VAL, ".auto_run.lock")


def log(msg):
    os.makedirs(VAL, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write("[%s] %s\n" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg))


def load_env():
    env = os.environ.copy()
    fp = os.path.expanduser("~/.ashare_env")
    if os.path.exists(fp):
        for line in open(fp, encoding="utf-8"):
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            line = line.replace("export ", "", 1)
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def is_trade_day(env):
    today = datetime.now().strftime("%Y%m%d")
    try:
        import tushare as ts
        pro = ts.pro_api(env.get("TUSHARE_TOKEN", "").strip())
        url = env.get("TUSHARE_API_URL", "").strip()
        if url:
            pro._DataApi__http_url = url
        df = pro.trade_cal(exchange="SSE", start_date=today, end_date=today)
        if df is not None and len(df):
            return int(df.iloc[0]["is_open"]) == 1
    except Exception as e:
        log("交易日历接口不可用，回退本地日历：%s" % str(e)[:80])
    local = os.path.join(DATA_DIR, "ml_data", "trade_cal", "trade_cal_%s.parquet" % today[:4])
    if os.path.exists(local):
        import pandas as pd
        cal = pd.read_parquet(local)
        col = "cal_date" if "cal_date" in cal.columns else cal.columns[1]
        op = "is_open" if "is_open" in cal.columns else cal.columns[2]
        row = cal[cal[col].astype(str) == today]
        if len(row):
            return int(row.iloc[0][op]) == 1
    return datetime.now().weekday() < 5


def main():
    now = datetime.now()
    if (now.hour, now.minute) < (15, 30):
        return
    today = now.strftime("%Y-%m-%d")
    if os.path.exists(SENTINEL) and open(SENTINEL, encoding="utf-8").read().strip() == today:
        return

    os.makedirs(VAL, exist_ok=True)
    with open(LOCK, "w") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return
        env = load_env()
        if not is_trade_day(env):
            log("%s 非交易日，跳过" % today)
            return

        log("开始：%s" % today)
        r = subprocess.run([PY, os.path.join(ROOT, "src", "update_tushare.py"), "all"],
                           cwd=ROOT, env=env, capture_output=True, text=True)
        if r.returncode != 0:
            log("数据更新失败（沿用现有数据）：%s" % (r.stderr or r.stdout)[-300:])
        else:
            tail = [ln for ln in (r.stdout or "").splitlines() if ln.strip()][-3:]
            log("数据更新完成：%s" % " ｜ ".join(tail))

        r = subprocess.run([PY, os.path.join(ROOT, "run.py")],
                           cwd=ROOT, env=env, capture_output=True, text=True)
        if r.returncode != 0:
            log("重算失败：%s" % (r.stderr or r.stdout)[-500:])
            return

        with open(SENTINEL, "w", encoding="utf-8") as f:
            f.write(today)
        log("完成：%s" % today)


if __name__ == "__main__":
    main()
