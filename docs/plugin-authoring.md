# Plugin authoring contract

本文件帮助作者正确填写模板；最终 parser authority 位于 Zeta 的 `zeta-plugins` crate。仓库中的
validator pin 到一个明确的 Zeta commit，升级 contract 时必须同时更新模板、文档、validator 和
`Cargo.lock`。

## 最小布局

```text
plugin-root/
├── .zeta-plugin/
│   └── plugin.json
├── skills/
│   └── example-workflow/
│       └── SKILL.md
├── README.md
└── LICENSE
```

只有 `.zeta-plugin/plugin.json` 是 package 必需文件。Marketplace submission policy 另外要求
`README.md`、`LICENSE`、description 和 license metadata。

## Manifest 字段

| Field | 规则 |
| --- | --- |
| `schemaVersion` | 当前只能是 `1` |
| `id` | `<publisher>/<name>`，两段均为 lowercase ASCII、数字和单连字符 |
| `version` | 严格 SemVer |
| `displayName` | 用户可读名称，不参与 identity |
| `description` | 简洁说明用户价值和使用边界 |
| `license` | SPDX identifier 或明确的 license label |
| `compatibility.zeta` | Zeta SemVer requirement |
| `contributions` | Skills、MCP servers、Connectors、assets 或 executable Editor Extensions |
| `permissions` | tagged permission list；空数组表示不请求额外 capability |
| `credentialSlots` | 只声明 credential 需求，绝不包含 secret value |
| `metadata` | 可选；key 必须是 `<publisher>/<key>` |

## Path 与 identity

- 所有 package path 都相对 Plugin root；
- 禁止绝对路径、`..`、反斜杠、空 segment、symlink 和 hard link；
- contribution ID 在同一种 contribution 中唯一；
- Skill frontmatter `name` 必须等于 manifest-local Skill contribution ID；
- 同一 `(Plugin ID, version)` 只能对应一个 normalized package digest。

## 为什么 starter 只包含 Skill

Skills-only Plugin 没有默认 process、network 或 workspace permission，最适合验证 authoring 和安装
链路。需要 MCP、Connector 或 executable Editor Extension 时可以扩展 manifest，但 PR 必须补充领域
定义、credential、权限和运行时 threat model；当前 CI 还没有覆盖这些贡献的全部 runtime 预检。

Zeta 的完整跨域契约见
[`docs/plugins.md`](https://github.com/chogng/zeta/blob/main/docs/plugins.md) 和
[`docs/skills.md`](https://github.com/chogng/zeta/blob/main/docs/skills.md)。
