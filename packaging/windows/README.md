# 脉络 1.3 版 · Windows x64 便携演示服务

在 Windows 10 / 11 x64 目标机上，将整个 ZIP 解压后双击 `01-启动演示.cmd`，用 `ops` 打开“收件助手”。详细步骤及虚构样张见 [使用说明](使用说明.txt)。本包以登录用户权限启动前台服务，无需系统 Python、Docker、管理员权限或额外下载。

## 隔离方式

| 项目 | 1.3 版 | 已交付的 1.0 A 版 |
| --- | --- | --- |
| 包内顶层目录 | `NexusDemo-1.3` | `NexusDemo` |
| 网页与接口 | `http://127.0.0.1:18738/` | `http://127.0.0.1:8731/` |
| 业务目录 | `%LOCALAPPDATA%\NexusFiles\Demo13` | `%LOCALAPPDATA%\NexusFiles\Demo` |
| 进程标记 | `%LOCALAPPDATA%\NexusFiles\Control13` | `%LOCALAPPDATA%\NexusFiles\Control` |

1.3 版使用单独的 `nexus_research13_session` 登录 Cookie。启动时检查版本号、Cookie 名、仅在本机模拟发件、关闭模型与收件 OCR。当前进程及其子进程清除继承的 `NEXUS_*` 变量，只写入演示配置。程序不注册 Windows 系统服务、不添加启动项，不修改注册表、系统 PATH 或防火墙。

启动器独占回环端口，等待 `/api/health?menu=true` 确认 1.3 版网页就绪后调用默认浏览器。同一副本再次启动时检查运行标记与服务状态。端口已被其他程序占用时会报错，不会打开陌生页面。停止脚本只为本目录本次运行的随机标识提交本机文件请求。服务优雅退出后清理标记，不提供网络关闭接口，也不按进程名或端口结束程序。

同一 Windows 用户的 1.3 版副本共用 1.3 版数据。先停止旧副本再更新，不要将 A 版数据库复制到 1.3 版。演示使用公开初始口令，请勿暴露给其他主机或上传真实业务材料。

## 收件、归集和可选服务

- **浏览器收件**支持本机上传、私聊和群来源演示。样张随网页放在 `app/web/dist/intake/`。本包包含 Pillow，可校验并预览静态 JPEG、PNG、WebP，PDF 有文字层时可提取文字。照片和扫描件可人工补充说明，待核材料需经权限与版本复核。
- **桌面助手**为另一个独立包。若使用此前的 `NexusDesk-windows-amd64.zip`，将默认服务地址手动切换至 `http://127.0.0.1:18738`。经登录、选项目、目录预览和明确授权后，稳定保存的支持文件将单向归到指定项目。详情见 [桌面助手说明](../../desktop/USER-GUIDE.md)。
- **可选能力**请在独立服务环境配置。便携版不带飞书 SDK、企业密钥或 OCR 模型。即使本机继承了相应变量，启动器也会关闭外部接入。真实试点见 [飞书连接器](../../connectors/feishu/README.md) 和 [收件本地识别](../../docs/收件本地识别.md)，后者使用独立的 CPython 3.12 环境。

## 从源码复现

在项目根目录操作。构建机需要 Python 3.11 或更新版本、`packaging` 或 `pip`。首次下载还需 `curl` 和 HTTPS。请保留 `server`、`web/dist`、网页依赖清单与锁文件、`desktop/示例工作目录`、`NOTICE`。若前端有改动，先完成网页构建。

预检可独立运行，结果写入 `preflight-stage.txt` 指向的暂存目录，不会创建或替换发行包。前端仍在开发时请检查预检输出的网页提示。

```sh
python3 -B packaging/windows/build.py --output ../windows-build --preflight
python3 -B packaging/windows/verify_release.py --stage "$(cat ../windows-build/preflight-stage.txt)"
```

正式打包与重新验证如下。已取得完整缓存时，可在构建命令附加 `--offline`。

```sh
python3 -B packaging/windows/build.py --output ../windows-build
python3 -B packaging/windows/verify_release.py ../windows-build/release/NexusDemo-1.3-windows-amd64.zip
```

生成物位于 `../windows-build/release/`，包括 `NexusDemo-1.3-windows-amd64.zip`、`SHA256SUMS` 和 `Windows 1.3 版演示服务使用说明.txt`。每次构建创建独立暂存目录。正式构建检查收件入口和两份演示样张，ZIP 完成校验后才替换同名发行包。

## 运行时与来源

- 使用 [CPython 3.14.11 官方 Windows embeddable package (64-bit)](https://www.python.org/downloads/release/python-31411/)，压缩包 SHA-256 为 `52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964`。[内嵌解释器说明](https://docs.python.org/3.14/using/windows.html#the-embeddable-package)介绍了独立运行方式。
- `runtime/python314._pth` 仅包含标准库、运行时目录、应用和包内依赖。PDF / Office 解析调用 `sys.executable -I indexer.py --parse-document`，沿用相同的隔离解释器和搜索路径。
- [来源锁文件](sources.lock.json) 记录 23 个 wheels 的版本、原始网址、PyPI 元数据和 SHA-256。新增 [Pillow 13.0.0](https://pypi.org/project/pillow/13.0.0/#files) 的 CPython 3.14 Windows x64 wheel 摘要为 `f7cbb7a64e7ec664775195e4f81923bc8a93d9451b963f844e59118f63147a7a`。构建时检查平台标签、依赖关系、每包 RECORD 和许可文件。网页许可按 `NOTICE` 和 npm 锁文件检查，包含 PDF.js 相关附加许可。
- 仅在计划更新依赖时执行 `python3 -B packaging/windows/lock_sources.py --cache ../windows-build/fresh-cache`，复核锁文件差异后再重新构建和验收。普通重打无需这一步。

## 测试范围

`03-运行自检.cmd` 使用新建的临时数据库和随机回环端口，不动已有演示库。它检查安装包摘要、依赖、Word 与 PDF 子进程、主页、两个角色登录、分块续传和去重。收件测试用 HTTP 取得随包的北牧发票练习单与交付图片，检查票号 FP-0128、129,600 元、项目和版本差异。另测 JPG 与 WebP 收件、预览原件一致性、模拟群绑定、私聊补话、过期复核拒绝、人工归档、错误图片拒绝和浏览器冒充飞书来源拒绝。

已在 macOS 上对暂存文件做静态预检，覆盖 45 个 AMD64 PE 二进制、普通 DLL 导入、依赖与许可、Windows 保留名和大小写冲突、UTF-8 文件名、CMD 的 ASCII / CRLF 格式、网页资源及相对路径。正式 ZIP 校验还会解压至含中文和空格的路径，复核文件摘要及网页分块依赖。

同版本 CPython 3.14.11 和 macOS 原生依赖通过内置自检、重复启动、其他副本不能误停、重启后数据保留、A 版目录隔离测试。另在禁用 site 的临时副本中用 12 个同版本主机原生扩展及其库替代 Windows 扩展，检查进程启动、占用端口拒绝、停止与退出。主机扩展不随 Windows 包分发。

如有与锁文件对应的主机 Python 环境，可追加以下可移植代码测试。

```sh
python3.14 -B packaging/windows/verify_release.py ../windows-build/release/NexusDemo-1.3-windows-amd64.zip --exercise-local
```

**尚未在 Windows 实机执行。** 没有运行 Windows 原生 DLL 或 CMD，没有唤起默认浏览器。实际桌面端策略、文件锁和默认浏览器启动仍需在目标机核验。程序未做企业代码签名。

本次发行文件的校验值见交付目录中的校验清单。已对压缩包、原生依赖和可移植逻辑做测试，尚未在 Windows 实机启动。
