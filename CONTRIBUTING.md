# Contributing a Plugin

## 1. 从模板创建不可变版本

将 Skills starter `templates/plugin` 或静态 Extension starter
`templates/declarative-extension-plugin` 复制到：

```text
plugins/<publisher>/<plugin-name>/<version>/
```

例如：

```text
plugins/chogng/code-review/0.1.0/
```

不要覆盖旧版本目录。对已经发布的 Plugin 做任何内容改动，都必须创建新的 SemVer 目录。

## 2. 修改 manifest

编辑 `.zeta-plugin/plugin.json`：

- `id` 必须与 `<publisher>/<plugin-name>` 完全相同；
- `version` 必须与版本目录名完全相同；
- `displayName` 和 `description` 面向用户说明用途；
- `compatibility.zeta` 使用明确的 SemVer requirement；
- contribution ID 使用 lowercase kebab-case；
- package path 使用相对根目录的 slash-separated path；
- `permissions` 只声明实际需要的最小 capability。

Manifest 是 strict schema。不要添加未定义字段；展示扩展信息只能放到使用
`<publisher>/<key>` 命名的 `metadata` 中。

## 3. 编写 Skills

每个 Skill 目录至少包含 `SKILL.md`。其 YAML frontmatter 中的 `name` 必须和 manifest 的 Skill
contribution ID 一致：

```yaml
---
name: code-review
description: Reviews code changes for correctness and maintainability. Use for PR or diff review.
---
```

正文应说明：何时使用、所需输入、执行步骤、成功结果和停止条件。只有真正需要复用时才增加
`scripts/`、`references/` 或 `assets/`。

## 4. 编写声明式 Extensions

`declarativeExtensions[]` 的每个 path 都是包含 `package.json` 的静态 Extension 目录。外层 Plugin
version、内层 Extension version 和提交目录 version 应一起更新。静态包不得加入 executable 或把
`editorExtensions[]` 当成别名；若需要执行代码，必须走独立的可执行 Extension threat model。

## 5. 解释权限

PR 必须逐项解释所有非空权限：

| Permission | 必须说明 |
| --- | --- |
| `workspace` | 为什么需要 read/write，以及会访问哪些内容 |
| `network` | 每个 exact host 的用途和发送的数据 |
| `process` | package 内 executable 的用途、输入和副作用 |

禁止 wildcard network host、模糊的全目录权限和未由 contribution 使用的 process permission。
不得把 secrets 写入 manifest、Skill、MCP definition、fixture 或日志。

## 6. 本地验证

从仓库根目录运行：

```bash
cargo fmt --all -- --check
cargo test --locked --workspace
cargo clippy --locked --workspace --all-targets -- -D warnings
cargo run --locked -p marketplace-tool -- validate .
cargo run --locked -p marketplace-tool -- check-history . origin/main
```

Validator 直接复用 pinned Zeta revision 中的 `LocalPluginPackage`、normalized digest 和
`zeta-skills` frontmatter authority，不维护第二套 manifest parser。

维护者可以在不发布的临时目录中执行完整发行验收；命令和密钥边界见
[`docs/publishing.md`](docs/publishing.md)。投稿者不需要也不应获得任何 Marketplace signing key。

## 7. 提交 PR

推荐标题：

```text
plugin(chogng/code-review): publish 0.1.0
```

PR 中必须列出 contribution、permissions、network/process 行为、验证结果和版本不可变性声明。
审核通过不等于自动授予用户权限；Zeta 仍在安装后单独执行 Enable、Grant 和 Invoke 控制。
