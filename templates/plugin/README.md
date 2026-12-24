# 如何开发插件

插件可以连接服务、运行命令或为编辑器提供资源。一个插件可以组合多种能力，也可以附带 Skill。只分发工作流时，使用[独立 Skill 指南](../skill/README.md)。

| 开发目标 | 从这里开始 | 可复制的示例 |
| --- | --- | --- |
| 连接已有的 HTTPS 服务 | [远程 MCP](#远程-mcp) | [任务查询](package/) |
| 在用户设备上运行脚本 | [本地 MCP](#本地-mcp) | [arXiv](../../src/plugins/arxiv/0.1.2/) |
| 同时提供多个服务 | [多个 MCP 服务](#多个-mcp-服务) | [OpenAlex](../../src/plugins/openalex/0.2.0/plugin.json) |
| 提供终端命令 | [CLI](#cli) | [Playwright CLI](../../src/plugins/playwright-cli/0.1.28/) |
| 提供语法、编辑器扩展、配色或翻译 | [资源插件](#资源插件) | [四种资源示例](examples/) |
| 教智能体如何组合工具 | [附带 Skill](#附带-skill) | [任务查询工作流](package/skills/example-workflow/SKILL.md) |

## Agent Window 原生视图

[Science 0.5.1](../../src/plugins/science/0.5.1/) 展示如何在 Chat 侧栏注册原生视图。插件在 `extensions["io.github.chogng.ash"].supported_windows` 中包含 `agents`，并在一个随包 Skill 的元数据中声明 `ash-view: '2'`。同目录的 [assets/view.json](../../src/plugins/science/0.5.1/skills/science/assets/view.json) 按顺序组合标题、正文、按钮、任务卡片和插件状态。视图复用 Ash 的控件、语言和主题。点击任务只创建可编辑草稿。宿主按安装身份核对 Skill 和 MCP 服务。

视图可在 `view.json` 顶层用 `"tags": ["preview"]` 标注预览功能，Agent Window 在侧栏入口名称旁显示 `Beta`。实验性功能使用 `"tags": ["experimental"]`。正式发布后移除相应标签。标签不影响插件的启用状态。

使用 TypeScript 编写视图时，可以从 `@ash/sdk` 导入 `View`，用 `satisfies View` 检查完整声明。单独定义区块和任务时可使用 `ViewBlock` 和 `ViewTask`。插件只需随包提供视图 JSON，无需打包 SDK。

组件和字段见 [Ash 视图契约](https://github.com/chogng/ash/blob/main/docs/plugins.md#111-agent-window-的插件视图)。市场按 Skill 资源打包视图，发布时无需编译界面。

## 创建第一个插件

下面的示例通过 OAuth 登录任务服务，列出本周到期的任务，并按 ID 查询负责人。需要 Rust 和 Cargo。所有命令都在仓库根目录运行。

还没有登记插件 ID 时，可以先校验仓库中的 arXiv，确认本地环境可用。成功时最后一行显示 `validated 1 selected package version(s)`。

```sh
cargo run --locked -p marketplace-tool -- validate . plugins/arxiv/0.1.2
```

接下来复制[完整模板](package/)，包括图标、许可文件和示例工作流。以下命令假设目标版本目录尚不存在。

```sh
mkdir -p src/plugins/my-tasks
cp -R templates/plugin/package src/plugins/my-tasks/0.1.0
```

### 完整的 plugin.json

[Agent Plugins 1.1.0](https://agent-plugins.org/specification) 要求[根清单](package/plugin.json)提供 `$schema` 和 `name`。市场发布还需要版本和英文简介。`displayName` 用于展示，省略时使用 `name`。

```json
{
  "$schema": "https://agent-plugins.org/schemas/1.1.0/plugin.schema.json",
  "name": "example-integration",
  "displayName": "Example Integration",
  "version": "0.1.0",
  "description": "Track tasks in Example.",
  "author": {
    "name": "Example"
  },
  "homepage": "https://example.com",
  "extensions": {
    "io.github.chogng.ash": {
      "supported_windows": [
        "ide",
        "agents"
      ],
      "metadata": {
        "ash/overview": "Connect an Example account and ask which tasks are due this week or who owns a blocked task."
      },
      "servers": {
        "example-integration": {
          "name": "Example Integration",
          "auth": "oauth",
          "tools": [
            "list_tasks",
            "get_task"
          ]
        }
      }
    }
  }
}
```

### 完整的 mcp.json

有 MCP 服务时，在同一目录放置 [mcp.json](package/mcp.json)。两份文件的 `$schema` 都指向 1.1.0。

```json
{
  "$schema": "https://agent-plugins.org/schemas/1.1.0/mcp.schema.json",
  "mcpServers": {
    "example-integration": {
      "type": "streamable-http",
      "url": "https://example.invalid/mcp"
    }
  }
}
```

1. 将 `name` 改成 `my-tasks`，保持 `version` 与目录名一致。更新展示名、作者、简介和图标。
2. 将 `example.invalid` 换成实际主机。Ash 根据远程端点生成网络权限请求。修改服务 ID 时，两份文件和附带工作流中的引用要一致。
3. 在 `README.md` 说明数据去向、所需权限和操作的副作用。核对 `LICENSE` 和 `NOTICE.txt`。
4. 在[登记插件](../../CONTRIBUTING.md#提交新版本)后运行校验。校验不会访问远程服务。

```sh
cargo run --locked -p marketplace-tool -- validate . plugins/my-tasks/0.1.0
```

## 远程 MCP

`mcpServers` 中的每项使用一个稳定的服务 ID。市场接受 `streamable-http` 和无凭据的 HTTPS 地址。示例中的 `extensions["io.github.chogng.ash"]` 保存 Ash 的窗口、OAuth 和工具预览设置。普通公开服务可以省略整个命名空间。服务配置中不保存令牌和密钥。

[GitHub 示例](../../src/plugins/github/0.3.0/plugin.json)展示了登录方式。宿主根据 `servers` 中的 `auth` 建立 OAuth 连接器和凭据绑定。测试时核对登录前后的工具列表、一次成功调用和一次无权限调用。上游导入见[导入 MCP 服务](../../CONTRIBUTING.md#导入-mcp-服务)。

## 本地 MCP

以下是使用包内脚本的 `mcp.json`。脚本按参数读取配置，把可写状态放在当前插件的持久目录。

```json
{
  "$schema": "https://agent-plugins.org/schemas/1.1.0/mcp.schema.json",
  "mcpServers": {
    "tasks": {
      "type": "stdio",
      "command": "./server/tasks.py",
      "args": ["--config", "${PLUGIN_ROOT}/server/config.json"],
      "env": { "CACHE_DIR": "${PLUGIN_DATA}/cache" },
      "cwd": "${PLUGIN_DATA}"
    }
  }
}
```

Ash 要求 `command` 指向包内可执行文件，Git 模式为 `100755`。Ash 根据命令路径生成进程权限请求。依赖托管运行时的脚本可在 `plugin.json` 的 `extensions["io.github.chogng.ash"]` 中声明[运行时依赖](mcp.md)。

```json
{
  "servers": {
    "tasks": {
      "name": "Tasks",
      "runtime": { "type": "python", "version": "~3.13.0", "dependencies": [] }
    }
  }
}
```

宿主在启动前创建 `PLUGIN_DATA`，升级后保留其内容。`PLUGIN_ROOT` 指向当前包根目录，也是默认工作目录。`cwd` 可以用 `./` 或任一路径变量开头，解析后必须留在对应目录内。`args`、`env` 的值和 `cwd` 只展开这两个占位符一次。`command` 和环境变量名不展开。`env` 是公开配置，不能覆盖保留变量或存放凭据。访问外部 API 时还需声明[网络权限](../../policy/permissions.md)。

## 多个 MCP 服务

[OpenAlex](../../src/plugins/openalex/0.2.0/mcp.json) 同时提供公开查询和登录服务。传输配置写入 `mcpServers`，Ash 的 `servers` 按相同 ID 匹配。每个服务独立声明运行时或认证方式。可在 `tools` 中列出上游工具原名，每个服务最多 256 项，省略宿主前缀。命名和文档绑定见 [MCP 进阶说明](mcp.md#工具命名与文档连接器)。

## CLI

从[命令行插件](../../src/plugins/playwright-cli/0.1.28/plugin.json)开始。只提供命令时省略 `mcp.json`，在 `extensions["io.github.chogng.extensions"].capabilities` 数组中加入如下声明。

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

资源目录通过 `extensions["io.github.chogng.extensions"].capabilities` 中的 `asset` 声明。一个插件可以同时提供多类资源，每个目录有独立的 `package.json`。组合时保留一份根清单，合并能力和相关声明。

| 示例 | 需要修改的内容 | 验证方法 |
| --- | --- | --- |
| [语言](examples/language/) | 在 `languages` 和 `language/package.json` 中保持语言 ID、文件扩展名一致。补充语法规则和代码片段，确保引用的文件存在。 | 打开 `.example` 文件，查看语言模式，并测试新增的语法规则和片段。 |
| [编辑器](examples/editor/) | 在 `editor/` 放入标准扩展清单和实现。示例只声明了自定义编辑器，需补齐宿主要求的代码。 | 在目标编辑器中打开 `.example-document`，检查激活与文件关联。 |
| [主题](examples/theme/) | 在 `theme/package.json` 中登记配色文件，调整 `theme/themes/example-dark.json`。 | 在主题列表选择 Example Dark，核对背景色和文字对比度。 |
| [本地化](examples/localization/) | `localizations` 只声明一种语言。`localization/package.json` 中的 `locale` 和语言名称须匹配，并提供 `schemaVersion: 1`、`catalogVersion` 及非空 `bundles`。 | 在兼容的宿主中切换到法语，检查 `example.hello` 是否显示为 `Bonjour`。 |

语言服务器以 `executable` 能力放在 `server/` 下，声明 `node` 或 `direct` 运行时。对应的 `languages[].languageServer` 引用该能力的 ID。服务通过标准输入输出接收 LSP 请求，启动时无需额外参数。一个插件可支持多种语言，见 [YAML 示例](../../src/plugins/yaml/1.0.6/plugin.json)。

## 附带 Skill

在包内创建 `skills/<名称>/SKILL.md`，将所需脚本、参考文档和素材放在同一目录。发布工具自动发现入口。参考[任务工作流](package/skills/example-workflow/SKILL.md)，用一个已知任务测试工具选择、调用顺序和缺少输入时的行为。

## 清单与素材检查

- 窗口限制使用 Ash 扩展的 `supported_windows`。按实际支持范围选择 `ide`、`agents` 或两者。
- `description` 是英文简介。官方插件还需要 `author.name`。扩展中的 `metadata["ash/overview"]` 可提供英文详细介绍。
- `homepage` 使用无凭据、无片段的 HTTPS 地址。`license` 可填写许可标识。能力路径相对包根目录，禁止绝对路径、`..`、反斜杠、软链接和硬链接。各项手写能力的路径不能重复。
- 更新已发布插件时新建版本目录，修改 `version`，同步更新工具预览。测试入口、增量校验和提交要求见[投稿指南](../../CONTRIBUTING.md#验证与测试)。

### 插件图标

市场从 `assets/icon.svg` 发现静态 UTF-8 SVG，最大 64 KiB，无需额外声明能力。使用透明背景和正方形 `viewBox`。在浅色与深色背景下以 32 × 32 像素检查，图形长边约 30 像素。品牌图标保留原有比例和授权信息。

只使用一个 SVG 根元素以及组、路径、圆和矩形。使用十六进制颜色或 `none`、数值几何属性、描边宽度、端点、连接、填充规则与透明度。展开变换，移除样式、脚本、事件、外部引用、动画、注释、DTD 和 XML 声明。
