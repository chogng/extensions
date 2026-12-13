# Product window declarations

## 2026-12-13 Office plugins

Word 0.10.1, Excel 0.5.1 and PowerPoint 0.5.1 target the Agent window only. This reflects the intended document and artifact workflow. MCP availability alone does not determine the window declaration.

## 2026-10-25 review

Reviewed 2026-10-25: all 25 current package identities receive a new release with explicit `uiTargets`: 10 IDE and 15 shared. No existing market package is exclusive to Agent Window: the current Skill, MCP and Connector workflows are also consumed by IDE Chat. Existing runtime prerequisites remain in force.

The GitHub development package restarted at 0.1.0. Its retired releases are recorded in [revocations](../revocations/revocations.json). Each new version is schema 2; legacy CSS/YAML LSP routes are made explicit, and obsolete consumer adapters are omitted from the new Skill releases. Runtime package versions and upstream source pins are retained. The declarations live in signed catalog manifests; this table is review evidence, not recommendation policy.

| Package | Windows | Version | Review basis |
| --- | --- | --- | --- |
| [marketplace/ash-language-fr](../catalog/localizations/ash-language-fr/0.1.1.json) | Shared | 0.1.0 → 0.1.1 | 两个窗口的界面本地化。 |
| [marketplace/aurora-theme](../catalog/themes/aurora-theme/1.0.1.json) | Shared | 1.0.0 → 1.0.1 | 两个窗口共用的颜色主题。 |
| [marketplace/chrome-devtools-mcp](../catalog/mcp/chrome-devtools-mcp/1.7.1.json) | Shared | 1.7.0 → 1.7.1 | IDE Chat 与 Agent Window 均可调用浏览器工具；保留浏览器和运行时前置条件。 |
| [marketplace/chronicle](../catalog/skills/chronicle/1.0.1.json) | Shared | 1.0.0 → 1.0.1 | 供 IDE Chat 与 Agent Window 的 Agent 调用的工作流 Skill；原有工具与运行时前置条件保持有效。 |
| [marketplace/claude-frontend-design](../catalog/skills/claude-frontend-design/1.0.1.json) | Shared | 1.0.0 → 1.0.1 | 供 IDE Chat 与 Agent Window 的 Agent 调用的工作流 Skill；原有工具与运行时前置条件保持有效。 |
| [marketplace/code-review](../catalog/skills/code-review/1.0.1.json) | Shared | 1.0.0 → 1.0.1 | 供 IDE Chat 与 Agent Window 的 Agent 调用的工作流 Skill；原有工具与运行时前置条件保持有效。 |
| [marketplace/codex-superpowers-verification](../catalog/skills/codex-superpowers-verification/1.0.1.json) | Shared | 1.0.0 → 1.0.1 | 供 IDE Chat 与 Agent Window 的 Agent 调用的工作流 Skill；原有工具与运行时前置条件保持有效。 |
| [marketplace/commit](../catalog/skills/commit/1.0.1.json) | Shared | 1.0.0 → 1.0.1 | 供 IDE Chat 与 Agent Window 的 Agent 调用的工作流 Skill；原有工具与运行时前置条件保持有效。 |
| [marketplace/css](../catalog/languages/css/1.0.1.json) | IDE | 1.0.0 → 1.0.1 | CSS/SCSS/Less 编辑和语言服务器。 |
| [marketplace/github](../catalog/plugins/github/0.1.0.json) | Shared | 0.1.0 | IDE Chat 与 Agent Window 共用 GitHub 工作流，可通过宿主原生工具或已连接的 GitHub MCP 操作。 |
| [marketplace/go](../catalog/languages/go/1.0.1.json) | IDE | 1.0.0 → 1.0.1 | Go 源码语言资源。 |
| [marketplace/json](../catalog/languages/json/1.0.1.json) | IDE | 1.0.0 → 1.0.1 | JSON 系列文件的编辑与语法。 |
| [marketplace/keymap-sublime](../catalog/editors/keymap-sublime/1.0.1.json) | IDE | 1.0.0 → 1.0.1 | 源码编辑器键位。 |
| [marketplace/linear](../catalog/plugins/linear/1.1.1.json) | Shared | 1.1.0 → 1.1.1 | IDE Chat 与 Agent Window 共用 Linear Connector、MCP 和工作流 Skill。 |
| [marketplace/markdown](../catalog/languages/markdown/1.0.1.json) | IDE | 1.0.0 → 1.0.1 | Markdown 源码语言资源；不包含通用 Markdown 文档预览 Provider。 |
| [marketplace/playwright](../catalog/skills/playwright/1.0.1.json) | Shared | 1.0.0 → 1.0.1 | 供 IDE Chat 与 Agent Window 的 Agent 调用的工作流 Skill；原有工具与运行时前置条件保持有效。 |
| [marketplace/playwright-interactive](../catalog/skills/playwright-interactive/1.0.1.json) | Shared | 1.0.0 → 1.0.1 | 供 IDE Chat 与 Agent Window 的 Agent 调用的工作流 Skill；原有工具与运行时前置条件保持有效。 |
| [marketplace/playwright-mcp](../catalog/mcp/playwright-mcp/0.0.80.json) | Shared | 0.0.79 → 0.0.80 | IDE Chat 与 Agent Window 均可调用浏览器工具；保留浏览器和运行时前置条件。 |
| [marketplace/plugin-starter](../catalog/skills/plugin-starter/1.0.1.json) | Shared | 1.0.0 → 1.0.1 | 供 IDE Chat 与 Agent Window 的 Agent 调用的工作流 Skill；原有工具与运行时前置条件保持有效。 |
| [marketplace/python](../catalog/languages/python/1.0.1.json) | IDE | 1.0.0 → 1.0.1 | Python 源码语言资源。 |
| [marketplace/remote-workspace](../catalog/languages/remote-workspace/1.0.1.json) | IDE | 1.0.0 → 1.0.1 | SSH 配置文件编辑，不是远程连接 Provider。 |
| [marketplace/toml](../catalog/languages/toml/1.0.1.json) | IDE | 1.0.0 → 1.0.1 | TOML 配置文件编辑。 |
| [marketplace/typescript](../catalog/languages/typescript/1.0.1.json) | IDE | 1.0.0 → 1.0.1 | TypeScript/TSX 代码语言资源。 |
| [marketplace/xai-cloudflare-workers](../catalog/skills/xai-cloudflare-workers/1.0.1.json) | Shared | 1.0.0 → 1.0.1 | 供 IDE Chat 与 Agent Window 的 Agent 调用的工作流 Skill；原有工具与运行时前置条件保持有效。 |
| [marketplace/yaml](../catalog/languages/yaml/1.0.1.json) | IDE | 1.0.0 → 1.0.1 | YAML 编辑和语言服务器。 |
