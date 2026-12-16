# 脉络 Nexus 第三方组件声明

此目录随当前发行版提供。许可证正文按上游发行包原始字节复制，保留作者、版权、例外与许可选项。
每个表格中的组件名链接到对应版本的发行来源。完整文件清单、上游项目链接和 npm 包完整性值见 [manifest.json](manifest.json)。

本次清点包含 22 个 Python 服务运行依赖、8 个浏览器生产依赖，以及 CPython、封装工具和下列补充条目。
Python 清单按构建环境中的实际安装版本及依赖条件解析。前端版本和来源取自 web/package-lock.json。
macOS 封装使用一份 CPython 构建参数副本，清空含有临时编译路径的字段，保留运行所需的 ABI 和时区配置。原解释器安装保持不变。

PyInstaller 的引导程序例外、运行时钩子条款及完整许可正文见其 COPYING.txt。Lucide 的原文还包含源自 Feather 的 MIT 声明。
PDF.js 随包提供的附加许可一同保留。可选 Node.js 原生画布包和各平台变体按锁文件列出，变体共用同版本母包提供的 MIT 正文。浏览器构建未分发这些平台二进制。

[原生组件补充清单](native-components.json) 记录 cryptography 发行包所附的软件物料表中的版本、来源与许可声明，以及本次 Python 运行时报告的部分原生库版本。该清单未逐个收录所有嵌入式 C 或 Rust 上游项目的独立源码许可文件。
所有许可文件与清单的 SHA-256 可在 [SHA256SUMS](SHA256SUMS) 中核对。

## Python 解释器与标准库

| 组件与发行来源 | 版本 | 上游许可标识 | 原文 |
| --- | --- | --- | --- |
| [CPython](https://github.com/python/cpython/tree/v3.12.16) | 3.12.16 | PSF-2.0 + historical notices | [LICENSE.txt](licenses/interpreter/CPython-3.12.16/LICENSE.txt) |

## 服务端运行依赖

| 组件与发行来源 | 版本 | 上游许可标识 | 原文 |
| --- | --- | --- | --- |
| [annotated-doc](https://pypi.org/project/annotated-doc/0.0.7/) | 0.0.7 | MIT | [LICENSE](licenses/python/annotated-doc-0.0.7/LICENSE) |
| [annotated-types](https://pypi.org/project/annotated-types/0.8.0/) | 0.8.0 | MIT | [LICENSE](licenses/python/annotated-types-0.8.0/LICENSE) |
| [anyio](https://pypi.org/project/anyio/4.16.0/) | 4.16.0 | MIT | [LICENSE](licenses/python/anyio-4.16.0/LICENSE) |
| [argon2-cffi](https://pypi.org/project/argon2-cffi/25.1.0/) | 25.1.0 | MIT | [LICENSE](licenses/python/argon2-cffi-25.1.0/LICENSE) |
| [argon2-cffi-bindings](https://pypi.org/project/argon2-cffi-bindings/26.2.0/) | 26.2.0 | MIT | [LICENSE](licenses/python/argon2-cffi-bindings-26.2.0/LICENSE) |
| [cffi](https://pypi.org/project/cffi/2.1.1/) | 2.1.1 | MIT-0 | [LICENSE](licenses/python/cffi-2.1.1/LICENSE) |
| [click](https://pypi.org/project/click/8.5.1/) | 8.5.1 | BSD-3-Clause | [LICENSE.txt](licenses/python/click-8.5.1/LICENSE.txt) |
| [cryptography](https://pypi.org/project/cryptography/51.0.1/) | 51.0.1 | Apache-2.0 OR BSD-3-Clause | [LICENSE](licenses/python/cryptography-51.0.1/LICENSE) · [LICENSE.APACHE](licenses/python/cryptography-51.0.1/LICENSE.APACHE) · [LICENSE.BSD](licenses/python/cryptography-51.0.1/LICENSE.BSD) |
| [defusedxml](https://pypi.org/project/defusedxml/0.7.1/) | 0.7.1 | PSFL | [LICENSE](licenses/python/defusedxml-0.7.1/LICENSE) |
| [fastapi](https://pypi.org/project/fastapi/0.168.1/) | 0.168.1 | MIT | [LICENSE](licenses/python/fastapi-0.168.1/LICENSE) |
| [h11](https://pypi.org/project/h11/0.16.0/) | 0.16.0 | MIT | [LICENSE.txt](licenses/python/h11-0.16.0/LICENSE.txt) |
| [idna](https://pypi.org/project/idna/3.22/) | 3.22 | BSD-3-Clause | [LICENSE.md](licenses/python/idna-3.22/LICENSE.md) |
| [opentelemetry-api](https://pypi.org/project/opentelemetry-api/1.46.1/) | 1.46.1 | Apache-2.0 | [LICENSE](licenses/python/opentelemetry-api-1.46.1/LICENSE) |
| [pycparser](https://pypi.org/project/pycparser/3.12/) | 3.12 | BSD-3-Clause | [LICENSE](licenses/python/pycparser-3.12/LICENSE) |
| [pydantic](https://pypi.org/project/pydantic/2.14.4/) | 2.14.4 | MIT | [LICENSE](licenses/python/pydantic-2.14.4/LICENSE) |
| [pydantic_core](https://pypi.org/project/pydantic-core/2.50.5/) | 2.50.5 | MIT | [LICENSE](licenses/python/pydantic-core-2.50.5/LICENSE) |
| [pypdf](https://pypi.org/project/pypdf/7.4.0/) | 7.4.0 | BSD-3-Clause | [LICENSE](licenses/python/pypdf-7.4.0/LICENSE) |
| [python-multipart](https://pypi.org/project/python-multipart/0.0.34/) | 0.0.34 | Apache-2.0 | [LICENSE.txt](licenses/python/python-multipart-0.0.34/LICENSE.txt) |
| [starlette](https://pypi.org/project/starlette/1.10.0/) | 1.10.0 | BSD-3-Clause | [LICENSE.md](licenses/python/starlette-1.10.0/LICENSE.md) |
| [typing-inspection](https://pypi.org/project/typing-inspection/0.4.5/) | 0.4.5 | MIT | [LICENSE](licenses/python/typing-inspection-0.4.5/LICENSE) |
| [typing_extensions](https://pypi.org/project/typing-extensions/4.16.0/) | 4.16.0 | PSF-2.0 | [LICENSE](licenses/python/typing-extensions-4.16.0/LICENSE) |
| [uvicorn](https://pypi.org/project/uvicorn/0.57.0/) | 0.57.0 | BSD-3-Clause | [LICENSE.md](licenses/python/uvicorn-0.57.0/LICENSE.md) |

## macOS 封装工具与随附运行组件

| 组件与发行来源 | 版本 | 上游许可标识 | 原文 |
| --- | --- | --- | --- |
| [altgraph](https://pypi.org/project/altgraph/0.17.5/) | 0.17.5 | MIT | [LICENSE](licenses/freezer/altgraph-0.17.5/LICENSE) |
| [macholib](https://pypi.org/project/macholib/1.16.4/) | 1.16.4 | MIT | [LICENSE](licenses/freezer/macholib-1.16.4/LICENSE) |
| [packaging](https://pypi.org/project/packaging/26.4/) | 26.4 | Apache-2.0 OR BSD-2-Clause | [LICENSE](licenses/freezer/packaging-26.4/LICENSE) · [LICENSE.APACHE](licenses/freezer/packaging-26.4/LICENSE.APACHE) · [LICENSE.BSD](licenses/freezer/packaging-26.4/LICENSE.BSD) |
| [pyinstaller](https://pypi.org/project/pyinstaller/6.22.3/) | 6.22.3 | GPL-2.0-or-later + Bootloader Exception, Apache-2.0 runtime hooks | [COPYING.txt](licenses/freezer/pyinstaller-6.22.3/COPYING.txt) |
| [pyinstaller-hooks-contrib](https://pypi.org/project/pyinstaller-hooks-contrib/2026.11/) | 2026.11 | GPL-2.0-or-later, Apache-2.0 runtime hooks | [LICENSE](licenses/freezer/pyinstaller-hooks-contrib-2026.11/LICENSE) |
| [setuptools](https://pypi.org/project/setuptools/84.2.1/) | 84.2.1 | MIT | [LICENSE](licenses/freezer/setuptools-84.2.1/LICENSE) |

## 浏览器生产依赖

| 组件与发行来源 | 版本 | 上游许可标识 | 原文 |
| --- | --- | --- | --- |
| [@noble/hashes](https://registry.npmjs.org/@noble/hashes/-/hashes-2.0.1.tgz) | 2.0.1 | MIT | [LICENSE](licenses/web/noble-hashes-2.0.1/LICENSE) |
| [diff](https://registry.npmjs.org/diff/-/diff-8.0.4.tgz) | 8.0.4 | BSD-3-Clause | [LICENSE](licenses/web/diff-8.0.4/LICENSE) |
| [fflate](https://registry.npmjs.org/fflate/-/fflate-0.8.4.tgz) | 0.8.4 | MIT | [LICENSE](licenses/web/fflate-0.8.4/LICENSE) |
| [lucide-react](https://registry.npmjs.org/lucide-react/-/lucide-react-0.577.0.tgz) | 0.577.0 | ISC + MIT (Feather portions) | [LICENSE](licenses/web/lucide-react-0.577.0/LICENSE) |
| [pdfjs-dist](https://registry.npmjs.org/pdfjs-dist/-/pdfjs-dist-5.7.284.tgz) | 5.7.284 | Apache-2.0 | [LICENSE](licenses/web/pdfjs-dist-5.7.284/LICENSE) · [LICENSE](licenses/web/pdfjs-dist-5.7.284/cmaps/LICENSE) · [LICENSE](licenses/web/pdfjs-dist-5.7.284/iccs/LICENSE) · [LICENSE_FOXIT](licenses/web/pdfjs-dist-5.7.284/standard_fonts/LICENSE_FOXIT) · [LICENSE_LIBERATION](licenses/web/pdfjs-dist-5.7.284/standard_fonts/LICENSE_LIBERATION) · [LICENSE_JBIG2](licenses/web/pdfjs-dist-5.7.284/wasm/LICENSE_JBIG2) · [LICENSE_OPENJPEG](licenses/web/pdfjs-dist-5.7.284/wasm/LICENSE_OPENJPEG) · [LICENSE_PDFJS_JBIG2](licenses/web/pdfjs-dist-5.7.284/wasm/LICENSE_PDFJS_JBIG2) · [LICENSE_PDFJS_OPENJPEG](licenses/web/pdfjs-dist-5.7.284/wasm/LICENSE_PDFJS_OPENJPEG) · [LICENSE_PDFJS_QCMS](licenses/web/pdfjs-dist-5.7.284/wasm/LICENSE_PDFJS_QCMS) · [LICENSE_QCMS](licenses/web/pdfjs-dist-5.7.284/wasm/LICENSE_QCMS) |
| [react](https://registry.npmjs.org/react/-/react-19.3.1.tgz) | 19.3.1 | MIT | [LICENSE](licenses/web/react-19.3.1/LICENSE) |
| [react-dom](https://registry.npmjs.org/react-dom/-/react-dom-19.3.1.tgz) | 19.3.1 | MIT | [LICENSE](licenses/web/react-dom-19.3.1/LICENSE) |
| [scheduler](https://registry.npmjs.org/scheduler/-/scheduler-0.28.0.tgz) | 0.28.0 | MIT | [LICENSE](licenses/web/scheduler-0.28.0/LICENSE) |

## PDF.js 的可选 Node.js 平台组件

| 组件与发行来源 | 版本 | 上游许可标识 | 原文 |
| --- | --- | --- | --- |
| [@napi-rs/canvas](https://registry.npmjs.org/@napi-rs/canvas/-/canvas-0.1.100.tgz) | 0.1.100 | MIT | [LICENSE](licenses/web-optional/napi-rs-canvas-0.1.100/LICENSE) |
| [@napi-rs/canvas-android-arm64](https://registry.npmjs.org/@napi-rs/canvas-android-arm64/-/canvas-android-arm64-0.1.100.tgz) | 0.1.100 | MIT | [LICENSE](licenses/web-optional/napi-rs-canvas-0.1.100/LICENSE) |
| [@napi-rs/canvas-darwin-arm64](https://registry.npmjs.org/@napi-rs/canvas-darwin-arm64/-/canvas-darwin-arm64-0.1.100.tgz) | 0.1.100 | MIT | [LICENSE](licenses/web-optional/napi-rs-canvas-0.1.100/LICENSE) |
| [@napi-rs/canvas-darwin-x64](https://registry.npmjs.org/@napi-rs/canvas-darwin-x64/-/canvas-darwin-x64-0.1.100.tgz) | 0.1.100 | MIT | [LICENSE](licenses/web-optional/napi-rs-canvas-0.1.100/LICENSE) |
| [@napi-rs/canvas-linux-arm-gnueabihf](https://registry.npmjs.org/@napi-rs/canvas-linux-arm-gnueabihf/-/canvas-linux-arm-gnueabihf-0.1.100.tgz) | 0.1.100 | MIT | [LICENSE](licenses/web-optional/napi-rs-canvas-0.1.100/LICENSE) |
| [@napi-rs/canvas-linux-arm64-gnu](https://registry.npmjs.org/@napi-rs/canvas-linux-arm64-gnu/-/canvas-linux-arm64-gnu-0.1.100.tgz) | 0.1.100 | MIT | [LICENSE](licenses/web-optional/napi-rs-canvas-0.1.100/LICENSE) |
| [@napi-rs/canvas-linux-arm64-musl](https://registry.npmjs.org/@napi-rs/canvas-linux-arm64-musl/-/canvas-linux-arm64-musl-0.1.100.tgz) | 0.1.100 | MIT | [LICENSE](licenses/web-optional/napi-rs-canvas-0.1.100/LICENSE) |
| [@napi-rs/canvas-linux-riscv64-gnu](https://registry.npmjs.org/@napi-rs/canvas-linux-riscv64-gnu/-/canvas-linux-riscv64-gnu-0.1.100.tgz) | 0.1.100 | MIT | [LICENSE](licenses/web-optional/napi-rs-canvas-0.1.100/LICENSE) |
| [@napi-rs/canvas-linux-x64-gnu](https://registry.npmjs.org/@napi-rs/canvas-linux-x64-gnu/-/canvas-linux-x64-gnu-0.1.100.tgz) | 0.1.100 | MIT | [LICENSE](licenses/web-optional/napi-rs-canvas-0.1.100/LICENSE) |
| [@napi-rs/canvas-linux-x64-musl](https://registry.npmjs.org/@napi-rs/canvas-linux-x64-musl/-/canvas-linux-x64-musl-0.1.100.tgz) | 0.1.100 | MIT | [LICENSE](licenses/web-optional/napi-rs-canvas-0.1.100/LICENSE) |
| [@napi-rs/canvas-win32-arm64-msvc](https://registry.npmjs.org/@napi-rs/canvas-win32-arm64-msvc/-/canvas-win32-arm64-msvc-0.1.100.tgz) | 0.1.100 | MIT | [LICENSE](licenses/web-optional/napi-rs-canvas-0.1.100/LICENSE) |
| [@napi-rs/canvas-win32-x64-msvc](https://registry.npmjs.org/@napi-rs/canvas-win32-x64-msvc/-/canvas-win32-x64-msvc-0.1.100.tgz) | 0.1.100 | MIT | [LICENSE](licenses/web-optional/napi-rs-canvas-0.1.100/LICENSE) |

## 网页构建工具补充说明

| 组件与发行来源 | 版本 | 上游许可标识 | 原文 |
| --- | --- | --- | --- |
| [rollup](https://registry.npmjs.org/rollup/-/rollup-4.71.0.tgz) | 4.71.0 | MIT | [LICENSE.md](licenses/web-tools/rollup-4.71.0/LICENSE.md) |
| [vite](https://registry.npmjs.org/vite/-/vite-7.3.8.tgz) | 7.3.8 | MIT | [LICENSE.md](licenses/web-tools/vite-7.3.8/LICENSE.md) |
