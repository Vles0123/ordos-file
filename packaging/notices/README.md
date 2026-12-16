# 生成第三方声明与检查发布包

从项目根目录执行。使用和封装服务相同的 Python 3.12 环境，安装 packaging/macos/build-requirements.txt。在 web 下按锁文件安装依赖后，即可离线读取本地包的版本和许可原文。

~~~sh
.venv-mac/bin/python packaging/notices/generate.py
.venv-mac/bin/python packaging/notices/generate.py --check
~~~

默认目标为 [NOTICE](../../NOTICE/README.md)，可用 --output 指定其他目录。生成器将检查版本约束，读取 Python 的发行包元数据、CPython 随附的 LICENSE.txt、npm 锁文件及各包自带许可，并记录原文的 SHA-256。它保留上游提供的多重许可及例外条款。--check 只做对照，不会更改目录。

- manifest.json 列出组件、版本、发布来源、上游仓库、声明及实际许可文件。平台可选画布组件使用同版本母包提供的许可原文。
- native-components.json 保存 cryptography 已发布的软件物料表中可复核的原生组件信息，以及当前 Python 运行时报告的 OpenSSL、SQLite 和 zlib 版本。它不包含上游构建机路径。
- SHA256SUMS 覆盖许可原文与三个索引文件。替换依赖或解释器后，请重新生成并复核。
- 本工具按发行包提供的资料清点。嵌入式原生代码的上游组件可能只提供许可标识。完整的代码来源调查或特定分发场景的许可审查需另行进行。

## macOS 应用

[构建脚本](../macos/build.sh) 在签名前向临时副本加入 NOTICE，清理安装记录和构建机路径。portable_config.py 仅生成封装时使用的 CPython 元数据副本，保留解释器、ABI 和时区查找所需信息。

inspect_release.py 只用于本项目构建的产物。它复核散列、签名、动态库引用和冻结模块，并检查开发脚本、数据文件、机器目录和常见凭据格式。上游库内置的公开 CI 路径或标准库示例人名与本机工作区路径分开处理。检查失败时仅显示文件名和类别。检查脚本不能排除所有形式的信息泄露。

~~~sh
.venv-mac/bin/python packaging/notices/inspect_release.py ../mac-build/Nexus-macOS-arm64.zip
.venv-mac/bin/python packaging/macos/smoke.py ../mac-build/Nexus-macOS-arm64.zip
~~~

签名后按只读方式检查。压缩包在系统临时目录重新解压，工作台在独立数据目录与回环临时端口静默运行，验证页面资源、服务启动、文档解析、凭证、备份与关闭。全部通过后才发布新 ZIP。若需更新 NOTICE 或网页内容，重新运行完整构建命令，保留签名与包内文件的一致性。
