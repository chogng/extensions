# Contributing a package

## 1. 创建不可变版本

从[包类型与目录对照表](docs/package-authoring.md)选择模板和对应的 `<family>`。
插件作者也可以使用 [Plugin Starter](docs/package-authoring.md#plugin)。
以 [Skill 模板](templates/skill/)为例，复制文件时按下表放置。

| 模板内容 | 目标路径 | 示例 |
| --- | --- | --- |
| `package/` 内的文件和目录 | `src/<family>/<name>/<version>/` | `src/skills/example-workflow/0.1.0/` |
| `catalog.json` | `catalog/<family>/<name>/<version>.json` | `catalog/skills/example-workflow/0.1.0.json` |

将 `id` 中的 `example` 替换为[已获准的 publisher](policy/allowed-publishers.txt)。
在包根目录提供 `README.md` 和 `LICENSE`，将模板中的许可文本替换为适用于该包的条款。
更新时为包目录和清单选用同一个新 SemVer，并同步填写 `version`。保留已发布版本，不得复用已撤销的版本号。
从旧版清单复制时，删除新清单中的 `license` 字段。

## 2. 填写 catalog

每个版本使用一份 Schema 2 清单。填写 `packageType`、`id`（`<publisher>/<name>`）、`version`、
`displayName`、`description` 和 `capabilities`。用 `source` 标记来源（`official` 或
`thirdParty`）。publisher 和来源都不增加目录层级。

按实际适用窗口填写 `uiTargets`（`ide`、`agents` 或二者）。每项能力使用小写连字符 ID 和包内相对路径。
各类包的能力约束见[类型规则](docs/package-authoring.md#family-rules)。新清单使用 `schemaVersion: 2`，
不得声明 `consumers` 或添加 `.marketplace/consumers/`。

### 简介与正文

每个版本的市场信息都写在同一份 [catalog 清单](templates/plugin/catalog.json) 中。
新发布的官方插件填写开发者名称 `developer` 和该版本的更新日期 `updatedAt`（`YYYY-MM-DD`）。
Ash 维护的所有类型的扩展包都使用 `ash/<name>` 和 `"developer": "Ash"`。认证状态由客户端根据签名和来源策略判断。
重新分发上游技能时保留 `source: thirdParty`、原作者信息和许可证。
更换发布者时新建版本，将旧包 ID 加入 [不再展示的包](policy/unlisted-packages.txt)。旧版本保留原始清单和文件。

新发布的官方插件必须在 `description` 和 `overview` 中同时提供 `en` 和 `zh-CN`。
其他包只有英文简介时，可以直接写 `"description": "Track tasks in Example."` 并省略 `overview`。
这种字符串写法最多 4096 个 UTF-8 字节。
需要正文或翻译时，在清单中使用下面两个对象。

| 字段 | 显示位置 | 写法 |
| --- | --- | --- |
| 简介 `description` | 发现列表、详情页标题下方 | 用一句话说明主要用途，单行，最多 120 个字符。 |
| 正文 `overview` | 详情页正文 | 从具体任务或使用示例写起，按需补充账号、运行环境和安装后操作。使用纯文本，段落间空一行，每种语言最多 4096 字节。 |

两个对象使用相同的语言标签，最多 32 种，必须包含默认语言 `en`。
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

能力路径相对包根目录，禁止绝对路径、`..`、反斜杠、符号链接和硬链接。
每个 `executable` 都必须声明 `runtime` 为 `direct` 或 `node`。

- **Plugin** 至少声明一个 `connector` 或 `mcp`，可以附带 Skill。
- **Skill** 独立成包时只声明一个指向 `skill/` 的能力，入口为 `skill/SKILL.md`。
  市场简介取自版本清单。宿主解释 `SKILL.md` 的正文和 frontmatter，仓库只检查入口文件是否存在。
  `skill/assets/` 等配套文件随 Skill 分发。
- **MCP** 支持本地 stdio 命令或远程 HTTP 端点。公共软件源已有权威上游时，优先使用固定精确版本的薄启动器，
  禁止使用 `latest` 等浮动标签。README 必须说明运行时、包管理器、首次联网要求和缓存行为。
  只有明确要求离线或完全自包含运行时，才打包完整上游依赖。
- **Language** 将 `language/` 声明为 `asset`，包含 `language/package.json`。
  `languages[].languageServer` 引用 `server/` 下的可执行能力。多种语言共用一个包，发布工具生成语言索引。
- **Editor** 将 `editor/` 声明为 `asset`，包含 `editor/package.json`，可另外声明可执行能力。
- **Theme** 将 `theme/` 声明为 `asset`，包含 `theme/package.json` 及引用的主题文件。
- **Localization** 在 `localizations[]` 声明一种语言，并将包含 `localization/package.json` 的
  `localization/` 声明为 `asset`。

可选图标用清单字段 `"icon": "assets/icon.svg"` 指定，无需单独声明能力。使用透明背景、正方形
`viewBox` 的[静态 SVG](docs/package-authoring.md#package-icons)，最多 64 KiB。
品牌图标优先使用获准使用的原版矢量图，保留路径和比例并注明来源。

## 4. 验证

### 按插件开发与测试

一个插件的日常改动集中在 `src/plugins/<name>/`、`catalog/plugins/<name>/` 和可选的
`tests/plugins/<name>/`。不同插件可以各自开分支、提交和评审。同一台机器上同时开发时，
可以用 `git worktree add -b feature/github ../extensions-github origin/main` 创建独立工作区。
同一插件的同一版本仍需协调，选择未发布且未撤销的版本号。

```bash
# 仅校验一个版本。选择器适用于所有包类型，使用目录名、包名和 SemVer。
cargo run --locked -p marketplace-tool -- validate . plugins/github/0.1.3

# 校验从分支共同祖先到当前工作区的变动，包含已提交、暂存、未暂存及未忽略的新包文件。
cargo run --locked -p marketplace-tool -- validate-changed . origin/main

# 独立运行插件测试。省略版本时测试该插件所有未撤销的版本。
python3 tests/run_plugin.py github 0.1.3
```

单版本校验核对清单、目录、发布者、包内容、撤销摘要和其他类型中同名同版本的目标冲突。
它不需要 Git 历史，适合旁边还有未完成草稿的工作区。增量校验还检查历史、删除和新增版本规则，
改动 `policy/`、`revocations/` 或 `templates/` 时自动执行全仓库校验。基线请替换成实际目标分支。

新插件可直接添加 `tests/plugins/<name>/test.py` 或 `test.mjs`。测试从仓库根目录运行，
第一个参数是要测试的版本。测试脚本、依赖和临时输出放在发布包之外。CI 自动发现测试入口，
每个受影响的插件独立运行。测试可能执行插件代码，请在独立测试环境中运行。发布工具只检查和打包文件。

### 提交前完整检查

```bash
cargo fmt --all -- --check
cargo test --locked --workspace
cargo clippy --locked --workspace --all-targets -- -D warnings
cargo run --locked -p marketplace-tool -- validate .
```

维护者直接更新 `main` 前必须完成这些检查。外部投稿在分支提交后还要执行历史检查。
下面以 `origin/main` 为基线，请按实际目标分支替换。检查通过 `<base>...HEAD` 选择变动路径，
未提交的新文件不会进入历史比较。此步骤会核对版本不可变性和新增官方插件的双语文案。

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

PR 应列出能力、[所需权限与副作用](policy/permissions.md)、验证结果和版本不可变性声明。
Marketplace 签名只证明来源和内容完整性，不代表 consumer 自动授予运行权限。

## 6. 维护发现页排序

目录维护者可在 [推荐清单](policy/recommended-packages.txt) 中按优先级填写包 ID，每行一个。空行和以 `#` 开头的行会被忽略。
发布工具将从 1 开始的顺位写入对应包最新上架且未撤销版本的签名字段 `marketplaceListing.recommendationRank`。
推荐包必须有本地化介绍。未入选的包省略该字段。顺位仅在当前目录内有效，与下载量、使用次数和开发者认证无关。

客户端可按签名字段 `marketplaceListing.updatedAt`（YYYY-MM-DD）从新到旧排序，缺少日期的条目排在最后。
调整推荐顺位无需修改已发布的安装包或更新日期，重新发布签名目录后生效。
