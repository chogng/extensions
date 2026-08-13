# Permission review policy

所有 Plugin 默认从 `permissions: []` 开始。新增权限必须由实际 contribution 使用，并在 PR 中说明
数据流和副作用。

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
- 声明 permission 只形成 capability ceiling；实际调用仍受 sandbox 和 approval 约束。

LSP package 的 language server 属于 executable。它可以通过 consumer adapter 声明启动方式和适用
语言，但安装 package 不会自动启动 server，也不会隐含授予 workspace 或 network 权限。Host 必须在
每次启用前审核 server 的输入、输出、子进程和平台行为。

签名只能证明来源和完整性，不能替代 prompt-injection review、代码审计或 runtime isolation。
