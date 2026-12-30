# -*- coding: utf-8 -*-
"""按资源文件内容哈希刷新 web/index.html 中的 ?v= 版本号与 window.WAW_BUILD_V。

- 内容未变 → 版本号不变（浏览器/CDN 缓存继续有效，不浪费带宽）；
- 内容一变 → 版本号必变（彻底避免数据 JS 更新了但用户仍加载旧缓存的问题）。
"""
import hashlib
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")
HTML_FP = os.path.join(WEB, "index.html")


def file_ver(fp):
    h = hashlib.md5()
    with open(fp, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:8]


def main():
    html = open(HTML_FP, encoding="utf-8").read()
    changed = []

    def repl(m):
        tag_open, attr, url = m.group(1), m.group(2), m.group(3)
        path = url.split("?", 1)[0]
        if not path or path.startswith(("http://", "https://", "//", "data:")):
            return m.group(0)
        fp = os.path.join(WEB, path)
        if not os.path.exists(fp):
            return m.group(0)
        ver = file_ver(fp)
        new_url = path + "?v=" + ver
        if url != new_url:
            changed.append(path)
        return '%s%s="%s"' % (tag_open, attr, new_url)

    html_new = re.sub(r'(<(?:script|link)\b[^>]*?\s)(src|href)="([^"]+\.(?:js|css)(?:\?v=[^"]*)?)"', repl, html)

    # window.WAW_BUILD_V 取所有 script 资源版本的汇总哈希，供 JS 内懒加载 script 使用
    script_vers = re.findall(r'<script\b[^>]*?\ssrc="[^"]+\.js\?v=([^"]+)"', html_new)
    build_v = hashlib.md5("|".join(sorted(script_vers)).encode()).hexdigest()[:10]
    html_new = re.sub(r'window\.WAW_BUILD_V\s*=\s*"[^"]*";', 'window.WAW_BUILD_V = "%s";' % build_v, html_new)

    if html_new != html:
        tmp = HTML_FP + ".tmp"
        open(tmp, "w", encoding="utf-8").write(html_new)
        os.replace(tmp, HTML_FP)
    print("资源版本号刷新完成：%d 个资源版本已更新（WAW_BUILD_V=%s）" % (len(changed), build_v))


if __name__ == "__main__":
    main()
