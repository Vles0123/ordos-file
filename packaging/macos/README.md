# 脉络 Nexus 1.3 · 文件关系

这是 Apple 芯片 Mac 的本地演示应用，目标系统为 macOS 13 或以上。原生菜单栏程序负责启动和关闭本机服务，工作台在默认浏览器中使用。包内含虚构样例、网页、Python 运行时和服务端。运行时无需安装 Python、Node.js、Docker 或其他模型。

## 打开和退出

1. 将 `Nexus-1.3.1-macOS-arm64.zip` 解压至本机非同步目录，保留完整的“脉络 Nexus 1.3.app”。
2. 双击应用，等默认浏览器打开。菜单栏图标能重新打开工作台、进入 1.3 版数据目录或退出。
3. 工作台使用 `127.0.0.1` 上的本机服务。首选端口为 `18738`，已被占用时会由系统分配空闲端口，实际地址显示在菜单里。启动器不会接入或关闭已占用端口的其他服务。
4. 退出前请等上传、归档和备份操作完成。退出菜单栏程序会关闭它启动的服务。数据在下次启动时保留，更换应用或演示机前请先导出并校验加密备份。

1.3 版的标识为 `local.nexusfiles.research.v13`，数据保存在 `~/Library/Application Support/NexusFiles13/Demo`，服务日志为该目录的 `service.log`。1.3 版使用独立的浏览器登录 Cookie，不读取或迁移 A 版演示目录。同一 1.3 版目录同一时间只允许一份应用写入。

## 本地演示范围

- 收件助手提供带文字的发票练习单和交付图片。PDF 有文字层时可提取原文，图片使用项目绑定与补充说明辅助分类。票款记录需要人工确认。此应用未附带图片 OCR 模型。需要简中识别时，请使用 [独立 Python 服务端的可选依赖](../../docs/收件本地识别.md)。
- 仅使用本地模拟发件和虚构工作场景。应用不采用外部邮件账户、飞书租户或企业微信配置，不会向外部邮箱、联系人或项目群自动发送消息。正式接入请单独配置服务与连接器。
- 本机模型默认关闭。可在菜单中允许使用本机已有的 `qwen-fast`，重启后仅探测本机 `127.0.0.1:11434`，不会下载模型。关闭后重启即可停用。此开关只影响可选的资料分析。
- 此版本使用本机临时签名，未经 Apple Developer ID 签名和公证。其他 Mac 可能因系统安全策略无法首次打开。可在本机从源码构建，或参考[标准服务部署](../../server/OPERATIONS.md)。图形菜单和目标机器的首次启动策略应单独实测。云同步目录可能为应用额外附加 Finder 显示信息，影响签名检查。请分发经过复验的 ZIP。

## 独立构建

需要 Apple 芯片 Mac、Xcode 命令行工具、arm64 CPython 3.12 及可用的前端工具链。以下命令从含有 `web/`、`server/` 和 `packaging/` 的源码根目录执行。构建服务使用专属虚拟环境，避免收集开发工具和可选 OCR 依赖。

```sh
python3.12 -m venv ../mac-build/.venv
../mac-build/.venv/bin/python -m pip install -r packaging/macos/build-requirements.txt
npm --prefix web ci
npm --prefix web run build
NEXUS_PREFLIGHT=1 bash packaging/macos/build.sh
```

预检成功后，包保存在项目同级 `mac-build/preflight/`。正式构建时运行 `bash packaging/macos/build.sh`，成功后替换 `mac-build/` 中同名的 1.3 版应用和 ZIP。可以用绝对路径设置 `NEXUS_BUILD_DIR` 和 `NEXUS_BUILD_PYTHON`。若使用预先构建的网页，可通过 `NEXUS_WEB_DIR` 指定目录，源码的 `web/node_modules` 仍需可用于生成第三方组件声明。

打包过程在独立目录中生成并验证 NOTICE，复制网页后仅调整副本的浏览器标题。图标由同一份 `mark.svg` 渲染。PyInstaller 配方保留一份签名的 Pillow 动态库，检查收件模块、图片读取模块、文档解析、外部路径和第三方声明，并排除 OCR 引擎与模型文件。ZIP 使用 UTF-8 文件名，保留可执行权限。

## 复验发布包

```sh
archive="../mac-build/preflight/Nexus-1.3.1-macOS-arm64.zip"
../mac-build/.venv/bin/python packaging/macos/release.py "$archive"
../mac-build/.venv/bin/python packaging/macos/smoke.py "$archive"
```

检查程序会在临时目录解压、复核本机签名，再用独立临时数据、空闲端口和临时用户目录运行同一启动器。它不会创建图形应用窗口或打开浏览器。检查涵盖本机登录、网页资源逐字节对照、PDF 与 Office 解析、模拟私聊发票与项目群图片、PNG、JPEG 与 WebP 编解码、消息去重、人工补存、留档邮件、备份和审计。还会验证端口占用时回退且不访问原服务、同一工作区的进程互斥、两个工作区相互独立、退出与重启后数据保留。
