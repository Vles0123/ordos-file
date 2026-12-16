# 脉络 Nexus · 文件关系智能管理系统

EAD 鄂尔多斯黑客松开放赛道作品，面向暖城羊草的文件管理命题。v1.2 使用合成订单演示，尚未在命题企业生产环境验收。

客户要去年发出的交付清单。台账还指向 V2，项目里已改到 V3。脉络可以沿客户、合同、邮件与开票记录找回当时的附件，并说明两版差在哪里。

1.2 版在文件列表和详情里显示项目、关联强度、查询依据和各版本的凭证。可查看飞书收件来源，逐行比较两个版本，或从旧版追加新版本。安装包内仅含虚构业务资料，不含企业凭据或人员绑定。

## 快速启动

安装 Docker 和 Docker Compose 后运行以下命令。首次构建需要联网。网页已构建，查看示例无需申请飞书账号或模型密钥。

~~~sh
git clone https://github.com/Vles0123/ordos-file.git
cd ordos-file
docker compose up -d --build --wait
~~~

打开 [本机工作台](http://127.0.0.1:18736/)，选「老板」或「综合管理」，在「文件库」中搜索「第二批」。默认使用虚构数据和公开演示密码。请仅在本机试用，勿上传真实业务资料。使用 `docker compose down` 退出，数据卷会保留。

## 其他运行方式

| 环境 | 开始使用 | 保存与退出 |
| --- | --- | --- |
| Apple 芯片 Mac，macOS 13 或以上 | 按 [构建说明](packaging/macos/README.md) 生成并解压 Mac 包，打开「脉络 Nexus 1.2.app」。详见 [Mac 独立版](docs/Mac独立版.md) | 菜单栏退出，数据在用户资源库 Application Support/NexusFiles12/Demo |
| Windows 10 或 11 x64 | 按 [构建说明](packaging/windows/README.md) 生成并解压 Windows 包，先运行 03-运行自检.cmd，再运行 01-启动演示.cmd。详见 [Windows 独立版](docs/Windows独立版.txt) | 用 02-停止演示.cmd 退出。目录为 %LOCALAPPDATA%\NexusFiles\Demo12 |
| Docker Compose | 在本目录运行下列命令。发行源码内有构建好的 web/dist | 服务绑定本机，数据保留在独立项目卷 |
| Python 3.12 | 参考[服务配置](server/OPERATIONS.md)。使用本机识别、飞书接收器时优先选这一种 | 单进程，本地数据目录可配置 |

如 18736 已占用，可在项目根目录用 .env 指定 NEXUS_PORT。Mac 独立程序以菜单显示的端口为准。

独立运行的发行包之间不共享数据。请为新版本单独创建数据目录。要让多台电脑协作，管理员需部署共用服务和内网 HTTPS，并把网页和桌面助手都指向同一个服务。演示库只适合虚构资料。

## 先看文件和项目

点「综合管理」，打开「文件库」，搜「北牧 第二批」。点击交付清单的「查看依据」。展开后能看到项目、合同号、各版本引用和项目图谱入口。两个以上项目会逐项显示。仅有客户名称时，页面不推断项目。

- **强关联**表示文件已有项目归属，或所选版本有该项目的直接业务引用。核对发件状态时请继续查看凭证。
- **中关联**表示其他版本有明确引用，或可见资料里出现完整的合同号或项目全名。前者标出凭证所属版本，后者提示待核对。
- **弱关联**表示有同一个商机作为线索。仅供核对的建议不会修改项目、台账或权限。

点击「开票凭证 FP-0128」返回 V2。打开「版本对比」查看 V2 到 V3 的变化。回到「文件预览」，选中 V2，点击「恢复为新版本」会向文档追加 V4 并记入审计，旧版和原来的凭证均保留。若只想查看差异，在确认框取消即可。详见[文件关系与版本说明](web/DESIGN.md)。

## 再试这两份收件

1. 点「综合管理」，打开右上角「收件助手」。选「转发演示发票」。练习单 FP-0128 与已登记的 129,600 元一致。
2. 展开关联清单。开票附件 V2 为 120 吨，库内 V3 为 118.5 吨。按每吨 1,080 元计算，新版少 1,620 元。先看差异，再决定是否补存附件。归档不会改动开票金额。
3. 试「群内交付照」。核对第二批说明和项目。可以先暂存再恢复，确认后在文件的「业务凭证」里查看提交来源。照片需另附签收凭据。
4. 搜「北牧 2025 第二批 发的是哪一版」，核验留档邮件并与 V3 对比。用 [核验样例](examples/核验样例/) 中的两份 PDF 验证改名和同名两种情况。
5. 用另一个浏览器配置登录销售，验证无权读取北牧。用老板查看项目、审批和授权。可以在审计副本中试改一条，独立核验。

可单独使用 [发票练习单](web/public/intake/invoice.pdf) 和 [交付照片样图](web/public/intake/delivery.png)。材料均为合成测试资料。

## 演示身份

| 角色 | 用户名 | 演示密码 | 适合验证 |
| --- | --- | --- | --- |
| 老板 | boss | Boss@2026 | 核对项目、审批与授权、审计、加密备份 |
| 综合管理 | ops | Ops@2026 | 核对收件、票款与交付、发件留档 |
| 销售 | sales | Sales@2026 | 维护青禾，提交审批，验证客户访问边界 |

演示页有快捷登录。正式试点评估时使用空白数据目录、关闭演示模式并单独配置三组口令。请先阅读[试点边界](docs/未完成清单.md)。

## 可选接入

飞书的[脱敏辅助判断](packaging/cloud/README.md)默认关闭。安装包不含外部模型密钥。

- [飞书收件器](connectors/feishu/README.md)提供授权范围、环境配置、服务端角色映射、测试和停用方式。群默认关闭。收件机器人已在单人环境使用虚构样张联调。工作卡片为本地交互原型。企业微信与微信 OpenClaw 均未接入。
- [本机 OCR 与模型](docs/收件本地识别.md)说明图片文字、扫描 PDF 和原句引用。无需模型即可使用内置样例、核对金额、查看差异与归档。
- [桌面助手](desktop/USER-GUIDE.md)是独立可选程序。员工选择一个工作目录并授权后，稳定写入磁盘的文件才会归集。可在桌面助手中选项目、暂停、核对冲突。
- 演示发件只在本地保存 EML。单独部署可配置企业 SMTP 和留档抄送。演示中没有向北牧或其他真实客户发出交付邮件。

## 从源码复验

使用 Node.js 22 和 Python 3.12。以下为 macOS 或 Linux 命令。构建及首次安装依赖需要网络。大文件回归需至少 3 GiB 临时空间。

~~~sh
npm --prefix web ci
npm --prefix web run build
node tests/desk/association_rules.cjs
python3.12 -m venv .venv
.venv/bin/python -m pip install -r tests/server-requirements.txt -r connectors/feishu/requirements-test.txt
NEXUS_TEST_LARGE=1 .venv/bin/python -B -m pytest -rs -p no:cacheprovider -q tests/server_tests connectors/feishu/tests
.venv/bin/python -B tests/loopback_mail.py
~~~

基础环境会跳过需要本机 OCR 的用例。若要复现本次 514 项完整测试，在同一 Python 3.12 环境执行以下命令。模型推理只使用包内合成样例，完整测试套件不需要真实飞书账号。

~~~sh
.venv/bin/python -m pip install --only-binary=:all: -r server/requirements-intake-ocr.txt
NEXUS_TEST_LARGE=1 .venv/bin/python -B -m pytest -rs -p no:cacheprovider -q tests/server_tests connectors/feishu/tests
~~~

- [验收记录](docs/验收报告.md)　[待完成事项](docs/未完成清单.md)　[企业试点记录办法](docs/试点记录办法.md)
- [工作台验收](tests/desk/README.md)　[收件界面验收](tests/intake/README.md)　[业务流程验收](tests/business/README.md)
- [Mac 构建](packaging/macos/README.md)　[Windows 构建](packaging/windows/README.md)　[桌面助手构建](desktop/README.md)
- [第三方组件](NOTICE/README.md)　[设计参考与标识](BRANDS.md)
