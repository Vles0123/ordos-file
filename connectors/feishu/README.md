# 脉络 · 飞书收件器

员工把 PDF、照片或带说明的附件发给飞书机器人，经办人在脉络「收件助手」核对原件和归属。默认不启动机器人、不发送回执、不开群。当前只支持飞书企业自建应用，微信和 OpenClaw 暂缓接入。

第一次试用建议先做[离线验证](#离线验证)，再开放一名员工的私聊。**群内始终静默，私聊确认要单独启用。** 收件和归档均不能证明客户签收、付款或票据真实。

## 员工怎么发

| 场景 | 做法 |
| --- | --- |
| 转交原文件或图片 | 在飞书选择**逐条转发**。也可以直接发送 PDF、JPEG、PNG 或 WebP |
| 一起发文件和说明 | 在同一条富文本里添加文件或图片，写明客户、合同号和用途。例如「北牧牧业，合同 YC-2025-018，第二批交付照片」 |
| 先发附件，稍后补充 | 在 24 小时内直接回复本人发的那条附件消息，写明客户和材料类型。私聊未引用原消息时，只有此前 5 分钟内恰好一份待核材料，且说明包含明确业务词，才会自动关联 |
| 一次发送多份材料 | 同一条富文本最多 12 个不同资源，文件和图片合计。每份独立收件，共用该条说明。如果归属不同，请拆开发送 |
| 误发、需要更正或同一消息里有多份待核附件 | 在收件助手中逐份核对。可以暂存并稍后恢复，避免把说明加到错误的原件上 |

单件上限 12 MiB，服务端可以设得更低。文件名最多 180 字，UTF-8 编码不超过 240 字节，扩展名须与内容一致。图片限 2,400 万像素以内的单张静态图。文字说明每次最多 1,500 字，累计补充请控制在 4,900 字内。纯问候、缺少业务词或超长的说明会被跳过，支持的附件仍可单独进入待核列表。混合发送前请确认每个文件都符合格式和大小限制，富文本中一份无效文件也可能导致整条消息跳过。只有文字而无匹配附件时，不会新建业务记录。

**合并转发包无法展开。** 飞书资源接口对合并转发及其中的子消息、卡片等不支持的类型返回 `234043`。重新逐条转发原文件即可。连接器也不打开云文档链接，不下载视频、音频、文件夹或受限制的资源。参见[接收消息内容结构](https://open.feishu.cn/document/server-docs/im-v1/message-content-description/message_content)和[资源限制](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/im-v1/message-resource/get)。

收件助手会区分原件文字、图片识别、转发说明和补充说明。说明可以帮助寻找项目，发票号码和金额只从原件文字或识别结果中提取。无文字层的扫描件或照片即使没有开启 OCR，也能留存原件供人工核对。详见[本地文字识别和「本机 AI 找依据」](../../docs/收件本地识别.md)。

## 部署和权限

使用运行在同一台可信主机上的两个进程，分别是 Python 版脉络服务和飞书连接器。macOS 1.2 版双击应用清除飞书配置，仅供本机演示。网页内的飞书私聊演示、项目群演示不会连接真实租户。

在有 `connectors/` 目录的源码根目录运行。以下示例使用 macOS 或 Linux 和 Python 3.12。Windows 可用 `py -3.12 -m venv .venv-feishu`，再用 `.\.venv-feishu\Scripts\python.exe` 代替 `python`。

```sh
python3.12 -m venv .venv-feishu
. .venv-feishu/bin/activate
python -m pip install -r connectors/feishu/requirements.txt
python -m connectors.feishu --help
```

在[飞书开发者后台](https://open.feishu.cn/app)创建企业自建应用，开启机器人能力，限制可用范围和对外共享。群聊 Webhook 自定义机器人无法完成此收件流程。按实际用途申请应用身份权限，完成管理员审批和发布。

| 用途 | 建议权限 |
| --- | --- |
| 私聊身份发现、接收私聊事件 | `im:message.p2p_msg:readonly` |
| 下载消息内的文件或图片 | `im:message:readonly` |
| 可选的私聊回执 | `im:message:send_as_bot` |
| 群中有人 @ 本机器人时收件 | `im:message.group_at_msg:readonly` 和 `im:chat:read` |
| 自动收取指定群的材料 | `im:message.group_msg` 和 `im:chat:read`。前者是敏感权限 |
| 额外读取群里被回复的原附件 | 群提及模式下另需 `im:message.group_msg` |

纯私聊收件使用前两行即可，群里下载材料也要第二行权限。无需读取通讯录或获取员工 `user_id`。飞书权限决定应用可能收到哪些事件，本地名单只限制后续处理。尤其在群消息权限开启后，机器人所在的其他群也可能向应用推送事件。请限制入群范围，事先告知成员采集的材料、用途及可见人员。自动模式可能收到员工发给同事的支持格式附件，即使消息没有 @ 机器人。

参考[接收消息事件](https://open.feishu.cn/document/server-docs/im-v1/message/events/receive)、[获取消息资源](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/im-v1/message-resource/get)、[查看群信息](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/im-v1/chat/get)、[获取指定消息](https://open.feishu.cn/document/server-docs/im-v1/message/get)及[回复消息](https://open.feishu.cn/document/server-docs/im-v1/message/reply)。

## 建立订阅并核对身份

通过受控的进程配置注入以下变量。不要将凭据写进前端、策略文件、命令行参数或仓库。

| 变量 | 设置位置及含义 |
| --- | --- |
| `NEXUS_FEISHU_APP_ID`、`NEXUS_FEISHU_APP_SECRET` | 仅连接器。企业自建应用 App ID 和 App Secret，订阅和身份发现仅需这两项 |
| `NEXUS_FEISHU_SECRET` | 两端同值。单独生成的随机共享密钥，按 UTF-8 原文至少 32 字节，不能复用 App Secret |
| `NEXUS_FEISHU_BINDINGS` | 仅 Python 服务。下文的 JSON 字符串，不能填文件路径 |

长连接需要连接器能出站访问飞书。应用令牌从 `accounts.feishu.cn/oauth/v3/token` 获取，资源和回复使用 `open.feishu.cn`。无需公开脉络端口。一个应用只运行一个客户端，多个客户端会分走彼此的消息。参见[官方 Python SDK 长连接说明](https://open.feishu.cn/document/server-side-sdk/python--sdk/handle-events)及[自建应用令牌说明](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/authentication-management/access-token/tenant_access_token)。

1. 在授权环境运行 `python -m connectors.feishu --connect-only`。长连接建立后，在飞书「事件与回调」选择长连接并订阅 `im.message.receive_v1`。此模式丢弃全部事件。保存并按要求发布后，按 Ctrl+C 退出。
2. 在不录屏、不重定向的交互终端运行 `python -m connectors.feishu --pair`。由本人在 5 分钟内单独私聊发送本次口令。终端显示租户、本人 `open_id` 和私聊 `chat_id` 后退出。它不会下载附件、提交材料、发回复或写入授权。切勿转交口令或分享终端截图。
3. 管理员核实本人身份，分别填写两端的配置。`open_id` 与应用关联，不能用昵称、群名或聊天内容替代。调试结束后再启动正式收件进程。

## 两端绑定示例

以下标识全部虚构，供离线核对。第一份是**连接器策略文件**，例如 `feishu-policy.json`。实际文件放在应用包外，仅允许运行账号读取。也可从 [policy.example.json](policy.example.json) 开始，先替换其中的占位值。

```json
{
  "tenant": "mock-tenant",
  "direct_users": ["ou_mock_ops"],
  "direct_replies": false,
  "groups": {},
  "loopback_port": 18736
}
```

第二份是**服务端环境变量** `NEXUS_FEISHU_BINDINGS` 的完整值。示例绑定到演示库的综合管理账号。`direct_chats` 可选，建议启用，启用后每个私聊用户都要配置正确的会话 ID。

```json
{
  "tenant": "mock-tenant",
  "users": {"ou_mock_ops": "ops"},
  "direct_users": ["ou_mock_ops"],
  "direct_chats": {"ou_mock_ops": "oc_mock_private"},
  "groups": {},
  "confirm_private": false,
  "allow_demo": true
}
```

- `allow_demo: true` 只用于明确授权的隔离演示库。源码默认 `NEXUS_DEMO=1`，缺少这项授权会拒绝桥接。正式环境应使用独立空白目录、`NEXUS_DEMO=0` 和正式账号密码，删除 `allow_demo`。请勿把企业材料送入演示库。
- `users` 目前映射到已有的 `sales`、`ops`、`boss` 三个账号。建议按实际职责分配，避免把不同员工映射成同一账号。共用账号会共享该账号的可见范围和操作身份。销售受客户授权限制，综合管理和老板可复核全库材料。
- `direct_users` 两端都要配置，私聊和群成员授权互不继承。关闭私聊用空数组并关闭 `direct_replies`。关闭群用空对象。没有任何授权时连接器拒绝启动。名单不支持通配符。
- 仅 `--check` 可离线检查连接器文件的格式。它不校验服务端绑定、密钥或真实飞书权限。网页显示已配置也只说明服务端变量存在。

```sh
python -m connectors.feishu --check --policy ./feishu-policy.json
```

真实部署时先按[服务运行说明](../../server/OPERATIONS.md)准备 Python 环境和工作区。让服务只监听 `127.0.0.1`，确认 `NEXUS_ALLOWED_HOSTS` 包含该地址。连接器默认使用 `18736`，如服务使用其他端口，请同步修改 `loopback_port`。勿将反向代理的桥接路径暴露给浏览器。两端分别加载好真实配置后，重启服务并从连接器环境启动收件。

```sh
python -m connectors.feishu --run --policy /path/to/feishu-policy.json
```

## 可选的内部项目群

如要试用一个仅 @ 机器人的内部群，将两份配置中的 `groups` 各自替换为下列对象。第一份放连接器，第二份放服务端。`p-beimu` 是演示项目 ID，正式部署请填实际有效且已授权的项目 ID。

```json
{
  "oc_mock_mention": {
    "mode": "mention",
    "users": ["ou_mock_ops"],
    "read_replied_file": false
  }
}
```

```json
{
  "oc_mock_mention": {
    "mode": "mention",
    "users": ["ou_mock_ops"],
    "project": "p-beimu",
    "label": "演示项目群"
  }
}
```

- `mention` 要求飞书事件中真实提及当前机器人。建议把 @、附件和说明放在同一条富文本中。手打昵称、@ 全体、发完文件再单独说一句 @ 均无效。
- `auto` 需两端同时修改 `mode`。它收取该群名单中用户发送的支持材料。普通群聊文字不会独立转存，单独补话要直接回复本人先前发出的已收件附件。群内从不发送回执，也不能确认归档。
- `read_replied_file` 仅适用于 `mention`，默认关闭。开启后，员工可直接回复本人在该群的原附件，同时 @ 机器人并写明用途。连接器只读取该 `parent_id` 指向的原消息，核实同租户、同群、同人、未撤回且不属于合并转发。以本次 @ 消息作为新收件来源，多次重新 @ 可能增加待核记录。原附件无法核验时跳过。
- 连接器先核对应用、租户、用户、群和 @ 条件，再查询群信息。只允许同租户、明确标为内部的正常群或话题群，跳过外部群、受限群和无法核验的群。不请求成员列表。服务器会再查账号和项目权限。群内材料只能归入所绑定项目，发错时请暂存。

## 私聊回执与确认

| 连接器 `direct_replies` | 服务端 `confirm_private` | 员工在私聊中看到的行为 |
| --- | --- | --- |
| `false` | 建议同时为 `false` | 只收件，无回执，不转交确认命令 |
| `true` | `false` | 可收到基础收件或补话提示，不能凭短码归档 |
| `true` | `true` | 可收到符合条件的项目建议、差异提示和确认码 |

开启回执还需 `im:message:send_as_bot`。连接器只向该授权员工的原私信回复纯文本。同一消息多份附件的相同回执只发一次。重复事件、权限错误、带金额或客户名称的自定义正文、链接、提及、富文本以及超过 250 字的回执均不会发送。

**只有材料归属明确、带业务说明或补话、无警告、无已存同件和交付版本差异，且合同号末三位为英文字母或数字时，才可能收到确认码。** 请先核对原件，再单独私聊发送 `确认归档 abcdef1234` 或 `暂不归档 abcdef1234`，中间为一个半角空格，换成本次收到的 10 位小写十六进制码。不要加引号、前后空格、提及、附件或其他文字。

短码绑定本人、本次会话、材料版本和核对依据。有效期从材料最近更新起算 10 分钟，服务端只检查该身份最近更新的 30 份待核私聊材料。权限或材料变化、超时、项目不明确等情况请回到收件助手核对。确认仅把原件存入项目，暂存保留原件与来源。私聊操作不会补挂票据台账、改变金额或产生交付记录。

### 允许的回执全文

仅接受下面十一条固定文本和一条带参数的建议，校验时去掉换行。第 3 条的「发票」可替换为「交付照片」，合同尾号和两处相同的短码由服务端生成。

1. 已收到材料。请补充公司名称和材料类型，或在收件助手核对。
2. 已收到材料。请在收件助手核对归属后再归档。
3. 建议将发票存到合同尾号 018 的项目。请核对原件，10 分钟内回复“确认归档 abcdef1234”或“暂不归档 abcdef1234”。仅存文件，不改账。
4. 原件已归档，未改动台账。
5. 已暂存，不会归入项目。
6. 请直接回复对应的附件，或在收件助手核对。
7. 确认已过期或信息已变化，请在收件助手重新核对。
8. 票号和金额与台账相符，关联的交付清单已有变化。请在收件助手核对两版差异，台账未改动。
9. 票号已登记，金额未能核对一致。请在收件助手查看原件，台账未改动。
10. 该项目已有相同文件。请在收件助手核对，确认后可复用原件。

11. 发票与台账相符，清单有新版。请对照留档版和最新版的数量、金额。台账未改动。
12. 项目中已有相同交付照片。请核对材料来源，确认后可复用原件。

第 11、12 条可在[可选脱敏分析](../../packaging/cloud/README.md)开启后，由本地对照原记录再选择。群内保持静默。

## 交付与异常

连接器以 [lark-oapi](requirements.txt) 接收长连接事件，排队后立即交还 SDK。后台按到达顺序处理，内存最多等待 128 条，队列满时返回失败。进程内最多保留 4,096 个已完成的消息摘要。连接器不落盘保存聊天、令牌或原件，不打印正文、文件名、签名和确认码。服务端接收后会按工作区权限保存原件、说明、来源和审计记录。

网络异常、429 和 5xx 每项操作最多尝试三次，依次等待 1 秒和 2 秒。桥接签名按次生成，回执重试复用同一飞书 UUID。详见[收件协议](../PROTOCOL.md)。进程崩溃、断电或重试耗尽可能导致材料缺失。正常退出最多等 30 秒排空，重启后不会扫描聊天历史。请在收件助手里核对数量，仅重发缺失材料。回执发送失败不撤销已收到的材料。

## 离线验证

在与生产环境分开的 Python 3.12 测试环境中安装两份测试依赖。备包机可先执行 `python -m pip download -d wheels -r tests/server-requirements.txt -r connectors/feishu/requirements-test.txt`，将审核过的依赖复制到测试机。以下步骤无需真实飞书账号、应用密钥或在线服务。

```sh
python -m pip install --no-index --find-links wheels -r tests/server-requirements.txt -r connectors/feishu/requirements-test.txt
python -m pip check
python -m pytest -q -rs -p no:cacheprovider connectors/feishu/tests tests/server_tests/test_intake_bridge.py
```

测试使用虚构租户、临时数据库、官方 SDK 事件及内存模拟的飞书接口。只允许测试自建的临时回环端口，覆盖签名、授权、撤权、逐件投递、回执、过期和重复确认。若出现 SDK 跳过提示，需补齐测试依赖。离线通过说明本地处理符合预期，真实租户的权限审批、网络、事件推送与回执仍需在获准的试点中另行核对。
