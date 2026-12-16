# 飞书收件的可选脱敏分析

此 Mac 组件供独立部署的服务使用。默认关闭。未配置、鉴权失败、超时或结果不合规时，保留本地核对流程。自动化测试覆盖模拟响应，尚未验证可用的线上推理凭据。

启用前先确认企业允许将下述信号发给 api.openai-next.com。只发送类别、线索位置和匹配状态。例如，材料属于发票、第二条线索含有合同号、能否匹配、是否发生版本变化。原件、图片、OCR 原文、姓名、具体编号、文件名和金额不交给模型。云端只能在有限的线索中选择复核重点。签收与票款以本地凭证和经办人确认为准。私聊只从受限模板选择，群内不发回执。

在 macOS 上从源码根目录构建并打开设置，凭据由登录钥匙串保存。首次验证会读取模型列表并使用虚构案例试算，可能消耗接口额度。

~~~sh
bash packaging/cloud/compile.sh
packaging/cloud/NexusGateway configure
export NEXUS_AI_ENABLED=1
export NEXUS_INTAKE_CLOUD=masked-feishu
export NEXUS_INTAKE_GATEWAY="$PWD/packaging/cloud/NexusGateway"
~~~

在相同环境启动服务，配置飞书测试账号和消息范围。演示库按本机识别说明单独开启演示分析。用 `packaging/cloud/NexusGateway status` 查看状态。设置中选择「切回本机」可停用，该动作会保留钥匙串中的凭据。也可在下次启动服务前取消 NEXUS_INTAKE_CLOUD。密钥不要写进脚本、版本库或发给机器人。
