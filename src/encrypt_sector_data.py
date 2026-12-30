# -*- coding: utf-8 -*-
"""板块策略数据：只写本机明文，不把数据发布到公网。

2026-12-30 起按用户要求取消口令门禁：
- 公网（GitHub Pages）的 #sector 永远只显示「策略抢救中」（app.js 按 hostname 判定）；
- 仅 localhost / 127.0.0.1 才加载 web/sector_strat_local.js（明文）；
- web/sector_strat_local.js 在 .gitignore 中，不提交、不部署；
- 私有明文 APP_DATA/sector_strat_plain.json 仍在项目外，供监控/桌面导出读。
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from config import APP_DATA  # noqa: E402

LOCAL_JS = ROOT / "web" / "sector_strat_local.js"
PLAIN_JSON = Path(APP_DATA) / "sector_strat_plain.json"
OLD_PUBLIC_JS = ROOT / "web" / "sector_strat.js"


def save_sector_outputs(payload):
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    tmp_plain = str(PLAIN_JSON) + ".tmp"
    with open(tmp_plain, "w", encoding="utf-8") as f:
        f.write(raw)
    os.replace(tmp_plain, str(PLAIN_JSON))

    js = "window.WAW = window.WAW || {};\nwindow.WAW.sector_strat=%s;\n" % raw
    tmp_js = str(LOCAL_JS) + ".tmp"
    with open(tmp_js, "w", encoding="utf-8") as f:
        f.write(js)
    os.replace(tmp_js, str(LOCAL_JS))

    # 旧的加密公开产物不再发布，删除防误提交/误部署
    if OLD_PUBLIC_JS.exists():
        OLD_PUBLIC_JS.unlink()
    return len(js)


def load_plain_sector():
    if PLAIN_JSON.exists():
        return json.loads(PLAIN_JSON.read_text(encoding="utf-8"))
    return None


if __name__ == "__main__":
    payload = load_plain_sector()
    if not payload:
        print("[板块策略] 未找到明文数据，跳过")
        sys.exit(1)
    sz = save_sector_outputs(payload)
    print("[板块策略] 本机明文已写 %s（%.1f KB）与 %s；不发布公网" % (LOCAL_JS, sz / 1024.0, PLAIN_JSON))
