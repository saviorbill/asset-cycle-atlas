# -*- coding: utf-8 -*-
"""本地预览静态服务器（禁止浏览器缓存，兼容 /index.html 与 /web/index.html 两种入口）。

用法：/usr/bin/python3 scripts/serve_static.py [端口，默认 8765]
"""
import os
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class NoCacheHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT, **kwargs)

    def translate_path(self, path):
        fs_path = super().translate_path(path)
        if not os.path.exists(fs_path):
            clean = path.split("?", 1)[0].split("#", 1)[0].lstrip("/")
            alt = super().translate_path("/web/" + clean)
            if os.path.exists(alt):
                return alt
        return fs_path

    def end_headers(self):
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        super().end_headers()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    srv = ThreadingHTTPServer(("127.0.0.1", port), NoCacheHandler)
    print("Serving %s on http://127.0.0.1:%d (no-store)" % (ROOT, port), flush=True)
    srv.serve_forever()
