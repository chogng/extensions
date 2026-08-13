# Marketplace

Zeta 的私有、受审核 Plugin registry source。这个仓库负责规范 Plugin 投稿和发布输入；Zeta
客户端负责验证、安装、启用、授权与调用。

作者从同一个最小模板开始，CI 使用 Zeta 自己的 package authority 验证结果。审核进入 `main` 后，
发行流水线生成 deterministic ZIP、publisher delegation、兼容旧客户端的 exact package identity 和
供新客户端浏览的签名 `zetaCatalog` metadata，由 GitHub Pages 作为静态 HTTPS origin 发布。生成的
`metadata/` 与 `targets/` 不提交到 source tree。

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

当前第一方 Plugin 包括 [`chogng/code-review`](plugins/chogng/code-review/0.1.0)、
[`chogng/plugin-starter`](plugins/chogng/plugin-starter/0.1.0) 和首个声明式 Extension
[`chogng/aurora-theme`](plugins/chogng/aurora-theme/0.1.0)。签名、密钥职责、本地 release
rehearsal 和 CI 发布契约见 [`docs/publishing.md`](docs/publishing.md)。

## Repository layout

```text
marketplace/
├── templates/plugin/                     # 可复制、可验证的最小 Plugin
├── plugins/<publisher>/<name>/<version>/ # 不可变投稿源
├── policy/                               # namespace、权限与审核策略
├── revocations/revocations.json          # 精确 package revocation source
├── distribution/trusted-root.json        # Zeta pin 的公开 TUF root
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
| 首个 `chogng/code-review` Plugin | ✅ |
| 可安装的 `chogng/plugin-starter` Skill + template asset | ✅ |
| 可安装的 `chogng/aurora-theme` 声明式 Editor Extension | ✅ |
| Zeta manifest、package digest、path 和 Skill frontmatter 验证 | ✅ |
| namespace、版本目录与基础 submission policy | ✅ |
| PR base-history immutable version 与 append-only revocation gate | ✅ |
| 声明式 Editor Extension package path 与 manifest file 预检 | ✅ |
| MCP/Connector/可执行 Editor Extension 的领域级运行时预检 | 尚未完成 |
| deterministic ZIP、`publishers/chogng` delegation 和 TUF 签名 | ✅ |
| 签名 discovery metadata 与安装时 exact ZIP 下载 | ✅ |
| Zeta `RemotePluginMarketplace` 消费端验收 | ✅ |
| Zeta consumer-first revision 与 bundled root 跨仓库门禁 | ✅ |
| GitHub Pages HTTPS 发布 | 已接线，合入后自动部署 |
| 撤销数据发布 | ✅ |
| exact digest 自动撤销工具 | ✅ |
| 恶意包撤销与 durable tombstone 生产演练 | 尚未完成（runbook/门禁已具备） |
