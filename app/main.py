# -*- coding: utf-8 -*-
"""应用入口：本地 FastAPI + pywebview 原生窗口"""
import argparse
import json
import multiprocessing
import os
import secrets
import socket
import sys
import urllib.request
import threading
import time
import traceback
import webbrowser
from pathlib import Path

import uvicorn

from app.api.routes import create_app
from app.core import discovery, tools
from app.diag import (diag, environment_summary, install_excepthooks,
                      install_logging, quiet_pywebview_logging,
                      webview2_status, dotnet_release)


def _base_dir() -> Path:
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def ensure_std_streams():
    """PyInstaller 窗口模式（console=False）下 sys.stdout/stderr 为 None。

    uvicorn 初始化日志时会调用 sys.stdout.isatty()，None 会抛异常；异常发生在
    后台线程里，外部表现为双击后没有窗口、约 20 秒后进程静默退出。
    这里用 devnull 兜底，保证无控制台时也能正常启动。
    """
    if sys.stdout is None:
        sys.stdout = open(os.devnull, 'w', encoding='utf-8')
    if sys.stderr is None:
        sys.stderr = open(os.devnull, 'w', encoding='utf-8')


def report_startup_error(text: str):
    """启动失败时写日志并弹窗提示，避免窗口模式下错误被吞掉。"""
    diag('启动错误:\n' + text)
    log_path = _base_dir() / '启动错误.log'
    try:
        log_path.write_text(text, encoding='utf-8')
    except OSError:
        pass
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(
            0,
            f'程序启动失败，详情已写入：\n{log_path}\n\n{text[-800:]}',
            '微信聊天记录导出',
            0x10,
        )
    except Exception:
        pass


def show_message(text: str):
    """轻量提示框（启动失败/重复启动）"""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(
            0, text, '微信聊天记录导出', 0x40)
    except Exception:
        print(text, flush=True)


_MUTEX_HANDLE = None


def acquire_single_instance() -> bool:
    """Windows 命名互斥量：已有实例时返回 False"""
    global _MUTEX_HANDLE
    if os.name != 'nt':
        return True
    try:
        import ctypes
        handle = ctypes.windll.kernel32.CreateMutexW(
            None, False, 'Local\\WeChatExporter_SingleInstance')
        if not handle:
            return True
        if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            ctypes.windll.kernel32.CloseHandle(handle)
            return False
        _MUTEX_HANDLE = handle
        return True
    except Exception:
        return True


def runtime_url_file() -> Path:
    return _base_dir() / '.runtime_url'


def free_port() -> int:
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


# 探测本机服务必须绕过系统/环境代理：国内电脑常开 Clash 等系统代理，urllib
# 默认会读取注册表或 HTTP_PROXY，把 127.0.0.1 的请求也转发出去导致探测失败。
_PROXYLESS_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

# 单次探测超时（秒）：/api/health 不做任何扫描，正常毫秒级返回
PROBE_TIMEOUT = 2.0
# 单个候选端口的总等待时间（秒），超时后换下一个候选端口
SERVER_TIMEOUT = 30


def wait_server(port, token='', timeout=SERVER_TIMEOUT, aborted=None) -> bool:
    """等待本程序服务就绪。

    只探测轻量的 /api/health，并用 version 校验身份；不能探测 /api/bootstrap
    —— 它会递归扫描账号目录、调用 PowerShell / tasklist，在部分电脑上要十几秒，
    远超探测超时，表现为「服务其实已启动但永远判定未就绪」。

    aborted 传入可调用对象时，返回真值会立即结束等待（服务线程已报错）。
    """
    url = f'http://127.0.0.1:{port}/api/health'
    headers = {'X-Auth-Token': token} if token else {}
    end = time.time() + timeout
    last_error = ''
    while time.time() < end:
        if aborted is not None and aborted():
            return False
        try:
            req = urllib.request.Request(url, headers=headers)
            with _PROXYLESS_OPENER.open(req, timeout=PROBE_TIMEOUT) as r:
                data = json.loads(r.read().decode('utf-8'))
            if isinstance(data, dict) and data.get('ok') and 'version' in data:
                return True
            last_error = '响应不是本程序服务'
        except Exception as exc:
            last_error = f'{type(exc).__name__}: {exc}'
        time.sleep(0.25)
    diag(f'服务探测未就绪：port={port} 原因={last_error or "（无响应）"}')
    return False


def wait_started(server, timeout=SERVER_TIMEOUT, aborted=None) -> bool:
    """轮询 uvicorn.Server.started，判断服务是否真正开始监听。

    这比 HTTP 探测可靠：不依赖本机回环网络、代理或防火墙，也不会误判
    「服务已就绪但请求到不了」；启动失败时 uvicorn 会直接抛异常。
    """
    end = time.time() + timeout
    while time.time() < end:
        if aborted is not None and aborted():
            return False
        if getattr(server, 'started', False):
            return True
        time.sleep(0.05)
    return False


def _dump_thread_stacks(tag: str):
    """把所有线程的调用栈写入诊断日志，用于定位远程电脑上的卡死点。"""
    try:
        names = {t.ident: t.name for t in threading.enumerate()}
        chunks = []
        for tid, frame in sys._current_frames().items():
            name = names.get(tid, '?')
            chunks.append(f'--- 线程 {name} ({tid}) ---\n'
                          + ''.join(traceback.format_stack(frame)))
        diag(tag + '\n' + '\n'.join(chunks))
    except Exception:
        diag(tag + '（获取线程栈失败）\n' + traceback.format_exc())


def main():
    install_logging()
    install_excepthooks()
    ensure_std_streams()
    # 内置 FFmpeg/ffprobe：启动时前置到 PATH，子进程无需用户另行安装
    tools.ensure_tools_on_path()
    diag('=== 启动 ===')
    diag(environment_summary())
    try:
        _run()
    except Exception:
        report_startup_error(traceback.format_exc())
        raise
    finally:
        diag('=== 退出 ===')


def _serve_in_browser(url: str, message: str = ''):
    """不加载 pywebview 的浏览器界面：本地服务 + 系统默认浏览器。"""
    diag('使用系统浏览器打开界面：' + url)
    try:
        webbrowser.open(url)
    except Exception:
        diag('webbrowser.open 失败:\n' + traceback.format_exc())
    if message:
        show_message(message)
    while True:
        time.sleep(3600)


def _embedded_ui_problem() -> str:
    """内嵌窗口不可用的原因；返回空串表示可以尝试内嵌窗口。

    pywebview 在缺少 WebView2 时会静默回退到 MSHTML（IE 内核），而本项目
    前端是 Vue 3，IE 内核只能渲染出空白窗口；这里提前识别并改用浏览器。
    设置 WECHAT_EXPORTER_FORCE_EMBEDDED=1 可跳过预检（排查环境问题时使用）。
    """
    if os.environ.get('WECHAT_EXPORTER_FORCE_EMBEDDED', '').strip() not in ('', '0'):
        diag('已设置 WECHAT_EXPORTER_FORCE_EMBEDDED，跳过内嵌界面预检')
        return ''
    if os.name != 'nt':
        return ''
    net = dotnet_release()
    if net and net < 394802:
        return f'缺少 .NET Framework 4.6.2 或更高版本（当前 Release={net}）'
    wv2 = webview2_status()
    diag('WebView2 检测：version=%s source=%s available=%s'
         % (wv2['version'] or 'none', wv2['source'] or '-', wv2['available']))
    if not wv2['available']:
        if wv2['version']:
            return f'WebView2 运行时版本过低（{wv2["version"]}，需要 86 以上）'
        return '未检测到 WebView2 运行时'
    return ''


def _gui_renderer() -> str:
    try:
        import webview
        return getattr(webview, 'renderer', '') or ''
    except Exception:
        return ''


def _gui_fallback(url: str, reason: str):
    """内嵌窗口异常时改用系统浏览器，保证界面至少可用。"""
    diag(reason + '，改用系统浏览器打开界面')
    try:
        webbrowser.open(url)
    except Exception:
        diag('webbrowser.open 失败:\n' + traceback.format_exc())
    show_message(
        f'{reason}。\n\n'
        '已改用系统默认浏览器打开界面；如果没有自动打开，请手动访问：\n'
        f'{url}\n\n'
        '排查信息已写入「启动诊断.log」（exe 同目录或 '
        '%LOCALAPPDATA%\\WeChatExporter）。')


def _start_gui_watchdog(window, url: str):
    """窗口/页面迟迟不出现时兜底到浏览器。

    pywebview 内部（pythonnet 加载、WebView2 初始化）卡住时可能既不抛异常
    也不显示窗口，主线程会一直阻塞在 webview.start()；用独立线程兜底，
    并记录最后到达的阶段，便于定位卡死点。
    """
    def run():
        try:
            if not window.events.shown.wait(30):
                _gui_fallback(url, '图形窗口 30 秒内没有显示')
                return
            diag('GUI 窗口已显示')
            renderer = _gui_renderer()
            diag('GUI renderer=' + (renderer or 'unknown'))
            if renderer == 'mshtml':
                _gui_fallback(url, '当前系统无法使用 WebView2，界面无法正常渲染')
                return
            if not window.events.loaded.wait(45):
                _gui_fallback(url, '界面 45 秒内没有加载完成')
                return
            diag('界面加载完成')
            quiet_pywebview_logging()
        except Exception:
            diag('GUI 看门狗异常:\n' + traceback.format_exc())

    threading.Thread(target=run, daemon=True, name='gui-watchdog').start()


def _run():
    multiprocessing.freeze_support()
    ap = argparse.ArgumentParser()
    ap.add_argument('--browser', action='store_true', help='用默认浏览器打开')
    ap.add_argument('--port', type=int, default=0)
    ap.add_argument('--token', default='', help='API 访问令牌（默认随机生成）')
    args = ap.parse_args()

    if not acquire_single_instance():
        existing = ''
        try:
            existing = runtime_url_file().read_text(encoding='utf-8').strip()
        except OSError:
            pass
        diag('已有实例在运行，记录地址：' + (existing or '（无 .runtime_url）'))
        if existing:
            webbrowser.open(existing)
            show_message('程序已在运行，已尝试打开现有窗口。')
        else:
            show_message('程序已在运行。')
        return

    token = (args.token or os.environ.get('WECHAT_EXPORTER_TOKEN')
             or secrets.token_urlsafe(24))
    diag('创建 FastAPI 应用')
    app = create_app(token=token)

    # 在主线程自己绑定监听套接字：端口被占用 / 被安全软件拦截时立即拿到
    # 真实 OSError（WinError）。交给 uvicorn 自行绑定时，失败会走 sys.exit()
    # 抛 SystemExit，普通线程的 except Exception 与 threading.excepthook 都
    # 抓不到，表现为「服务线程静默消失、探测永远超时」。
    candidates = [args.port] if args.port else [0, 0, 0]
    sock = None
    bind_errors = []
    for candidate in candidates:
        try:
            sock = socket.create_server(('127.0.0.1', candidate), backlog=128)
            break
        except OSError as exc:
            bind_errors.append(f'端口 {candidate}: {exc}')
            diag(f'绑定本地端口失败：{candidate}（{exc}）')
    if sock is None:
        raise RuntimeError('无法监听 127.0.0.1\n' + '\n'.join(bind_errors))
    port = sock.getsockname()[1]
    diag(f'已绑定本地端口：{port}')

    config = uvicorn.Config(app, host='127.0.0.1', port=port,
                            log_level='warning', access_log=False)
    server = uvicorn.Server(config)
    server_errors = []

    def serve():
        diag(f'服务线程启动：port={port}')
        try:
            server.run(sockets=[sock])
            diag(f'服务线程退出：port={port}')
        except BaseException:  # uvicorn 启动失败会抛 SystemExit
            text = traceback.format_exc()
            server_errors.append(text)
            diag(f'服务线程异常：port={port}\n{text}')

    threading.Thread(target=serve, daemon=True, name='uvicorn').start()
    if not wait_started(server, timeout=SERVER_TIMEOUT,
                        aborted=lambda: bool(server_errors)):
        _dump_thread_stacks(f'服务 {SERVER_TIMEOUT} 秒未就绪，当前线程栈：')
        try:
            sock.close()
        except OSError:
            pass
        detail = (server_errors[-1] if server_errors
                  else f'（服务线程未在 {SERVER_TIMEOUT} 秒内启动完成）')
        raise RuntimeError(f'本地服务启动失败\n{detail}')
    diag(f'本地服务就绪：port={port}')
    # 就绪后补一次 HTTP 自检：仅记录诊断信息，不影响启动。若失败说明本机
    # 回环请求被拦截（防火墙/代理），界面可能无法加载。
    if not wait_server(port, token, timeout=5):
        diag('警告：本机 HTTP 自检失败（服务已在监听），界面可能无法加载；'
             '请检查安全软件是否拦截了 WeChatExporter.exe')

    url = f'http://127.0.0.1:{port}/?token={token}'
    print(f'本地服务地址（含访问令牌）：{url}', flush=True)
    try:
        runtime_url_file().write_text(url, encoding='utf-8')
    except OSError:
        diag('写入 .runtime_url 失败：' + traceback.format_exc())
    try:
        if args.browser:
            _serve_in_browser(url)
        else:
            problem = _embedded_ui_problem()
            if problem:
                diag('内嵌界面不可用：' + problem)
                _serve_in_browser(url, (
                    f'{problem}。\n\n'
                    '已改用系统默认浏览器打开界面；如果没有自动打开，请手动访问：\n'
                    f'{url}\n\n'
                    '安装 WebView2 运行时后可恢复独立窗口：\n'
                    'https://go.microsoft.com/fwlink/p/?LinkId=2124703\n\n'
                    '退出程序请在任务管理器中结束 WeChatExporter.exe。'))
            else:
                diag('加载 pywebview')
                import webview
                diag('创建窗口')
                window = webview.create_window(
                    '微信聊天记录导出', url, width=1220, height=820,
                    min_size=(980, 640), background_color='#f7f8fa')
                _start_gui_watchdog(window, url)
                diag('调用 webview.start()')
                webview.start()
                diag('webview.start() 已返回')
    except KeyboardInterrupt:
        pass
    finally:
        try:
            runtime_url_file().unlink()
        except OSError:
            pass
        discovery.shutdown_everything()

if __name__ == '__main__':
    main()
