# -*- coding: utf-8 -*-
"""启动诊断：窗口模式下控制台不可见，把启动过程、环境信息与异常统一落盘。

日志同时写入 exe 目录和 %LOCALAPPDATA%\\WeChatExporter，任一处不可写时
另一处仍能留痕。测试可用环境变量 WECHAT_EXPORTER_DIAG_DIR 改写输出目录。

只依赖标准库，必须能被 run.py 在导入 app.main 之前安全导入——如果启动
卡在依赖导入阶段，这里写的里程碑能帮助定位。
"""
import logging
import os
import platform
import sys
import threading
import time
import traceback
from pathlib import Path

LOG_NAME = '启动诊断.log'
MAX_BYTES = 512 * 1024

# pywebview 6.x 选择 EdgeChromium 的最低 WebView2 版本（与 pywebview 判断一致）
MIN_WEBVIEW2 = (86, 0, 622, 0)
# .NET Framework 4.6.2：pywebview / pythonnet 的前提
MIN_DOTNET_RELEASE = 394802

WEBVIEW2_CLIENTS = (
    r'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}',  # runtime
    r'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}',
    r'SOFTWARE\Microsoft\EdgeUpdate\Clients\{2CD8A007-E189-409D-A2C8-9AF4EF3C72AA}',  # beta
    r'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{2CD8A007-E189-409D-A2C8-9AF4EF3C72AA}',
    r'SOFTWARE\Microsoft\EdgeUpdate\Clients\{0D50BFEC-CD6A-4F9A-964C-C7416E3ACB10}',  # dev
    r'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{0D50BFEC-CD6A-4F9A-964C-C7416E3ACB10}',
    r'SOFTWARE\Microsoft\EdgeUpdate\Clients\{65C35B14-6C1D-4122-AC46-7148CC9D6497}',  # canary
    r'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{65C35B14-6C1D-4122-AC46-7148CC9D6497}',
)

_paths = None
_logging_installed = False


def base_dir() -> Path:
    """与 app.config 保持一致的取目录规则：打包后为 exe 同级目录。"""
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def log_paths() -> list:
    """诊断日志候选路径（去掉重复与不可写目录）。"""
    global _paths
    if _paths is not None:
        return _paths
    override = os.environ.get('WECHAT_EXPORTER_DIAG_DIR', '').strip()
    candidates = []
    if override:
        candidates.append(Path(override) / LOG_NAME)
    else:
        candidates.append(base_dir() / LOG_NAME)
        local = os.environ.get('LOCALAPPDATA', '').strip()
        if local:
            candidates.append(Path(local) / 'WeChatExporter' / LOG_NAME)
    paths = []
    seen = set()
    for path in candidates:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            continue
        key = str(path).lower()
        if key in seen:
            continue
        seen.add(key)
        paths.append(path)
    _paths = paths
    return _paths


def _trim(path: Path):
    """单文件超过上限直接清空，避免长期运行把磁盘写满。"""
    try:
        if path.stat().st_size > MAX_BYTES:
            path.write_text('', encoding='utf-8')
    except OSError:
        pass


def _append(paths, message: str):
    line = f'[{time.strftime("%Y-%m-%d %H:%M:%S")}] {message}\n'
    for path in paths:
        try:
            _trim(path)
            with open(path, 'a', encoding='utf-8') as handle:
                handle.write(line)
        except OSError:
            pass


def diag(message: str):
    """追写一条带时间戳的诊断日志；任何 I/O 失败都静默忽略。"""
    _append(log_paths(), message)


class _DiagHandler(logging.Handler):
    """把 pywebview / 标准 logging 的输出转发到诊断日志（只写指定文件）。"""

    def __init__(self, path=None):
        super().__init__()
        self.path = path

    def emit(self, record):
        try:
            message = f'[{record.name}] {record.levelname} {record.getMessage()}'
            if record.exc_info:
                message += '\n' + logging.Formatter().formatException(record.exc_info)
            _append([self.path], message)
        except Exception:
            pass


def install_logging():
    """接管 root 与 pywebview 日志。

    console=False 时 stdout/stderr 为 None，pywebview 记录的错误（例如
    WebView2 初始化失败）原本全部沉入 devnull，这里改为写入文件。
    """
    global _logging_installed
    if _logging_installed:
        return
    if not log_paths():
        return
    try:
        root = logging.getLogger()
        if root.level > logging.WARNING or root.level == logging.NOTSET:
            root.setLevel(logging.WARNING)
        for path in log_paths():
            handler = _DiagHandler(path)
            handler.setLevel(logging.WARNING)
            root.addHandler(handler)
            # pywebview 的启动细节都在 DEBUG 级别，单独挂一个处理器且不向 root 传播
            pywebview_logger = logging.getLogger('pywebview')
            pywebview_logger.setLevel(logging.DEBUG)
            pywebview_logger.propagate = False
            pv_handler = _DiagHandler(path)
            pv_handler.setLevel(logging.DEBUG)
            pywebview_logger.addHandler(pv_handler)
        _logging_installed = True
    except Exception:
        pass


def quiet_pywebview_logging():
    """界面加载完成后降低 pywebview 日志级别，避免长期运行时不断追加。"""
    try:
        logging.getLogger('pywebview').setLevel(logging.WARNING)
    except Exception:
        pass


def install_excepthooks():
    """窗口模式下未捕获异常不会显示在控制台，统一写入诊断日志。"""

    def _hook(exc_type, exc, tb):
        diag('未捕获异常:\n' + ''.join(traceback.format_exception(exc_type, exc, tb)))

    sys.excepthook = _hook
    try:
        def _thread_hook(args):
            name = getattr(getattr(args, 'thread', None), 'name', '?')
            diag(f'线程 {name} 未捕获异常:\n' + ''.join(
                traceback.format_exception(args.exc_type, args.exc_value,
                                           args.exc_traceback)))

        threading.excepthook = _thread_hook
    except Exception:
        pass


def version_tuple(value: str) -> tuple:
    """'157.0.4341.60' -> (157, 0, 4341, 60)，无法解析的片段按 0 处理。"""
    parts = []
    for piece in str(value or '').split('.'):
        digits = ''.join(ch for ch in piece if ch.isdigit())
        try:
            parts.append(int(digits) if digits else 0)
        except ValueError:
            parts.append(0)
    while len(parts) < 4:
        parts.append(0)
    return tuple(parts[:4])


def webview2_status() -> dict:
    """检测 WebView2 运行时：{'available', 'version', 'source'}。

    先查 EdgeUpdate 注册表（pywebview 的判断依据），查不到再回退到
    EdgeWebView\\Application 目录，避免注册表被清理工具误删时误判。
    """
    result = {'available': False, 'version': '', 'source': ''}
    if os.name != 'nt':
        return result
    best = ''
    source = ''
    try:
        import winreg
    except Exception:
        winreg = None
    if winreg is not None:
        hives = (('HKCU', winreg.HKEY_CURRENT_USER),
                 ('HKLM', winreg.HKEY_LOCAL_MACHINE))
        for hive_name, hive in hives:
            for sub in WEBVIEW2_CLIENTS:
                try:
                    with winreg.OpenKey(hive, sub) as key:
                        pv, _ = winreg.QueryValueEx(key, 'pv')
                except OSError:
                    continue
                if version_tuple(pv) > version_tuple(best):
                    best, source = str(pv), f'{hive_name}\\{sub}'
    if not best:
        for base in (os.environ.get('ProgramFiles(x86)', ''),
                     os.environ.get('ProgramFiles', '')):
            if not base:
                continue
            app_dir = Path(base) / 'Microsoft' / 'EdgeWebView' / 'Application'
            try:
                entries = list(app_dir.iterdir())
            except OSError:
                continue
            for entry in entries:
                if not (entry / 'msedgewebview2.exe').is_file():
                    continue
                if version_tuple(entry.name) > version_tuple(best):
                    best, source = entry.name, str(app_dir)
    result['version'] = best
    result['source'] = source
    result['available'] = bool(best) and version_tuple(best) >= MIN_WEBVIEW2
    return result


def dotnet_release() -> int:
    """返回 .NET Framework 4.x 的 Release 值；未安装或读取失败返回 0。"""
    if os.name != 'nt':
        return 0
    try:
        import winreg
        with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r'SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full') as key:
            return int(winreg.QueryValueEx(key, 'Release')[0])
    except Exception:
        return 0


def environment_summary() -> str:
    """一行记录启动环境，便于远程排查。"""
    wv2 = webview2_status()
    return (f'os={platform.platform()} arch={platform.machine()} '
            f'frozen={getattr(sys, "frozen", False)} exe={sys.executable} '
            f'dotnet_release={dotnet_release()} '
            f'webview2={wv2["version"] or "none"} '
            f'webview2_source={wv2["source"] or "-"} '
            f'logs={"; ".join(str(p) for p in log_paths())}')
