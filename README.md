# Marketplace

Zeta 的私有、受审核 Plugin registry source。这个仓库负责规范 Plugin 投稿和发布输入；Zeta
客户端负责验证、安装、启用、授权与调用。

当前阶段先解决一件事：让作者从同一个最小模板开始，并让 CI 使用 Zeta 自己的 package authority
验证结果。TUF 签名和 CDN 发布流水线将在这个 authoring contract 稳定后接入；生成的
`metadata/`、`targets/` 和本地 `.zeta-marketplace/marketplace.json` 不提交到 source tree。

## 快速开始

1. 复制 [`templates/plugin`](templates/plugin) 到不可变版本目录：

   ```text
   plugins/<publisher>/<plugin-name>/<version>/
   ```

   当前允许的 publisher 在 [`policy/allowed-publishers.txt`](policy/allowed-publishers.txt)；MVP
   只开放 `chogng/*`。

2. 至少替换这些模板值：

   - `chogng/example-plugin`
   - `0.1.0`
   - `Example Plugin`
   - `example-workflow`
   - 模板 README 和 LICENSE 中的作者信息

3. 在仓库根目录运行：

   ```bash
   cargo run --locked -p marketplace-tool -- validate .
   ```

4. 提交 PR，并完整填写 Plugin submission checklist。

完整步骤见 [`CONTRIBUTING.md`](CONTRIBUTING.md)，字段说明见
[`docs/plugin-authoring.md`](docs/plugin-authoring.md)。

## Repository layout

```text
marketplace/
├── templates/plugin/                     # 可复制、可验证的最小 Plugin
├── plugins/<publisher>/<name>/<version>/ # 不可变投稿源
├── policy/                               # namespace、权限与审核策略
├── revocations/revocations.json          # 精确 package revocation source
├── tools/marketplace-tool/               # canonical local/CI validator
└── .github/                               # review ownership、PR 模板与 CI
```

## 不变量

- Plugin ID 必须等于目录中的 `<publisher>/<name>`，version 必须等于版本目录名。
- `.zeta-plugin/plugin.json` 必须 strict-parse，并至少声明一个 contribution。
- 每个版本目录一经发布就不可修改；新内容必须使用新 SemVer。
- 不接受 token、cookie、private key、OAuth secret 或任何用户凭据。
- 权限必须最小化并在 PR 中逐项解释；签名不代表代码或提示内容安全。
- Install、Enable、Grant 和 Invoke 是不同阶段，模板不得暗示安装即授权。

## 当前边界

| 能力 | 状态 |
| --- | --- |
| 可复制的 Skills-only starter | ✅ |
| Zeta manifest、package digest、path 和 Skill frontmatter 验证 | ✅ |
| namespace、版本目录与基础 submission policy | ✅ |
| MCP/Connector/Editor Extension 的领域级运行时预检 | 尚未完成 |
| deterministic ZIP、publisher delegation 和 TUF 签名 | 尚未完成 |
| object storage/CDN 发布与撤销演练 | 尚未完成 |
