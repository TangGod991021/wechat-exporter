<p align="center">
  <img src="packaging/icon-512.png" width="96" alt="微信聊天记录导出图标" />
</p>

# 微信聊天记录导出（WeChat Exporter）

![Python](https://img.shields.io/badge/Python-3.11+-blue)
![Vue](https://img.shields.io/badge/Vue-3-42b883)
![License](https://img.shields.io/badge/License-MIT-green)
![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-lightgrey)

> 本地运行的微信 4.x 聊天记录导出工具：提取密钥 → 解密数据库 → 解密媒体 → 生成自包含归档。
> 所有处理只在本机完成，不联网、不上传。

---

## 功能特性

- **自动发现账号**：识别本机微信 4.x 数据目录与多个账号
- **密钥提取**：兼容微信 4.0.x（明文缓存）与 4.1.11+（`Config.Cipher` 掩码）两种形式
- **数据库解密**：SQLCipher 4 逐页解密，增量跳过未变化的库
- **富消息渲染**：引用、链接、文件、小程序、聊天记录（可展开明细）、转账、红包、拍一拍、接龙等
- **附件与链接可操作**：文件附件可打开/下载并复制进归档；正文、引用、转发记录中的链接可跳转；
  B 站/小红书/网易云等分享卡片整卡可点击，界面内统一用系统默认浏览器打开
- **表情**：解析 `<emoji>` 与 `emojiinfo`，按消息里的腾讯 CDN 地址下载并缓存（本地缓存为加密格式）；
  正文里的 `[微笑]`、`[破涕为笑]` 等内置表情代码转换为 Unicode 表情
- **媒体处理**：
  - 图片：V2 `.dat` 解密、WxAM（`wxgf`）转 JPG
  - 语音：SILK v3 转 WAV，可播放与下载
  - 视频：自动识别 HEVC，在准备所选数据时按需转码为 H.264，保证浏览器可直接播放
- **自包含归档导出**：每个会话一个文件夹，`index.html` + `images/` + `videos/` + `audio/` + `files/` + `manifest.json`，整个文件夹可移动、可离线打开
- **图片点击放大**：导出的 HTML 中，聊天图片、表情与转发记录图片均可点击全屏预览，Esc 或点击空白处关闭
- **现代化界面**：Vue 3 + Naive UI，五步向导、深色模式、实时进度

---

## 界面预览

> 截图使用虚构演示数据，不含真实账号与聊天内容；完整截图（含深色模式）见 [docs/SCREENSHOTS.md](docs/SCREENSHOTS.md)。

| 选择账号 | 选择会话 |
|---|---|
| ![选择账号](docs/screenshots/01-accounts-light.png) | ![选择会话](docs/screenshots/03-sessions-light.png) |
| **消息预览（富消息渲染）** | **导出完成** |
| ![消息预览](docs/screenshots/04-chat-preview-light.png) | ![导出完成](docs/screenshots/11-export-done-light.png) |

---

## 环境要求

| 项目 | 要求 |
|---|---|
| 系统 | Windows 10 / 11（x64） |
| 微信 | 4.x，已登录并保持运行（密钥只存在于登录后的进程内存中） |
| Python | 3.11+（源码运行） |
| Node.js | 18+（构建前端） |
| WebView2 | Win11 自带；Win10 一般随 Edge 安装 |
| FFmpeg | **已内置**（`_internal\ffmpeg\ffmpeg.exe` / `ffprobe.exe`，启动时自动加入 `PATH`），无需另外安装；也可在 `config.json` 用 `ffmpeg` 覆盖为自定义路径 |

> 微信 3.x 不在支持范围内。

---

## 快速开始（源码运行）

```bash
# 1. 创建虚拟环境
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# 2. 构建前端
cd webui
npm install --registry=https://registry.npmmirror.com
npm run build
cd ..

# 3. 启动（原生窗口）
.venv\Scripts\python run.py

# 或用默认浏览器打开
.venv\Scripts\python run.py --browser
```

前端开发模式：

```bash
# 终端 1：后端
.venv\Scripts\python -m uvicorn app.api.routes:create_app --factory --port 8765

# 终端 2：前端热更新（/api 代理到 8765）
cd webui && npm run dev
```

---

## 打包为可执行文件（便携版）

**双击项目根目录的 `build-portable.bat`** 即可，脚本会自动完成：

1. 创建/检查 `.venv` 并安装 Python 依赖与 PyInstaller
2. 构建前端（`webui/dist`）
3. 清理旧产物并执行 PyInstaller 打包
4. 把 `USAGE.md`、`LICENSE.txt`、`NOTICE.md` 一并写入产物

产物位于 `dist\WeChatExporter\`，**把整个文件夹复制到其他电脑，双击其中的 exe 即可运行**。

- 目标电脑：Windows 10/11，需 WebView2 运行时（Win11 自带）
- 首次运行会在 exe 同级目录生成 `config.json`、`data\`、`media\`、`exports\`
- 重新打包会自动备份并恢复上述运行时数据，不会清空已解密的库与导出
- FFmpeg 已内置，无需另外安装；导出默认写入 exe 同级的 `exports\`（配置中按相对路径保存）

手动打包：

```bash
.venv\Scripts\pip install pyinstaller
.venv\Scripts\pyinstaller packaging\app.spec --noconfirm --clean
# 产物：dist\WeChatExporter\
```

> 打包体积约 350–450 MB（含 WebView2 加载器、Python 运行时与内置 FFmpeg）。
> 内置 FFmpeg 采用 GPLv3 构建，分发时请保留 `licenses/` 中的许可声明。

---

## 使用流程

1. **选择账号**：自动识别本机微信数据目录，选择要导出的账号
2. **提取密钥**：从运行中的微信进程读取密钥，并建立会话索引（`session.db` / `contact.db`）
   - 微信只需在这一步保持登录，后续步骤可离线执行（表情图片需要联网从腾讯 CDN 下载）
3. **选择会话**：进入时自动解密消息库，显示消息条数；支持搜索、多选，点击会话可预览消息
4. **准备数据**：只解密所选会话实际引用的图片 / 语音 / 视频，并转码其中的 HEVC 视频；同时下载表情
   - 未选中的会话不会被处理；已处理过的媒体按 mtime 跳过
5. **导出**：选择格式与时间范围，默认「归档文件夹」模式；此时数据已就绪，导出只做复制与页面生成

---

## 导出结果结构

```
exports/
└── 导出_20261113_1200/
    ├── manifest.json                 # 批次清单
    └── 群聊名称/
        ├── index.html                # 聊天记录（相对路径，可离线打开）
        ├── 聊天记录.json              # 可选
        ├── 聊天记录.csv               # 可选
        ├── 聊天记录.txt               # 可选
        ├── images/                   # 图片与表情
        ├── videos/                   # 视频（H.264，可播放）
        ├── audio/                    # 语音 WAV
        ├── files/                    # 文件附件（时间_原文件名）
        └── manifest.json             # 会话清单与媒体统计
```

媒体复制优先使用**硬链接**（同盘不额外占空间），失败时自动回退为真实复制。

---

## 数据与隐私

| 内容 | 位置 |
|---|---|
| 配置 | `config.json` |
| 解密数据库 | `data\<账号>\` |
| 图片 / 语音 / 视频缓存 | `media\<账号>\` |
| 导出结果 | `exports\` |

- 程序不发起任何外网请求
- 原始微信数据只读，不会被修改
- 解密后的数据库、密钥文件和导出归档均包含敏感信息，请妥善保管
- 详见 [docs/PRIVACY.md](docs/PRIVACY.md)

---

## 兼容性

| 微信版本 | 密钥方式 | 状态 |
|---|---|---|
| 4.0.x | 内存明文 `x'<key><salt>'` | 理论支持，未广泛实测 |
| 4.1.11+ | `Config.Cipher` XOR 掩码 | 支持 |
| **4.2.0.13** | `Config.Cipher` XOR 掩码 | **已实测：20/20 库** |

微信升级可能导致密钥格式或加密参数变化。详见 [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md)。

---

## 常见问题

**Q：视频有进度条但画面不动？**
视频可能是 HEVC（H.265）编码，浏览器默认不解码。第 4 步「准备数据」会自动把所选会话中的 HEVC 转码为 H.264；请确认第 3 步已选中该会话并重新执行第 4 步。

**Q：提示「未能提取到密钥」？**
请确认微信已登录并保持运行。密钥只存在于登录状态下的进程内存中。

**Q：解密的图片/视频缺失？**
微信只会在查看过之后缓存媒体文件。未缓存的内容会显示「未缓存到本地」占位，无法离线还原。

**Q：双击 exe 完全没反应？**
确认复制的是整个程序文件夹（必须包含 `_internal\`，不能只复制 exe）；查看 exe 同目录的 `启动诊断.log`（启动阶段、OS/.NET/WebView2 环境、pywebview 日志、卡死点）和 `启动错误.log`（启动异常）；确认已安装 WebView2 运行时与 .NET Framework 4.6.2+；如被杀毒软件拦截，请添加信任。临时可运行 `WeChatExporter.exe --browser` 改用系统浏览器打开界面。

**Q：杀毒软件报毒？**
PyInstaller 产物可能被误报，属于常见现象。请添加信任，或直接使用源码运行。

---

## 项目结构

```
app/
  main.py              # pywebview + FastAPI 启动入口
  config.py            # 路径与配置
  api/routes.py        # HTTP 接口
  core/
    discovery.py       # 账号 / 目录 / 版本发现
    keys.py            # 密钥提取（两种策略）
    decrypt.py         # SQLCipher 解密
    media.py           # 图片 / 语音处理，视频索引与按需转码
    prepare.py         # 按所选会话准备媒体数据
    message_parser.py  # 富消息解析
    export.py          # 会话解析与归档导出
    jobs.py            # 后台任务
webui/                 # Vue 3 + Naive UI 前端
packaging/app.spec     # PyInstaller 配置
packaging/icon.ico     # 程序图标（多尺寸）
packaging/version_info.txt  # 文件属性与版本信息
tests/                 # 测试
tools/                 # 辅助脚本（界面截图等）
docs/                  # 架构、使用、开发文档
  screenshots/         # 界面截图（虚构演示数据）
```

---

## 开发与测试

```bash
# 富消息解析测试（离线，使用合成数据）
.venv\Scripts\python tests\test_parser.py

# 对真实数据库抽样验证
set WECHAT_EXPORTER_DB=D:\path\to\message_0.db
.venv\Scripts\python tests\test_parser.py
```

更多内容见 [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) 与 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

---

## 贡献

欢迎提交 Issue 与 Pull Request，请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。
提交前请确保：

- 不包含任何真实聊天记录、密钥、wxid、手机号等个人数据
- 新增解析类型附带合成数据测试
- 遵循现有代码风格

---

## 免责声明

- 本项目仅用于**导出本机、本人账号的聊天数据**，用于个人数据备份与研究
- 请勿用于访问他人数据或任何违法用途
- 本项目与腾讯公司无关，未获得其授权
- 使用本工具产生的任何后果由使用者自行承担；请遵守所在地法律法规及微信服务协议

---

## 致谢

- 密钥提取算法参考 [SmileGrassSky620/wechat-local-reader](https://github.com/SmileGrassSky620/wechat-local-reader)（MIT）
- V2 图片密钥推导思路参考 [qiaodogbear/ChatTrace](https://github.com/qiaodogbear/ChatTrace)（MIT）
- 依赖库：FastAPI、pywebview、PyCryptodome、zstandard、Pillow、pilk、PyAV、Vue 3、Naive UI
- 特别感谢上述开源项目的作者与社区

详见 [NOTICE.md](NOTICE.md)。

## License

[MIT](LICENSE) © 2026 TangGod991021
