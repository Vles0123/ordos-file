# 把机会资料交给脉络 1.3

你们负责获取有权使用的公告、政策和成果资料，只需交付标准 JSON。脉络接收后在本地与客户档案匹配，展示依据并交由经办人复核。这里没有网站登录、采集或客户档案查询功能。不要传账号、Cookie、密钥、含签名的下载地址或客户名单。

## 第一次联调先用两条样例

在本目录运行 `python3 push.py example.json`。只校验文件，不发请求，无需第三方库。可对照 [示例](example.json) 和 [JSON Schema](feed.schema.json) 实现字段映射。样例中的单位和两条资料均为虚构。

任选一种方式，避免同一来源重复建档。

1. **手动导入**。登录老板或综合管理，打开「机会匹配 → 收录资料 → 批量 JSON」，选择 example.json，核对数量后点「确认导入」。适用于工作区预览、Mac 和 Windows 独立版。样例仅管理岗可见。核对原文后按需要选择「共享给团队」，再转线索。
2. **同机推送**。在单独部署的 Python 服务上启用下方接口。推送权限仅限新增管理岗可见资料。资料来源会加上「本机接入 · 」前缀，以便和手工资料区分。脚本拿不到匹配结果，也不能对外发信。

## 数据格式

UTF-8 JSON 对象只含 `items` 数组，每批 1–100 条，请求体最多 1 MiB。不得有重复键或未定义字段。可选的字符串无值时省略或传空字符串。不要传 null。

| 字段 | 约定 |
| --- | --- |
| `source` | 必填，来源名称，最长 93 字。同一来源使用稳定名称，不要自行加接入前缀 |
| `external_id` | 必填，来源内固定编号，字符串，最长 160 字，保留前导零 |
| `kind` | 必填，`tender` 标讯、`policy` 政策、`research` 科研成果、`finance` 融资信息 |
| `title` | 必填，最长 240 字 |
| `description` | 正文或授权摘要，最长 18000 字。正文或有效关键词至少一项 |
| `keywords` | 字符串数组，最多 24 个，每个 2–36 字。优先写设备、工艺、难题或经营活动，如「换热器」「良种扩繁」。仅有「技术」「项目」等泛词不足以匹配 |
| `region` | 适用地区，最长 120 字，供人工核对 |
| `published_on`、`deadline` | 真实日期 YYYY-MM-DD，年份 1900–2199。截止日不得早于发布日期。未知留空，不猜日期 |
| `url` | 可空，最长 1200 字。无账号、查询参数、片段和空白的 HTTP(S) 公共链接。只保存，不主动访问 |
| `visibility` | 脚本只能省略或传 `managers`。团队共享由管理岗在应用内操作 |

## 同机服务

默认禁用。独立演示包和工作区预览不会继承接入密钥。随附 Compose 也不转发它。若只验证标准协议，从解压的源码根目录、已安装服务依赖的 Python 环境运行 `python3 tests/research/feed_loopback.py`。它用临时数据目录和随机密钥，验证首次新增 2 条、重试新增 0 条，退出时清理临时实例。

持续联调时，请在标准 Python 3.12 环境安装 `server/requirements.txt`，使用单独目录和仅监听本机的服务。以下是用于虚构资料的例子。

~~~sh
export NEXUS_DATA_DIR="$HOME/.nexus-test-resources-13"
export NEXUS_DEMO=1
export NEXUS_RESOURCE_FEED_SECRET="$(python3 -c 'import secrets;print(secrets.token_hex(32))')"
python3 -m uvicorn server.main:app --host 127.0.0.1 --port 18738 --workers 1 --no-proxy-headers
~~~

服务和可信本机客户端需要注入**同一个** 64 位小写十六进制字符串。示例生成一次。两个独立终端不会自动共享环境，请通过受控启动环境或密钥管理器注入。不要把值提交到代码、聊天或命令行参数。客户端进入本目录执行下方命令。

~~~sh
python3 push.py example.json --send --port 18738
~~~

更换密钥时重启服务并同步更新客户端。停用时移除该变量并重启。服务只接受回环连接。不要通过反向代理发布这个端点，也不要向脚本提供可登录业务系统的口令。

## 自己实现客户端

`POST http://127.0.0.1:18738/api/resources/feed`。固定发送以下四个头，不带 Cookie、Origin、Sec-Fetch-Site 或地址转发头。不要用浏览器网页直接发送。

~~~text
Content-Type: application/json
X-Nexus: 1
X-Nexus-Time: <10 位 Unix 秒数>
X-Nexus-Signature: <64 位小写十六进制签名>
~~~

下面用 Python 表示签名规则。密钥按 ASCII 文本使用，不做十六进制解码。签名后原样发送 body，禁止重新排版或二次序列化。服务允许时间误差 300 秒。重试需更新当前时间和签名。

~~~python
import hashlib, hmac, json, time
stamp = str(int(time.time()))
body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
message = b"nexus.resources.v1\n" + stamp.encode("ascii") + b"\n" + body
signature = hmac.new(secret.encode("ascii"), message, hashlib.sha256).hexdigest()
~~~

响应只给计数，如 `{"created":2,"unchanged":0}`。系统按「来源 + 来源编号」识别记录。同一批不能重复，跨批同内容会跳过。即使管理岗已共享，重新推送也不会把它改回私有。批内任一条失败，整批回滚。新增以综合管理接入事件写入审计。

| HTTP 状态 | 处理办法 |
| --- | --- |
| 400 / 415 | 检查 JSON、日期、类型、有效关键词及 Content-Type |
| 403 | 检查是否启用、回环地址、头、原始字节、系统时钟与密钥 |
| 409 | 原编号已有不同内容。暂停重试，由管理岗核对更正或新版本 |
| 413 | 拆小批次，按 UTF-8 字节计数 |

**管理岗更正流程**。在同源登录会话中，`GET /api/resources` 可核对当前记录。通过「批量 JSON」导入完整记录，保留页面所示来源和编号，附加整数 `revision`，填写当前版本号并保留现有共享范围。网页使用 `POST /api/resources/import`、会话和 `X-Nexus: 1`。此操作与只写脚本分离。共享后不能直接降回私有。原件发生变化时，使用明确的新版本编号另行收录并归档旧资料。
