# 脉络收件协议 v1

当前仅接入飞书企业自建应用。微信和 OpenClaw 暂缓接入，服务端不接受它们的请求。员工操作、授权与配套配置见[飞书收件器](feishu/README.md)，文字提取和可选模型见[本地识别](../docs/收件本地识别.md)。

## 接入边界

飞书通过长连接把事件交给连接器。连接器先按应用、租户、发送者、会话和群规则筛选，再下载符合条件的材料。它只向同一台机器的 `http://127.0.0.1:<loopback_port>/api/intake/bridge` 发送请求，默认端口 `18738`，不使用代理或跟随重定向。端口要和 **Python 服务** 一致。macOS 1.3 版双击应用不加载飞书配置。

服务端信任持有签名密钥的进程来证明飞书来源。签名能校验请求，不能加密传输，也不能代替飞书身份核验。请让服务监听回环地址，把 `127.0.0.1` 留在 `NEXUS_ALLOWED_HOSTS` 中。若通过反向代理提供内网网页，应禁止转发此桥接路径。服务端不会根据来源 IP 自动限制为本机。

`NEXUS_FEISHU_SECRET` 是两端共用的独立随机密钥，按 UTF-8 原文取至少 32 字节，不做十六进制解码。`NEXUS_FEISHU_BINDINGS` 只在服务端设置，值是 JSON 对象的字符串。服务端按租户、发送者、私聊或群授权映射到本地账号，并在群内锁定项目。演示库还需在绑定中显式设置 `"allow_demo": true`。缺密钥或无匹配绑定时拒绝接收。

浏览器使用登录后的 `POST /api/intake/upload` 上传原件。演示模式允许模拟 `demo_dm` 和 `demo_group`，模拟材料不会发送给飞书。真实来源 `feishu_dm` 和 `feishu_group` 只能由签名桥接生成。

## 请求和签名

使用 `POST`，正文为 UTF-8 JSON。不要发送 `Origin`、`Cookie` 或 `Sec-Fetch-Site`。连接器发送的完整正文须小于 18 MiB。

| 请求头 | 值 |
| --- | --- |
| `Content-Type` | `application/json` |
| `X-Nexus` | `1` |
| `X-Nexus-Channel` | `feishu` |
| `X-Nexus-Time` | 10 位 Unix 秒，与服务端时钟相差不超过 300 秒 |
| `X-Nexus-Signature` | HMAC-SHA256 的 64 位小写十六进制值 |

签名输入依次是时间戳的 ASCII 字节、一个英文句点和实际发送的正文原始字节。先序列化，再签名。重试时保持正文和消息标识不变，重新取时间并签名。

下面的代码使用[示例绑定](feishu/README.md#两端绑定示例)和随附的虚构样张，在源码根目录运行。它只在内存中构造请求，每次生成临时密钥，不访问飞书或正在运行的服务。生产环境由连接器读取两端约定的同一份密钥。

```python
import base64
import hashlib
import hmac
import json
import secrets
import time
from pathlib import Path

secret = secrets.token_hex(32)
image = Path("web/public/intake/delivery.png").read_bytes()
event = {
    "channel": "feishu", "tenant": "mock-tenant", "sender": "ou_mock_ops",
    "chat": "oc_mock_private", "mode": "direct", "id": "om_mock_delivery",
    "part": hashlib.sha256(b"img_mock_delivery").hexdigest(),
    "mentioned": False, "sent_at": int(time.time()), "reply_to": "",
    "text": "北牧牧业第二批交付照片",
    "file": {"name": "现场.png", "data": base64.b64encode(image).decode("ascii")},
}
stamp = str(int(time.time()))
body = json.dumps(event, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
signature = hmac.digest(secret.encode("utf-8"), stamp.encode("ascii") + b"." + body, "sha256").hex()
headers = {
    "Content-Type": "application/json", "X-Nexus": "1", "X-Nexus-Channel": "feishu",
    "X-Nexus-Time": stamp, "X-Nexus-Signature": signature,
}
assert len(signature) == 64 and len(body) < 18 * 1024**2
```

### 事件字段

| 字段 | 约定 |
| --- | --- |
| `channel`、`mode` | 固定 `feishu`。私聊用 `direct`，群用 `group` |
| `tenant`、`sender`、`chat` | 分别取飞书事件的 `tenant_key`、用户 `open_id`、会话 `chat_id`。不得从昵称或正文推断 |
| `id`、`part` | `id` 是飞书消息 `message_id`。每个附件独立请求，`part` 取资源 key 的 SHA-256 小写十六进制。纯文字专用 `text` |
| `mentioned` | 布尔值。只有事件中实际提及本应用机器人时为真，私聊为假 |
| `sent_at` | 飞书消息发送时间，13 位毫秒数整除 1,000 后传整数秒。允许过去 24 小时至未来 300 秒 |
| `reply_to` | 有直接回复对象时传 `parent_id`，否则为空串 |
| `text` | 随件的业务说明、独立补充说明或合规的私聊确认文字。最多 1,500 字，可为空串 |
| `file` | 有附件时仅含 `name` 和 `data`。`data` 是标准 Base64，不含 Data URL 前缀或换行。纯文字须省略整个字段 |

标识符最多 240 个可打印字符，不含空白。必填标识不能为空。服务端拒绝重复 JSON 键、未定义字段和自行传入的账号、项目、金额或操作参数。单件上限为 12 MiB 与服务端上传上限中的较小值。文件名最多 180 字，UTF-8 编码不超过 240 字节，不带路径。支持 PDF、JPEG、PNG、WebP，图片须为单帧且不超过 2,400 万像素。连接器核对扩展名和文件头，服务端再验证格式和内容。

### 关联、确认与重复投递

- 同一条富文本中的附件共用消息 ID 和业务说明，分别使用稳定的 `part`。飞书的合并转发包不展开。显式启用 `read_replied_file` 的提及群以本次 @ 消息为 `id`，原附件消息为 `reply_to`。
- 说明只补到同一来源、租户、发送者、会话、本地账号下的待核材料。明确回复时，原附件需在说明发出前 24 小时内。未指定回复对象时，只有私聊中含明确业务词且此前 5 分钟内恰好一份待核材料才可关联。群里须直接回复。多份候选不会任选一份，累计说明请控制在 4,900 字以内。
- 只有两端分别开启 `direct_replies` 和 `confirm_private`，员工才可在私聊中收到并使用短码。连接器原样转交纯文本，服务端重新校验本人、项目、权限、原件、版本和当前建议。短码从材料最近更新起有效 10 分钟，仅查询同一身份最近更新的 30 份待核私聊材料。确认只存文件，暂存保留材料，二者都不更新财务或交付记录。条件及完整回执见[私聊回执与确认](feishu/README.md#私聊回执与确认)。
- 同一身份、消息 ID 和 `part` 重投时，服务端检查原件 SHA-256 和群绑定。一致时返回原记录及 `duplicate: true`，不一致时返回 409。已处理的补充说明和确认消息也按消息 ID 去重。重新转发产生新的消息 ID，可能新增待核材料。归档时仅在同一项目内复用未归档文档中内容相同的版本。

## 响应

成功返回 HTTP 200，以下为一条示例响应。`id` 是脉络收件 ID，与飞书消息 ID 不同。

```json
{"id":"demo_receipt","status":"pending","duplicate":false,"reply":"已收到材料。请在收件助手核对归属后再归档。"}
```

`pending` 表示待核对，`archived` 表示原件已归档，`dismissed` 表示暂存，`ignored` 表示未处理本条消息。忽略时 `id` 为空，仍可能带有补充说明或确认过期的提示。群消息和重复事件的 `reply` 为空。私聊也须经连接器的固定模板校验才会真正发送。收到 200 不代表用户已收到回执。

请求格式或时间不合规、无权限、来源变化、超限和类型错误通常返回 400、403、404、409、413 或 415。连接器只对网络异常、429 和 5xx 有限重试，最多尝试三次，间隔 1 秒、2 秒。证书校验失败、重定向和格式错误不重试。

## 离线验证

从源码根目录运行，使用[飞书收件器说明](feishu/README.md#离线验证)中的联合测试环境。测试会创建临时库，替换飞书令牌、资源和回复接口，使用真实的连接器签名及服务端路由。无需任何真实密钥或已启动的应用。

```sh
python -m pytest -q -rs -p no:cacheprovider tests/server_tests/test_intake_bridge.py
```

重点查看 `test_real_connector_bridge_and_receipts_using_simulated_feishu_only` 的两种输入，包含官方 SDK 反序列化。如果显示 `official-sdk` 跳过，请检查当前解释器是否安装了连接器测试依赖。
