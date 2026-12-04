# -*- coding: utf-8 -*-
"""Tushare index_dailybasic → 应用数据/index_val.csv（指数 PE / PB / 换手）

token 只从环境变量或 ~/.ashare_env 读取。token 失效时保留旧文件并退出 0。
"""
import json
import os
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import APP_DATA  # noqa: E402

OUT = os.path.join(APP_DATA, "index_val.csv")
API = "https://api.tushare.pro"
CODES = {"沪深300": "000300.SH", "中证500": "000905.SH", "中证1000": "000852.SH",
         "中证2000": "932000.CSI", "创业板指": "399006.SZ", "科创50": "000688.SH",
         "上证50": "000016.SH"}


def _env(name):
    v = os.environ.get(name)
    if v:
        return v.strip()
    env = os.path.expanduser("~/.ashare_env")
    if os.path.exists(env):
        for line in open(env, encoding="utf-8"):
            line = line.strip()
            if line.startswith("export %s=" % name):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return None


def _url():
    return _env("TUSHARE_API_URL") or API


def _token():
    return _env("TUSHARE_TOKEN")


def call(token, api, params, fields=""):
    req = urllib.request.Request(_url(), data=json.dumps(
        {"api_name": api, "token": token, "params": params, "fields": fields}).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def main():
    tok = _token()
    if not tok:
        print("[警告] 未找到 TUSHARE_TOKEN，跳过指数估值")
        return
    rows = [("ts_code", "trade_date", "pe", "pb", "turnover_rate")]
    ok = 0
    for name, code in CODES.items():
        for _ in range(3):
            try:
                d = call(tok, "index_dailybasic", {"ts_code": code}, "ts_code,trade_date,pe,pb,turnover_rate")
                if d.get("code") != 0:
                    print("[警告] %s：%s" % (name, d.get("msg")))
                    break
                items = d["data"]["items"]
                rows.extend(tuple(x) for x in items)
                ok += 1
                print("%s：%d 条" % (name, len(items)))
                break
            except Exception as e:                     # noqa: BLE001
                time.sleep(1.5)
                print("[警告] %s 拉取失败：%s" % (name, e))
    if ok == 0:
        print("[警告] 指数估值拉取全部失败，保留旧文件")
        return
    rows = [rows[0]] + sorted(set(rows[1:]), key=lambda r: (r[0], r[1]))
    with open(OUT + ".tmp", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(",".join("" if v is None else str(v) for v in r) + "\n")
    os.replace(OUT + ".tmp", OUT)
    print("→ %s（%d 行）" % (OUT, len(rows) - 1))


if __name__ == "__main__":
    main()
