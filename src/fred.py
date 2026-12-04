# -*- coding: utf-8 -*-
"""FRED 数据客户端：按需拉取序列，落盘缓存，增量更新。

API key 只从环境变量或 ~/.ashare_env 读取，不写入源码。
"""
import csv
import json
import os
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys
sys.path.insert(0, os.path.join(ROOT, "src"))
from config import APP_DATA  # noqa: E402

FRED_DIR = os.path.join(APP_DATA, "fred")
API = "https://api.stlouisfed.org/fred/series/observations"


def _key():
    k = os.environ.get("FRED_API_KEY")
    if k:
        return k.strip()
    env = os.path.expanduser("~/.ashare_env")
    if os.path.exists(env):
        for line in open(env, encoding="utf-8"):
            line = line.strip()
            if line.startswith("export FRED_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return None


def series(sid, tries=3):
    """返回 {date_str: value_str}；失败时退回本地缓存。"""
    os.makedirs(FRED_DIR, exist_ok=True)
    fp = os.path.join(FRED_DIR, sid + ".csv")
    rows = {}
    if os.path.exists(fp):
        with open(fp, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                rows[r["date"]] = r["value"]
    key = _key()
    if not key:
        return rows
    start = ""
    if rows:
        start = "&observation_start=" + max(rows)
    url = ("%s?series_id=%s&api_key=%s&file_type=json&sort_order=asc%s"
           % (API, sid, key, start))
    for i in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=20) as r:
                d = json.loads(r.read().decode("utf-8"))
            for o in d.get("observations", []):
                rows[o["date"]] = o["value"]
            tmp = fp + ".tmp"
            with open(tmp, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["date", "value"])
                for k in sorted(rows):
                    w.writerow([k, rows[k]])
            os.replace(tmp, fp)
            break
        except Exception as e:                       # noqa: BLE001
            if i == tries - 1:
                print("[warn] FRED %s 拉取失败，使用缓存：%s" % (sid, e))
            else:
                time.sleep(1.2 * (i + 1))
    return rows
