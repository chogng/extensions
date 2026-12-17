# 如何开发插件

插件可以连接服务、运行命令或为编辑器提供资源。一个插件可以组合多种能力，也可以附带 Skill。只分发工作流时，使用[独立 Skill 指南](https://github.com/chogng/extensions/blob/main/templates/skill/README.md)。

| 开发目标 | 从这里开始 | 可复制的示例 |
| --- | --- | --- |
| 连接已有的 HTTPS 服务 | [远程 MCP](#远程-mcp) | [任务查询](package/) |
| 在用户设备上运行脚本 | [本地 MCP](#本地-mcp) | [GitHub Checks](https://github.com/chogng/extensions/tree/main/src/plugins/github-checks/0.1.0) |
| 同时提供多个服务 | [多个 MCP 服务](#多个-mcp-服务) | [OpenAlex](https://github.com/chogng/extensions/blob/main/src/plugins/openalex/0.1.1/plugin.json) |
| 提供终端命令 | [CLI](#cli) | [Playwright CLI](https://github.com/chogng/extensions/tree/main/src/plugins/playwright-cli/0.1.27) |
| 提供语法、编辑器扩展、配色或翻译 | [资源插件](#资源插件) | [四种资源示例](https://github.com/chogng/extensions/tree/main/templates/plugin/examples) |
| 教智能体如何组合工具 | [附带 Skill](#附带-skill) | [任务查询工作流](package/skills/example-workflow/SKILL.md) |

## 创建第一个插件

下面的示例通过 OAuth 登录任务服务，列出本周到期的任务，并按 ID 查询负责人。需要 Rust 和 Cargo。所有命令都在仓库根目录运行。

还没有登记插件 ID 时，可以先校验仓库中的 GitHub Checks，确认本地环境可用。成功时最后一行显示 `validated 1 selected package version(s)`。

```sh
cargo run --locked -p marketplace-tool -- validate . plugins/github-checks/0.1.0
```

接下来复制[完整模板](package/)，包括图标、许可文件和示例工作流。以下命令假设目标版本目录尚不存在。

```sh
mkdir -p src/plugins/my-tasks
cp -R templates/plugin/package src/plugins/my-tasks/0.1.0
```

### 完整的 plugin.json

以下是复制前的[源清单](package/plugin.json)。`example.invalid` 是占位地址，只有换成真实的 MCP 端点后才能连接。

```json
{
  "id": "example-integration",
  "name": "Example Integration",
  "version": "0.1.0",
  "author": "Example",
  "homepage": "https://example.com",
  "type": "plugin",
  "supported_windows": [
    "ide",
    "agents"
  ],
  "icon": "assets/icon.svg",
  "summary": {
    "en": "Track tasks in Example.",
    "zh-CN": "跟踪 Example 中的任务。"
  },
  "description": {
    "en": "Connect an Example account and ask which tasks are due this week or who owns a blocked task.",
    "zh-CN": "连接 Example 账号后，可以查询本周到期的任务，或查找受阻任务的负责人。"
  },
  "api_url": null,
  "mcp_url": "https://example.invalid/mcp",
  "auth": "oauth",
  "tools": [
    "list_tasks",
    "get_task"
  ]
}
```

1. 打开 `src/plugins/my-tasks/0.1.0/plugin.json`，将 `id` 改为 `my-tasks`，保留 `version` 为 `0.1.0`。插件 ID 使用小写英文字母、数字和单个连字符，最多 64 个字符。
2. 替换名称、作者、简介、说明和图标。没有主页或图标时删除对应字段和不用的素材。
3. 根据[远程 MCP](#远程-mcp)填写服务地址、登录方式和工具名。同步修改 `skills/example-workflow/SKILL.md` 中引用的工具，或删除不需要的工作流。
4. 在包内 `README.md` 说明使用方法、数据去向、权限和副作用。核对 `LICENSE` 及 `assets/NOTICE.txt` 中的授权和署名。
5. 新 ID [完成登记](https://github.com/chogng/extensions/blob/main/CONTRIBUTING.md#提交新版本)后，在仓库根目录校验这个版本。

```sh
cargo run --locked -p marketplace-tool -- validate . plugins/my-tasks/0.1.0
```

通过时输出包含插件 ID、版本和摘要。若出现 `no registered publisher for plugin id`，先核对清单 ID 与目录名，再确认该 ID 已登记。校验不会连接服务。实际测试时，先查询本周到期的任务，再用其中一个 ID 查询负责人，核对两次结果是否对应同一项任务。

### 源码和发布包

开发者只维护一份 `plugin.json`。发布工具按 [Agent Plugins 规范第 6.1 节](https://agent-plugins.org/specification)生成标准文件。含 MCP 的插件在 ZIP 根目录有 `plugin.json` 和 `mcp.json`，无 MCP 的插件省略后者。源目录内同时放置内联服务配置和 `mcp.json` 会导致校验失败。

## 远程 MCP

[GitHub 完整清单](https://github.com/chogng/extensions/blob/main/src/plugins/github/0.2.2/plugin.json)展示了单个远程服务。服务字段直接写在根对象中，默认使用插件 ID 作为服务 ID。需要沿用已有服务名时填写 `mcp_id`。

| 字段 | 用法 |
| --- | --- |
| `mcp_url` | 服务实际接收 MCP 请求的 HTTPS 端点。 |
| `auth` | OAuth 服务填 `"oauth"`，公开服务填 `null`。清单不包含令牌、密钥或自定义请求头。 |
| `tools` | 填 `tools/list` 返回的公开工具原名。登录后才能确定工具时填 `[]`。 |
| `api_url` | 可选的公开 HTTPS API 展示地址。省略或填 `null` 可隐藏。禁止凭据、查询参数和片段。此字段不会授予网络权限。 |

测试时核对登录前后的工具列表、一次成功调用和一次无权限调用。公开服务应能跳过登录。需要从官方 Registry 导入时，参见[导入 MCP 服务](https://github.com/chogng/extensions/blob/main/docs/publishing.md#importing-from-the-official-mcp-registry)。

## 本地 MCP

[GitHub Checks](https://github.com/chogng/extensions/blob/main/src/plugins/github-checks/0.1.0/plugin.json) 在本机汇总检查结果。下面的片段替换远程示例中的服务字段，配套文件为 [server/github-checks.mjs](https://github.com/chogng/extensions/blob/main/src/plugins/github-checks/0.1.0/server/github-checks.mjs)。

```json
{
  "mcp_url": null,
  "auth": null,
  "mcp_command": "./server/github-checks.mjs",
  "mcp_runtimes": { "type": "node", "version": ">=20", "dependencies": [] },
  "permissions": [{ "type": "process", "executable": "server/github-checks.mjs" }],
  "tools": ["summarize_checks"]
}
```

启动入口使用 Git 模式 `100755`。Windows 上可在暂存后运行 `git update-index --chmod=+x -- <路径>`。固定参数写入 `mcp_args`。脚本访问外部 API 时还要声明对应的[网络权限](https://github.com/chogng/extensions/blob/main/policy/permissions.md)。

以下命令运行仓库中已有示例的测试，检查服务能否启动并按预期汇总结果。测试需要 Node.js 20 或更高版本。

```sh
python3 tests/run_plugin.py github-checks 0.1.0
```

公共软件源已有上游服务时，优先使用固定精确版本的启动器，避免浮动标签。说明运行时、包管理器、首次联网和缓存行为。自带依赖的脚本和离线安装见 [MCP 运行时与依赖](mcp.md)。

## 多个 MCP 服务

使用 `servers` 代替根部的单服务字段。每项以服务 ID 为键，单独声明端点或命令、认证方式和工具列表。权限仍放在根部。以下片段把任务查询和公开帮助拆成两个服务。

```json
{
  "servers": {
    "tasks": { "mcp_url": "https://example.invalid/tasks/mcp", "auth": "oauth", "tools": [] },
    "help": { "mcp_url": "https://example.invalid/help/mcp", "auth": null, "tools": ["find_article"] }
  }
}
```

登录任务服务后分别调用两边的工具。退出登录后，公开帮助仍应可用。需要同时启动本地和远程服务时，可参考 [OpenAlex](https://github.com/chogng/extensions/blob/main/src/plugins/openalex/0.1.1/plugin.json)。

### 工具预览与连接器

每个服务最多列出 256 个不同工具。名称为 1 到 128 个 ASCII 字母、数字、点、下划线或连字符。保留上游原名，省略宿主添加的前缀。多服务条目可提供 `label` 和 `description`，每项最多 32 种语言且包含 `en`。使用单行纯文本，每种语言分别限 128 和 512 个 UTF-8 字节。

OAuth 服务会自动生成连接器和独立的凭据绑定。需要定制时，使用 `connector` 的 `id`、`name`、`description`。本地应用绑定和工具命名见 [MCP 进阶说明](mcp.md#工具命名与文档连接器)。

## CLI

从[命令行插件](https://github.com/chogng/extensions/blob/main/src/plugins/playwright-cli/0.1.27/plugin.json)开始。只提供命令时移除示例的所有 MCP 字段，在 `capabilities` 数组中加入如下声明。

```json
{ "kind": "cli", "id": "playwright-cli", "path": "cli/playwright-cli.cjs", "runtime": "node" }
```

命令入口放在 `cli/`。Node.js 脚本使用 `node`，可直接运行的程序使用 `direct`。在干净环境中检查帮助输出、正常调用和错误退出码。安装包本身不会授予执行权限。

## 资源插件

直接复制一种示例目录即可。例如，主题插件从下面的命令开始，然后将清单 ID 改为 `my-theme`。

```sh
mkdir -p src/plugins/my-theme
cp -R templates/plugin/examples/theme src/plugins/my-theme/0.1.0
```

资源目录通过 `capabilities` 中的 `asset` 声明。一个插件可以同时提供多类资源，每个目录有独立的 `package.json`。组合时保留一份根清单，合并能力和相关声明。

| 示例 | 需要修改的内容 | 验证方法 |
| --- | --- | --- |
| [语言](https://github.com/chogng/extensions/tree/main/templates/plugin/examples/language) | 在 `languages` 和 `language/package.json` 中保持语言 ID、文件扩展名一致。补充语法规则和代码片段，确保引用的文件存在。 | 打开 `.example` 文件，查看语言模式，并测试新增的语法规则和片段。 |
| [编辑器](https://github.com/chogng/extensions/tree/main/templates/plugin/examples/editor) | 在 `editor/` 放入标准扩展清单和实现。示例只声明了自定义编辑器，需补齐宿主要求的代码。 | 在目标编辑器中打开 `.example-document`，检查激活与文件关联。 |
| [主题](https://github.com/chogng/extensions/tree/main/templates/plugin/examples/theme) | 在 `theme/package.json` 中登记配色文件，调整 `theme/themes/example-dark.json`。 | 在主题列表选择 Example Dark，核对背景色和文字对比度。 |
| [本地化](https://github.com/chogng/extensions/tree/main/templates/plugin/examples/localization) | `localizations` 只声明一种语言。`localization/package.json` 中的 `locale` 和语言名称须匹配，并提供 `schemaVersion: 1`、`catalogVersion` 及非空 `bundles`。 | 在兼容的宿主中切换到法语，检查 `example.hello` 是否显示为 `Bonjour`。 |

语言服务器以 `executable` 能力放在 `server/` 下，声明 `node` 或 `direct` 运行时。对应的 `languages[].languageServer` 引用该能力的 ID。服务通过标准输入输出接收 LSP 请求，启动时无需额外参数。一个插件可支持多种语言，见 [YAML 示例](https://github.com/chogng/extensions/blob/main/src/plugins/yaml/1.0.5/plugin.json)。

## 附带 Skill

在包内创建 `skills/<名称>/SKILL.md`，将所需脚本、参考文档和素材放在同一目录。发布工具自动发现入口。参考[任务工作流](package/skills/example-workflow/SKILL.md)，用一个已知任务测试工具选择、调用顺序和缺少输入时的行为。

## 清单与素材检查

- `supported_windows` 至少选择 `ide` 或 `agents` 中的一项，按实际支持范围填写。窗口声明与运行时、权限相互独立。
- `summary` 和 `description` 的语言键一致，包含 `en`，最多 32 种语言。官方插件还需 `zh-CN` 和 `author`。每种语言的简介为单行，最多 120 个字符，正文最多 4096 个 UTF-8 字节。
- `homepage` 使用无凭据、无片段的 HTTPS 地址。`license` 可填写许可标识。能力路径相对包根目录，禁止绝对路径、`..`、反斜杠、软链接和硬链接。各项手写能力的路径不能重复。
- 更新已发布插件时新建版本目录，修改 `version`，同步更新工具预览。测试入口、增量校验和提交要求见[投稿指南](https://github.com/chogng/extensions/blob/main/CONTRIBUTING.md#验证与测试)。

### 插件图标

`icon` 指向包内的静态 UTF-8 SVG，最大 64 KiB，无需额外声明能力。使用透明背景和正方形 `viewBox`。在浅色与深色背景下以 32 × 32 像素检查，图形长边约 30 像素。品牌图标保留原有比例和授权信息。

只使用一个 SVG 根元素以及组、路径、圆和矩形。使用十六进制颜色或 `none`、数值几何属性、描边宽度、端点、连接、填充规则与透明度。展开变换，移除样式、脚本、事件、外部引用、动画、注释、DTD 和 XML 声明。
