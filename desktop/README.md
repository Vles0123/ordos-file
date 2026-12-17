# 脉络桌面助手 · 1.3.0

使用者可先看[安装与演示说明](USER-GUIDE.md)。请先启动脉络 1.3 版业务服务，默认地址为 `http://127.0.0.1:18738`。助手是独立客户端，测试目录含 3 份虚构草稿。

**先选工作方式。** 对已经明确归属、可直接入库的工作文件夹，登录助手，预览后确认归集范围。要逐件补充说明或人工复核的材料，请放在归集范围外，使用网页「收件助手」。两条流程各自独立。

## 版本与数据隔离

- 登录前调用 `GET /api/health`，只向返回 `ok=true`、`app=nexus`、版本以 `1.3.` 开头的目标继续登录。误连 A 版时，不发送账号、密码和文档。版本检查用于避免误连。远程部署仍应核对服务地址并使用 HTTPS。
- 助手通过独立的内存 Cookie Jar 接收业务服务发放的 `nexus_research13_session`，不读取浏览器 Cookie，不把会话写入归集索引。退出或重启后需重新登录、选目录、确认授权。
- 默认在当前用户配置根目录下使用 `NexusDesk13`。测试可通过绝对路径 `NEXUS_DESK_13_HOME` 指定独立目录。忽略 A 版变量 `NEXUS_DESK_HOME`。设备密钥独立生成，路径标识按 1.3 版、服务地址、账号、项目和工作目录区分，使用 `deskb11-` 前缀。
- macOS 包名为「脉络桌面助手 1.3.app」，Bundle ID 为 `local.nexus.desk.v13`。Windows 程序为 `NexusDesk13.exe`，Linux 程序为 `nexus-desk-13`。业务服务、助手配置和授权工作目录应分别存放。

## 实现与边界

| 文件 | 作用 |
| --- | --- |
| `main.go`、`app.go`、`ui/` | 控制页只监听 127.0.0.1 随机端口。启动时生成 256 位随机标识，页面从 URL 片段接收后移除片段。接口核对 Host、请求来源、认证头和 JSON 类型 |
| `remote.go` | 使用当前账号调用 `/api/health`、`/api/login`、`/api/state`、`/api/sync` 和 `/api/logout`。拒绝重定向，禁用系统代理，业务写请求带 `X-Nexus: 1` |
| `folder.go`、`guard_*.go` | 用 `os.Root` 限制目录范围，检查路径、链接、文件身份、大小和修改时间。以 HMAC 标识路径，以 SHA-256 校验文件内容 |
| `engine.go` | 单任务单向上传，先核对服务端当前版本，按不超过 2 MiB 的块发送。恢复时以服务端偏移为准。人工确认冲突时校验远端版本和本地内容摘要 |
| `platform_darwin.go`、`shell_darwin.m` | AppKit 窗口、菜单栏、系统目录选择器和非持久 WKWebView |
| `platform_windows.go` | 系统托盘、目录选择器、默认浏览器和当前用户权限应用清单 |
| `platform_unix.go`、`platform_browser.go` | Linux 默认浏览器、可选 Zenity 或 KDialog，支持粘贴绝对路径和终端模式 |
| `packaging/`、`scripts/` | 应用图标、平台清单、演示样本、程序联调和发行构建 |

约每 3 秒检查一次，连续观察到文件身份、大小和修改时间稳定至少 5 秒后才尝试归集。快速连续保存可能合并。若某工具改写内容后保留了这三项元数据，轮询可能漏掉变动。停止任务后重新授权会重新计算内容摘要。未保存编辑和每次按键不会被记录。本机删除、改名或移动文件不会删除服务端既有版本。

## 开发与复测

在本目录运行。需要 Go 1.25 或以上，本次使用 Go 1.27.5。程序无第三方 Go 模块。macOS 原生界面和竞态检测需要 CGo 及相应的编译工具。

```sh
go vet ./...
go test -race -cover -count=1 ./...
go test -race -count=10 ./...
mkdir -p ../../desktop-build/check
go build -buildvcs=false -trimpath -o ../../desktop-build/check/NexusDesk13 .
../../desktop-build/check/NexusDesk13 --version
```

在 macOS 上进行无窗口联调时，使用已安装 `../server/requirements.txt` 依赖的 Python 环境。以下示例假设该环境位于上一层的 `.venv`。脚本自行创建临时演示库，仅使用回环动态端口、虚构账号和样本。邮件固定为本地模式，外部模型和扫描图 OCR 关闭。结束后清理临时库。

```sh
../.venv/bin/python -I -B scripts/acceptance_local.py \
  ../../desktop-build/check/NexusDesk13 ../../desktop-build/check
```

复测发行包时，将第一个参数替换为解压后的可执行文件，并通过 `--samples` 传入包内「示例工作目录」。例如在 Apple 芯片 Mac 上运行以下命令。

```sh
folder=../../desktop-build/check/NexusDesk-1.3-macos-arm64
ditto -x -k ../../desktop-build/release/NexusDesk-1.3-macos-arm64.zip ../../desktop-build/check
../.venv/bin/python -I -B scripts/acceptance_local.py \
  "$folder/脉络桌面助手 1.3.app/Contents/MacOS/NexusDesk13" \
  ../../desktop-build/check --samples "$folder/示例工作目录"
```

成功时输出 `NEXUS_DESKTOP_13_LOCAL_E2E_PASS`。脚本传入 `--no-open`，通过本机控制 API 操作。手动使用该参数时，终端打印的临时控制地址带有认证标识，请勿分享。

可选的图形检查包括 macOS 原生构建的 `--smoke-test`，以及需要 Node.js、Playwright 和 Chromium 的 `scripts/acceptance.cjs`。1.3 已在 Apple 芯片 Mac 上验证网页控制界面与无窗口归集流程，未运行原生图形界面的单独冒烟测试。参见 [1.3 验收](../docs/调研版验收.md) 和 [1.2 历史记录](TEST-REPORT.md)。

## 构建发行包

在 macOS 上安装好所需开发工具后执行。除 Go 外需要 Xcode 命令行工具、Swift 编译器、iconutil、codesign、Python 3.9 或以上、unzip 和 tar。默认不启动图形界面。

```sh
NEXUS_DESK_13_VERIFY_UI=0 bash scripts/release.sh "$PWD/../../desktop-build"
(cd ../../desktop-build/release && shasum -a 256 -c SHA256SUMS)
```

输出目录为指定构建目录下的 `release/`。每份压缩包包含程序、说明、第三方许可和示例草稿。另有独立的中文使用说明和覆盖 5 个平台压缩包的 `SHA256SUMS`。本机商业签名和系统公证仍需由发行方另行安排。
