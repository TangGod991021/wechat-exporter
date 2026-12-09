# -*- coding: utf-8 -*-
"""启动逻辑测试：单实例互斥、服务身份校验"""
import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('WECHAT_EXPORTER_DIAG_DIR',
                      tempfile.mkdtemp(prefix='wce_main_'))
from app.core.media import ffmpeg_status  # noqa: E402
from app.main import (acquire_single_instance, wait_server,  # noqa: E402
                      wait_started)


class _FakeServer:
    def __init__(self, started):
        self.started = started

sys.stdout.reconfigure(encoding='utf-8', errors='replace')


class _Handler(BaseHTTPRequestHandler):
    body = b'{"ok": true, "version": "test"}'

    def do_GET(self):
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(self.body)

    def log_message(self, *args):
        pass


def _serve(body):
    handler = type('H', (_Handler,), {'body': body})
    srv = HTTPServer(('127.0.0.1', 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def main():
    if os.name == 'nt':
        assert acquire_single_instance() is True
        assert acquire_single_instance() is False, '第二个实例应被拒绝'
        print('  ok  单实例互斥')

    srv, port = _serve(b'{"ok": true, "version": "test"}')
    try:
        assert wait_server(port, 'token', timeout=3) is True
    finally:
        srv.shutdown()
    print('  ok  识别本程序服务')

    srv, port = _serve(b'{"hello": "other service"}')
    try:
        assert wait_server(port, 'token', timeout=1) is False, '其他服务不应被误认'
    finally:
        srv.shutdown()
    print('  ok  拒绝非本程序端口')

    # 系统/环境代理不应劫持 127.0.0.1 的启动探测（Clash 等常设系统代理）
    srv, port = _serve(b'{"ok": true, "version": "test"}')
    saved = {k: os.environ.get(k) for k in ('HTTP_PROXY', 'http_proxy', 'NO_PROXY', 'no_proxy')}
    os.environ['HTTP_PROXY'] = os.environ['http_proxy'] = 'http://127.0.0.1:1'
    os.environ['NO_PROXY'] = os.environ['no_proxy'] = ''
    try:
        assert wait_server(port, 'token', timeout=3) is True, '代理不应影响本地探测'
    finally:
        srv.shutdown()
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    print('  ok  探测绕过系统代理')

    # 服务线程已报错时应立即结束等待，不再空耗到超时
    t0 = time.time()
    assert wait_server(9, 'token', timeout=5, aborted=lambda: True) is False
    assert time.time() - t0 < 1, 'aborted 应立即返回'
    print('  ok  服务报错时快速中止')

    # 就绪判定基于 uvicorn.Server.started，不依赖 HTTP 探测
    t0 = time.time()
    assert wait_started(_FakeServer(True), timeout=2) is True
    assert wait_started(_FakeServer(False), timeout=0.3) is False
    assert wait_started(_FakeServer(False), timeout=5,
                        aborted=lambda: True) is False
    assert time.time() - t0 < 2, 'started/aborted 判定应及时返回'
    print('  ok  以 server.started 判定就绪')

    st = ffmpeg_status('C:/definitely-missing/ffmpeg.exe')
    assert st['available'] is False, st
    print('  ok  FFmpeg 缺失检测')

    print('启动逻辑测试全部通过')


if __name__ == '__main__':
    main()
