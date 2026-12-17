# 脉络 Nexus · 文件关系智能管理系统

鄂尔多斯 EAD 黑客松开放赛道「文件关系智能管理系统」。1.3.1 把跟进任务、分期回款、退回补件与项目验收关联到原始文件和办理人。保留企业走访、机会匹配、跨月回看和可选的 NAS 加密备份转存。示例数据均为虚构，尚未在企业生产环境验收。

四月建了一个能效诊断项目，十一月客户又补发一张调研表。经办人可以把复访归回四月的项目，核对年用电量的变化，保留原件，再从换热器结垢记录找到可能合适的科研成果。

- [1.3.1 业务流程与验收](docs/流程版验收.md) · [经营工作台统计口径](docs/经营工作台与系统对接.md) · [NAS 转存与恢复](connectors/nas/README.md)
- [企业走访与机会匹配](docs/企业走访与机会匹配.md) · [空白 Excel 试用表](web/public/research/visit-template.xlsx) · [本机资料接入协议](connectors/resources/README.md)
- [1.3 测试范围](docs/调研版验收.md) · [服务部署与恢复](server/OPERATIONS.md)

## 快速启动

在 1.3.1 源码中找到含 compose.yaml 的项目根目录，运行以下命令。需预装 Docker 和 Docker Compose。首次构建需要联网。网页已构建，查看示例无需申请飞书账号或模型密钥。

~~~sh
docker compose up -d --build --wait
~~~

打开 [工作台](http://127.0.0.1:18738/#/home)，选「老板」。首次创建的演示库里，点「星河牧场节能诊断」，看李娜需要补交哪些材料。应收余额 8 万元中，只有 1 万元已逾期。切换到销售提交补件，再由综合管理登记验收、核对分期。已使用的数据库保持原有业务，不追加示例。

已安装 Python 服务依赖时，可在源码根目录运行 `python3 -B connectors/nas/rehearse.py --open`，演练一次独立的本机加密包转存。临时目录不连接实际群晖，详见 [NAS 说明](connectors/nas/README.md)。

体验走访流程可打开 [导入调研表](http://127.0.0.1:18738/#/survey)，选「老板」或「综合管理」，点击「澄川化工 · 十一月复访」。也可以在文件库搜索「第二批」核对外发版本。默认使用虚构数据和公开演示密码。请仅在本机试用，勿上传真实业务资料。使用 `docker compose down` 退出，数据卷会保留。

## 其他运行方式

| 环境 | 开始使用 | 保存与退出 |
| --- | --- | --- |
| Apple 芯片 Mac，macOS 13 或以上 | 按 [构建说明](packaging/macos/README.md) 生成并解压 Mac 包，打开「脉络 Nexus 1.3.app」。详见 [Mac 独立版](docs/Mac独立版.md) | 菜单栏退出，数据在用户资源库 Application Support/NexusFiles13/Demo |
| Windows 10 或 11 x64 | 按 [构建说明](packaging/windows/README.md) 生成并解压 Windows 包，先运行 03-运行自检.cmd，再运行 01-启动演示.cmd。详见 [Windows 独立版](docs/Windows独立版.txt) | 用 02-停止演示.cmd 退出。目录为 %LOCALAPPDATA%\NexusFiles\Demo13 |
| Docker Compose | 在本目录运行上方命令。发行源码内有构建好的 web/dist | 服务绑定本机，数据保留在独立项目卷 |
| Python 3.12 | 参考[服务配置](server/OPERATIONS.md)。使用本机识别、飞书接收器时优先选这一种 | 单进程，本地数据目录可配置 |

如 18738 已占用，可在项目根目录用 .env 指定 NEXUS_PORT。Mac 独立程序以菜单显示的端口为准。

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

## 需要运行大模型吗

默认关闭大模型。商机转化、跟进到期、分期回款、项目验收和文件版本关联都由业务规则计算。查看老板工作台无需安装 Ollama。

需要文件摘要或「本机 AI 找依据」时，按[本机模型说明](docs/收件本地识别.md)配置 Ollama。Mac 独立版需预先安装 `qwen-fast`，在菜单栏允许使用并重启应用。Python 服务可指定其他本机模型。默认容器里的 `127.0.0.1` 只指向容器自身。图片 OCR 有独立开关。

单机先用几份脱敏样本试跑，分别记录第一次加载和后续处理的时间。后台逐个处理文档，分析忙时可直接核对原件。评估团队使用时还需同时测试批量导入、收件等待时间和内存占用。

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
node tests/management/measures.cjs
node tests/desk/association_rules.cjs
python3.12 -m venv .venv
.venv/bin/python -m pip install -r tests/server-requirements.txt -r connectors/feishu/requirements-test.txt
NEXUS_TEST_LARGE=1 .venv/bin/python -B -m pytest -rs -p no:cacheprovider -q tests/server_tests connectors/feishu/tests
.venv/bin/python -B tests/loopback_mail.py
.venv/bin/python -B tests/research/feed_loopback.py
~~~

接入脚本的同机测试需允许本机回环连接。基础环境会跳过需要本机 OCR 的用例。要复现 1.3.1 的 604 项服务端与飞书模拟测试，请在同一 Python 3.12 环境执行以下命令。测试使用合成样例，无需真实飞书账号。经营指标和文件关联的两组 Node 测试单独统计。

~~~sh
.venv/bin/python -m pip install --only-binary=:all: -r server/requirements-intake-ocr.txt
NEXUS_TEST_LARGE=1 .venv/bin/python -B -m pytest -rs -p no:cacheprovider -q tests/server_tests connectors/feishu/tests
~~~

- [1.3 验收](docs/调研版验收.md)　[1.2 历史验收](docs/验收报告.md)　[待完成事项](docs/未完成清单.md)　[企业试点记录办法](docs/试点记录办法.md)
- [工作台验收](tests/desk/README.md)　[收件界面验收](tests/intake/README.md)　[业务流程验收](tests/business/README.md)
- [Mac 构建](packaging/macos/README.md)　[Windows 构建](packaging/windows/README.md)　[桌面助手构建](desktop/README.md)
- [第三方组件](NOTICE/README.md)　[设计参考与标识](BRANDS.md)
