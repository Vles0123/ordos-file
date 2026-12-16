# 设计参考与标识

本次把三个开源项目的思路用于归档和冲突操作。相关实现按脉络的客户权限和版本模型独立编写，未引入这些项目的服务或源代码。

| 参考 | 在脉络里的做法 |
| --- | --- |
| [Paperless-ngx 的重复文档处理](https://github.com/paperless-ngx/paperless-ngx/blob/dev/docs/usage.md#duplicate-documents) | 选中单份文件后，用浏览器核对内容指纹。同一份原件即使改过名也可跳回已保存版本，用户可以明确选择另存。 |
| [Docspell 的往来方与标签建议](https://github.com/eikek/docspell/blob/master/README.md#L15-L22) | 优先寻找合同编号，再看项目名、客户全称。显示依据，用户确认后填入，冲突时手选。归属提示使用当前账号可见资料。 |
| [Syncthing 的并行修改冲突处理](https://docs.syncthing.net/users/syncing.html#conflicting-changes) | 本机编辑期间远端版本已变化时，暂停这一份。双方核对后可追加版本，已经归档的原件保持不变。[冲突处理源码](https://github.com/syncthing/syncthing/blob/main/lib/model/folder_sendrecv.go#L603-L610) |

网页及配套路演使用飞书应用图标，图像取自本机安装的飞书应用，仅用于识别所演示的入口。飞书、企业微信等名称及标识归各自权利人所有。工作卡片仍为本机交互原型。独立演示包不含企业租户授权。另行配置的飞书收件器已通过单人联调，未获平台合作或背书。正式展示或分发请遵守品牌方要求。

示例订单、附件和账户为本次虚构的演示资料。原始命题来自 EAD 黑客松命题汇总表 15 日 12:30 更新版第 5 行。命题企业尚未提供验收结论。第三方软件组件及许可见 [NOTICE](NOTICE/README.md)。
