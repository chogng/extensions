# Contributing a package

## 1. 创建不可变版本

从[包类型与目录对照表](docs/package-authoring.md)选择模板和对应的 `<family>`。
将模板的 `package/` 内容复制到 `src/<family>/<name>/<version>/`。包根目录保留 `README.md` 和适用的 `LICENSE`。
版本目录名和清单的 `version` 使用相同的 SemVer。旧版 `catalog/` 和对应的已发布文件只读，下载地址保持不变。更新时创建新版本，已撤销的版本号不能复用。

### 从本地插件投稿

本地目录、ZIP、Git 和市场投稿共用根目录的 [Agent Plugins 1.0](https://agent-plugins.org/specification) 清单 `plugin.json`。
已有插件只需在同一清单里补齐发布信息，并检查[对应类型的规则](docs/package-authoring.md#family-rules)。
发布工具从 `skills/<名称>/SKILL.md` 和 `mcp.json` 自动识别技能和 MCP 服务。

## 2. 填写 plugin.json

根字段填写 `$schema`、`name`、`version` 和英文 `description`。发布用的名称只含小写字母、数字和单连字符，最长 64 个字符。
`extensions["io.github.chogng.extensions"]` 中填写 `packageType`、[获准的 publisher](policy/allowed-publishers.txt)、`source`（`official` 或 `thirdParty`）、`displayName` 和 `uiTargets`（`ide`、`agents` 或二者）。发布工具生成 `<publisher>/<name>` 和签名目录。
`capabilities` 只列出连接器、资源和可执行文件。重新分发的上游技能保留原作者信息和许可证，来源用 `thirdParty`。

### 简介与正文

[插件模板](templates/plugin/package/plugin.json) 展示了双语清单。英文简介写在根字段 `description`，其他语言的简介写在市场扩展的 `translations`。`overview` 为每种语言提供正文，包括 `en`，最多 32 种语言。每条简介为单行，最多 120 个字符，正文最多 4096 个 UTF-8 字节。只有英文简介时可省略正文和翻译，简介最多 4096 字节。

新发布的官方插件要提供英文和简体中文，填写 `author.name` 和 `updatedAt`（YYYY-MM-DD）。Ash 维护的包使用 `publisher` 值 `ash` 和作者名 `Ash`。可选的根字段 `homepage` 使用无凭据和片段的 HTTPS 地址。`showDownloadCount` 设为 `false` 时隐藏下载量。

## 3. 编写 capability

能力路径相对包根目录，禁止绝对路径、`..`、反斜杠、符号链接和硬链接。
每个 `executable` 都必须声明 `runtime` 为 `direct` 或 `node`。

- **Plugin** 放在 `src/plugins/`，至少提供一个 `connector`、`mcp`、`cli` 或下列四类 `asset`，可以附带 Skill。
  主题、语言、编辑器和本地化模板均使用 `"packageType": "plugin"`，同一个插件可以组合不同资源。
  只提供 MCP 服务时也使用 `"packageType": "plugin"`。在 `mcp.json` 中配置一个或多个服务，支持本地 stdio 命令或远程 HTTPS 端点。
  公共软件源已有权威上游时，优先使用固定精确版本的薄启动器，
  禁止使用 `latest` 等浮动标签。README 必须说明运行时、包管理器、首次联网要求和缓存行为。
  只有明确要求离线或完全自包含运行时，才打包完整上游依赖。
- **Skill** 独立成包时只提供一个技能，入口为 `skills/<名称>/SKILL.md`。
  市场简介取自版本清单。宿主解释 `SKILL.md` 的正文和 frontmatter，仓库只检查入口文件是否存在。
  `skills/<名称>/assets/` 等配套文件随 Skill 分发。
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

一个插件的日常改动集中在 `src/plugins/<name>/` 和可选的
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
