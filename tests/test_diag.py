# -*- coding: utf-8 -*-
"""启动诊断测试：日志落盘、版本解析、环境检测结构"""
import logging
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout.reconfigure(encoding='utf-8', errors='replace')

TMP_DIR = tempfile.mkdtemp(prefix='wce_diag_')
os.environ['WECHAT_EXPORTER_DIAG_DIR'] = TMP_DIR

import app.diag as diag_mod  # noqa: E402

diag_mod._paths = None   # 环境变量在导入前设置，这里仍显式重置缓存


def main():
    # 1. 诊断日志写入
    diag_mod.diag('hello diag')
    log_path = os.path.join(TMP_DIR, '启动诊断.log')
    assert os.path.exists(log_path), log_path
    text = open(log_path, encoding='utf-8').read()
    assert 'hello diag' in text, text
    print('  ok  诊断日志写入')

    # 2. 版本解析
    assert diag_mod.version_tuple('157.0.4341.60') == (157, 0, 4341, 60)
    assert diag_mod.version_tuple('86.0.622.0') >= diag_mod.MIN_WEBVIEW2
    assert diag_mod.version_tuple('85.9') < diag_mod.MIN_WEBVIEW2
    assert diag_mod.version_tuple('EBWebView') == (0, 0, 0, 0)
    assert diag_mod.version_tuple('') == (0, 0, 0, 0)
    print('  ok  版本解析')

    # 3. WebView2 / .NET 检测返回值结构
    wv2 = diag_mod.webview2_status()
    assert set(wv2) == {'available', 'version', 'source'}, wv2
    assert isinstance(wv2['available'], bool)
    assert isinstance(diag_mod.dotnet_release(), int)
    print('  ok  环境检测结构')

    # 4. logging 接入幂等，且 pywebview 日志会进入诊断文件
    before = len(logging.getLogger().handlers)
    diag_mod.install_logging()
    diag_mod.install_logging()
    assert len(logging.getLogger().handlers) == before + 1, '重复安装不应叠加处理器'
    logging.getLogger('pywebview').error('测试 pywebview 日志')
    text = open(log_path, encoding='utf-8').read()
    assert '测试 pywebview 日志' in text, text
    print('  ok  pywebview 日志落盘')

    # 5. 环境摘要是一行文本且包含关键字段
    summary = diag_mod.environment_summary()
    assert isinstance(summary, str) and '\n' not in summary
    for key in ('os=', 'dotnet_release=', 'webview2='):
        assert key in summary, summary
    print('  ok  环境摘要')

    print('启动诊断测试全部通过')


if __name__ == '__main__':
    main()
