# -*- coding: utf-8 -*-
"""板块策略数据门禁加密工具（AES-256-GCM + PBKDF2-SHA256，口令不落源码、不进 git）。

- 口令来源优先级：环境变量 SECTOR_GATE_PASSWORD > 本地文件 ~/.ashare_sector_gate（不存在则自动生成随机口令并 0600 权限保存）。
- 公开产物 web/sector_strat.js：只写 window.WAW.sector_strat_enc 密文（口令错误或缺口令无法解密）。
- 私有明文产物（项目外）：APP_DATA/sector_strat_plain.json，供 build_strategy_monitor.py 与桌面导出脚本本地读取，绝不部署。
- 换口令后无需重跑回测：修改 ~/.ashare_sector_gate 后直接运行 `/usr/bin/python3 src/encrypt_sector_data.py` 重新加密，再跑 `src/bump_asset_versions.py`。
"""
import base64
import json
import os
import secrets
import sys
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from config import APP_DATA  # noqa: E402

OUT_JS = ROOT / "web" / "sector_strat.js"
PLAIN_JSON = Path(APP_DATA) / "sector_strat_plain.json"
PW_FILE = Path.home() / ".ashare_sector_gate"
ITERATIONS = 100000
AAD = b"waw-sector-v1"


def get_gate_password(create_if_missing=True):
    env_pw = os.environ.get("SECTOR_GATE_PASSWORD", "").strip()
    if env_pw:
        return env_pw
    if PW_FILE.exists():
        pw = PW_FILE.read_text(encoding="utf-8").strip()
        if pw:
            return pw
    if not create_if_missing:
        return ""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"
    pw = "".join(secrets.choice(alphabet) for _ in range(10))
    PW_FILE.write_text(pw + "\n", encoding="utf-8")
    try:
        os.chmod(str(PW_FILE), 0o600)
    except Exception:
        pass
    return pw


def encrypt_to_b64(plain_bytes, password):
    salt = os.urandom(16)
    iv = os.urandom(12)
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITERATIONS)
    key = kdf.derive(password.encode("utf-8"))
    ct = AESGCM(key).encrypt(iv, plain_bytes, AAD)
    return base64.b64encode(salt + iv + ct).decode("ascii")


def decrypt_from_b64(b64_str, password):
    raw = base64.b64decode(b64_str)
    salt, iv, ct = raw[:16], raw[16:28], raw[28:]
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITERATIONS)
    key = kdf.derive(password.encode("utf-8"))
    return AESGCM(key).decrypt(iv, ct, AAD)


def save_sector_outputs(payload):
    password = get_gate_password(create_if_missing=True)
    raw_bytes = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    tmp_plain = str(PLAIN_JSON) + ".tmp"
    with open(tmp_plain, "w", encoding="utf-8") as f:
        f.write(raw_bytes.decode("utf-8"))
    os.replace(tmp_plain, str(PLAIN_JSON))

    b64 = encrypt_to_b64(raw_bytes, password)
    enc_obj = {"v": 1, "iter": ITERATIONS, "b64": b64}
    js = "window.WAW = window.WAW || {};\nwindow.WAW.sector_strat_enc=%s;\n" % json.dumps(
        enc_obj, ensure_ascii=False, separators=(",", ":"))
    tmp_js = str(OUT_JS) + ".tmp"
    with open(tmp_js, "w", encoding="utf-8") as f:
        f.write(js)
    os.replace(tmp_js, str(OUT_JS))
    return len(js)


def load_plain_sector():
    if PLAIN_JSON.exists():
        return json.loads(PLAIN_JSON.read_text(encoding="utf-8"))
    # migrate from legacy plaintext web/sector_strat.js
    txt = OUT_JS.read_text(encoding="utf-8") if OUT_JS.exists() else ""
    key = "window.WAW.sector_strat="
    if key in txt:
        raw = txt.split(key, 1)[1].strip().rstrip(";")
        return json.loads(raw)
    return None


if __name__ == "__main__":
    payload = load_plain_sector()
    if not payload:
        print("[板块门禁] 未找到明文板块数据，跳过加密")
        sys.exit(1)
    sz = save_sector_outputs(payload)
    # self-verify decrypt
    txt = OUT_JS.read_text(encoding="utf-8")
    b64 = json.loads(txt.split("window.WAW.sector_strat_enc=", 1)[1].strip().rstrip(";"))["b64"]
    back = json.loads(decrypt_from_b64(b64, get_gate_password()).decode("utf-8"))
    assert back == payload, "加密自检失败"
    print("[板块门禁] sector_strat.js 已加密（%.1f KB，自检解密一致）；私有明文已存 %s；口令文件 %s"
          % (sz / 1024.0, PLAIN_JSON, PW_FILE))
