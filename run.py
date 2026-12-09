# -*- coding: utf-8 -*-
"""开发运行入口：python run.py

先在导入 app.main 之前铺好诊断日志：如果启动卡在依赖导入阶段（例如原生
模块加载异常），也能在「启动诊断.log」里留下最后到达的里程碑。
"""
import sys
import traceback

try:
    from app.diag import diag, install_logging
    install_logging()
    diag(f'run.py: 入口 argv={sys.argv}')
except Exception:
    diag = None

try:
    from app.main import main
except BaseException:
    if diag is not None:
        diag('run.py: 导入 app.main 失败:\n' + traceback.format_exc())
    raise

if diag is not None:
    diag('run.py: app.main 导入完成')

if __name__ == '__main__':
    main()
