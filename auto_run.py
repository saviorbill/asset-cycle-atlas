# -*- coding: utf-8 -*-
"""周六网站数据自动更新（只更新网站数据，不出周报；用户提前手动更新过则跳过）。

触发方式：沿用 launchd 每 15 分钟唤醒一次 + 每次登录/开机唤醒一次（唤醒后很快就能自动跑上）。
执行条件（全部满足才真正运行，否则秒退）：
  1. 今天是周六（weekday == 5，周六任意时段，无需等 15:30）；
  2. 本周五以来尚未更新过（`validation/.last_auto_run` 记录的日期 < 本周五日期）：
     - 若用户周五晚或周六白天提前手动更新（手动更新成功后统一把当天日期写入 `.last_auto_run`），
       记录日期 ≥ 本周五，本任务自动跳过；
     - 周六自动任务成功跑完后写入今天日期，后续唤醒/定时唤醒在同一周六不再重复执行。
  3. 无其他更新进程持锁（fcntl 非阻塞文件锁）。

更新内容：update_tushare.py all + run.py --site-only（跳过周报 build_weekly_report 与公众号版 build_mp_report）。
"""
import fcntl
import os
import subprocess
import sys
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import DATA_DIR  # noqa: E402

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


def should_run(now, last_stamp):
    """周六且本周五以来未更新过才执行；last_stamp 为 YYYY-MM-DD 字符串或 None。"""
    if now.weekday() != 5:
        return False
    this_friday = (now - timedelta(days=1)).strftime("%Y-%m-%d")
    if last_stamp and last_stamp.strip() >= this_friday:
        return False
    return True


def main():
    now = datetime.now()
    if now.weekday() != 5:
        return
    last_stamp = open(SENTINEL, encoding="utf-8").read().strip() if os.path.exists(SENTINEL) else None
    if not should_run(now, last_stamp):
        return

    os.makedirs(VAL, exist_ok=True)
    with open(LOCK, "w") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return
        # 拿锁后再复核一次，防并发重复
        last_stamp = open(SENTINEL, encoding="utf-8").read().strip() if os.path.exists(SENTINEL) else None
        if not should_run(datetime.now(), last_stamp):
            return

        env = load_env()
        today = datetime.now().strftime("%Y-%m-%d")
        log("周六网站数据自动更新开始：%s" % today)
        r = subprocess.run([PY, os.path.join(ROOT, "src", "update_tushare.py"), "all"],
                           cwd=ROOT, env=env, capture_output=True, text=True)
        if r.returncode != 0:
            log("原始数据更新异常（沿用本地数据继续重算）：%s" % (r.stderr or r.stdout)[-300:])
        else:
            tail = [ln for ln in (r.stdout or "").splitlines() if ln.strip()][-2:]
            log("原始数据更新完成：%s" % " ｜ ".join(tail))

        rq = subprocess.run([PY, os.path.join(ROOT, "src", "update_qdii.py")],
                            cwd=ROOT, env=env, capture_output=True, text=True)
        if rq.returncode == 0:
            log("QDII 增量更新完成：" + [ln for ln in (rq.stdout or "").splitlines() if ln.strip()][-1])
        else:
            log("QDII 增量更新跳过（沿用本地 QDII 缓存）：%s" % (rq.stderr or rq.stdout)[-200:])

        r = subprocess.run([PY, os.path.join(ROOT, "run.py"), "--site-only"],
                           cwd=ROOT, env=env, capture_output=True, text=True)
        if r.returncode != 0:
            log("网站数据重算失败（不写完成哨兵）：%s" % (r.stderr or r.stdout)[-500:])
            return

        with open(SENTINEL, "w", encoding="utf-8") as f:
            f.write(today)
        log("周六网站数据更新完成（已跳过周报）：%s" % today)


if __name__ == "__main__":
    main()
