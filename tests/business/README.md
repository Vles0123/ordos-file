# 业务界面验收

`acceptance.cjs` 用三个独立浏览器会话操作老板、销售、综合管理的正式界面，并用各自登录后的状态接口核对结果。测试使用服务器自带的虚构样例。它会新增客户、上传小型文本文件、创建合同和项目、生成本地演示邮件及审计记录。请单独启动一个可丢弃的演示数据库。

脚本只接受回环地址、演示账号以及 `local` 邮件模式。每轮使用随机的业务名称前缀，结束后保留该轮记录，便于检查失败原因。测试不发外部邮件。

## 实测记录

2026 年 12 月 16 日，在 1.2 版独立 Docker 运行环境中复测 8 组场景，全部通过。最终记录为 验收-734c47e，详见 [测试输出](../../docs/测试记录/docker-business.txt)。使用虚构业务数据和本地邮件留档。

## 运行

以下命令用于 macOS 或 Linux。两个终端均从包含 `server/`、`web/` 和 `tests/` 的项目根目录执行。本次验收使用 Python 3.12、Node.js 22 和 Playwright 1.62.1。

先在终端一构建前端并启动隔离服务。

```sh
python3 -m venv .venv-business
.venv-business/bin/python -m pip install -r server/requirements.txt
npm --prefix web ci
npm --prefix web run build
export NEXUS_DATA_DIR="$(mktemp -d)"
export NEXUS_STATIC_DIR="$PWD/web/dist"
export NEXUS_DEMO=1
export NEXUS_MAIL_MODE=local
.venv-business/bin/python -m uvicorn server.main:app --host 127.0.0.1 --port 18982
```

终端二安装测试专用依赖并运行。

```sh
npm install --prefix tests/business --no-save --package-lock=false playwright@1.62.1
tests/business/node_modules/.bin/playwright install chromium
NEXUS_ACCEPTANCE_URL=http://127.0.0.1:18982 node tests/business/acceptance.cjs
```

如使用已安装的 Chrome，可跳过浏览器安装命令，并在运行前把 `CHROME_PATH` 环境变量设置为 Chrome 可执行文件的完整路径。脚本成功时逐组输出 `PASS`，最终输出 `PASS ALL` 和本轮前缀。测试完成后可在终端一按 Ctrl+C 停止隔离服务。

## 覆盖范围

| 组 | 检查事项 |
| --- | --- |
| 1 | 竞争对手动态的信息日期与来源、客户建档和授权、销售访问与联系人更正 |
| 2 | 新建商机、跟进多份附件、下次跟进日期同步 |
| 3 | 合同提交、驳回、上传 V2、审批通过、实际签约后立项、销售只读票款和交付 |
| 4 | 同一商机签约两份合同，形成两个项目，原跟进保留，转化仅计一次 |
| 5 | 两批开票、两次回款、退款上限、更正、归档与恢复、净额按分核对 |
| 6 | 两批本地发件、收件人和统一抄送、实际留档内容、EML 核验与下载、选用旧版提示、改名和内容改动的指纹匹配 |
| 7 | 从客户、商机和项目按年度打开同一份 V2，核对 V2 与 V3 的对比方向，11 条路由在 1366、1024、375 像素视口下无页面横向溢出 |
| 8 | 编辑中撤权后重新同步，销售窗口关闭，项目直链与授权范围内的数据同步变化 |

这组检查不覆盖实际 SMTP 投递、外部邮箱签收、大文件性能、备份恢复或桌面同步。服务器端并发、签约幂等和跨角色接口校验请另见服务端测试。
