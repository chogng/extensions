# Permission review policy

默认不请求额外权限。只申请实际工作流需要的权限，并在包内 README 和 PR 中说明数据流和副作用。
Agent Plugins 1.1.0 的根清单没有 `permissions` 字段。消费产品负责授权、沙箱隔离和运行时审批。

Ash 根据 `mcp.json` 的远程端点和包内命令生成网络和进程权限请求。作者无需重复填写。工作区访问、本地脚本额外访问的 API 等需求写入 `plugin.json` 的 `extensions["io.github.chogng.ash"].permissions`。权限请求需要用户批准。第三方 stdio 服务还受[运行时沙箱](../templates/plugin/mcp.md#第三方-stdio-沙箱)限制。

## Workspace

- 优先 `read`；只有明确、可复核的写入工作流才能申请 `write`。
- 说明读取或修改的文件类型，不能把 Workspace trust 当作 Plugin grant。

## Network

- 每项只包含 exact host，不接受 scheme、port 或 wildcard。
- 说明发送的数据、服务提供方、认证方式和 retention 行为。
- OAuth/API token 通过 credential authority 绑定，不能进入 package。

## Process

- executable 必须位于 package 内，并与需要它的 contribution 精确对应。
- 说明输入、输出、子进程、网络行为和平台兼容性。

语言包通过 `languages[].languageServer` 引用 `server/` 下的 executable 能力，
并在该能力上声明 `runtime` 为 `direct` 或 `node`。安装不会自动启动语言服务器或授予工作区、
网络权限。宿主必须在每次启用前审核服务器的输入、输出、子进程和平台行为。

签名只能证明来源和完整性，不能替代 prompt-injection review、代码审计或 runtime isolation。
