# Contributing a package

## 1. 创建不可变版本

从匹配的 `templates/<family>` 开始，并将 payload 和 catalog 放入对应路径：

```text
src/plugins/<package>/<version>/
catalog/plugins/<package>/<version>.json

src/skills/<package>/<version>/
catalog/skills/<package>/<version>.json

src/mcp/<package>/<version>/
catalog/mcp/<package>/<version>.json

src/languages/<package>/<version>/
catalog/languages/<package>/<version>.json

src/editors/<package>/<version>/
catalog/editors/<package>/<version>.json

src/themes/<package>/<version>/
catalog/themes/<package>/<version>.json

src/localizations/<package>/<version>/
catalog/localizations/<package>/<version>.json
```

例如 `src/skills/code-review/1.0.0/` 对应 `catalog/skills/code-review/1.0.0.json`；其他 package
family 使用相同的相对结构和各自的根目录。
manifest 中的 publisher ID 仍用于签名和撤销，但不参与目录层级。已经发布的版本不得修改；内容
变化必须创建新 SemVer。

## 2. 填写 catalog

通用 `catalog.json` 必须声明：

- `packageType`：`plugin`、`skill`、`mcp`、`language`、`editor`、`theme` 或 `localization`，并匹配物理 source root；
- `source`：`official` 或 `thirdParty`，只标记来源，不创建对应的目录或替代 publisher；
- 与目录一致的 `id` 和 `version`；
- 面向用户的 `displayName`、`description` 和 `license`；
- Plugin 至少声明一个 `connector` 或 `mcp`，并可附带 Skills；
- Skill 和 MCP 各声明一个同类型 capability；Language 只声明 asset 和可选 executable；
- Editor 使用 schema 2，恰好一个 `editor/` asset 和可选 executable；公开的 `editor/package.json` 及扩展自有字段由消费产品解释，registry 只原样归档，不能使用 legacy `consumers` 或 `.marketplace/consumers/`；
- Theme 只声明 asset；只有 `language` 声明 `languages[]`；
- 每个 capability 的 lowercase kebab-case ID 和 package-relative path。

新清单使用 `schemaVersion: 2`，不得声明 `consumers` 或添加 `.marketplace/consumers/`。

### 简介与正文

每个版本的市场信息都写在同一份 [catalog 清单](templates/plugin/catalog.json) 中。
只有英文简介时，可以直接写 `"description": "Track tasks in Example."` 并省略 `overview`。
需要正文或翻译时，在清单中使用下面两个对象。

| 字段 | 显示位置 | 写法 |
| --- | --- | --- |
| 简介 `description` | 发现列表、详情页标题下方 | 用一句话说明主要用途，单行，最多 120 个字符。 |
| 正文 `overview` | 详情页正文 | 从具体任务或使用示例写起，按需补充账号、运行环境和安装后操作。使用纯文本，段落间空一行，每种语言最多 4096 字节。 |

两个字段使用相同的语言标签，最多 32 种，默认语言为 `en`。新发布的官方插件同时提供 `zh-CN`。
正文应补充简介，避免逐字重复。完整技术说明放在包内 README。以下为清单片段。

```json
{
  "description": {
    "en": "Track tasks in Example.",
    "zh-CN": "跟踪 Example 中的任务。"
  },
  "overview": {
    "en": "Connect an Example account and ask which tasks are due this week or who owns a blocked task.",
    "zh-CN": "连接 Example 账号后，可以查询本周到期的任务，或查找受阻任务的负责人。"
  },
  "homepage": "https://example.com",
  "showDownloadCount": false
}
```

可选的 `homepage` 指向项目主页，使用不含凭据和片段标识符的 HTTPS 链接。网站默认显示下载量，
只在需要隐藏时写 `"showDownloadCount": false`。修改已发布版本的文案或展示设置需要创建新版本。

## 3. 编写 capability

新包可在 schema 2 清单声明 `"icon": "assets/icon.svg"`，路径相对包根。品牌图标优先使用获准使用的原版矢量图，保留路径和比例并注明来源。使用透明背景、正方形
`viewBox` 的[静态 SVG](docs/package-authoring.md#package-icons)，最多 64 KiB。图标无需声明能力，更新时递增包版本。

Skill 路径必须是包含 `SKILL.md` 的目录；`SKILL.md` 内容和 frontmatter 由 consumer 解释，Marketplace
不解析其语义。建议遵循目标 host 的 `name`、`description` 等 authoring 约定，但不把这些约定当作
package 完整性规则。Skill 内的 `assets/` 是配套文件，不是独立 capability。Language 必须提供
`language/package.json` 并将 `language/` 声明为 `asset`；如果
`languages[].languageServer` 指定了能力 ID，还必须在 `server/` 下提供对应的 executable 并声明
`runtime` 为 `direct` 或 `node`。Theme 必须提供
`theme/package.json` 并将 `theme/` 声明为 `asset`。MCP 定义支持 stdio command 或 HTTP endpoint；所有路径禁止
绝对路径、`..`、反斜杠、symlink 和 hard link。Marketplace 只验证、签名和分发 LSP，不执行它。

如果权威上游已经在公共 runtime registry 发布 MCP，默认只提交使用精确版本的薄启动器和使用说明，
不要复制整个上游依赖树。薄启动器禁止使用 `latest` 等浮动版本，并必须在 package README 中说明所需
runtime、包管理器、首次运行联网要求和缓存行为。只有 package 明确承诺离线或完全自包含运行时，才
vendor 完整的上游 runtime。

语言索引由发行工具从 `language` 的 `languages[]` 聚合生成；不要手工复制同一个 package 到多个
语言目录。

## 4. 验证

```bash
cargo fmt --all -- --check
cargo test --locked --workspace
cargo clippy --locked --workspace --all-targets -- -D warnings
cargo run --locked -p marketplace-tool -- validate .
```

维护者直接更新 `main` 前必须完成这些检查。外部投稿还应运行：

```bash
cargo run --locked -p marketplace-tool -- check-history . origin/main
```

## 5. 何时使用 PR

| Change | Workflow |
| --- | --- |
| 仓库所有者开发 engine/schema/tool | 验证后可直接更新 `main` |
| 仓库所有者维护早期自有 package | 验证后可直接更新 `main` |
| 第三方 package、Skill、Theme | PR + 自动校验 + capability 审查 |
| publisher policy、revocation、trust root | PR 或等价的独立安全审阅 |

外部投稿标题建议：

```text
package(example/code-review): publish 1.0.0
```

PR 应列出 capabilities、任何 executable/network side effect、consumer adapters、验证结果与版本
不可变性声明。Marketplace 签名只证明来源和内容完整性，不代表 consumer 自动授予运行权限。
