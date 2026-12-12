# ChatGPT Web

Install ChatGPT Web from Customize → Plugins in the desktop Agent Window. Use a
build with MCP Chat Provider v1 support, then reload the window after installation
or removal. The local stdio server requires Node.js 22 or newer on PATH and a
system that supports executable Node scripts (macOS or Linux).

This plugin supplies the Web and experimental ChatGPT entries, model family and
effort mapping, history format, pagination and reply routing. It uses an app-only
MCP tool. The desktop owns sign-in, remote requests, streaming, cancellation,
drafts and rendering. The tool receives catalog and routing metadata. It does not
need credentials, conversation text, files, or direct network access.

Uninstall and reload to return to native Ash Chat. Uninstalling keeps the account
signed in. Sign out in the desktop app first if needed.

## 中文

在支持 MCP Chat Provider v1 的 Ash 桌面版中，打开智能体窗口的「自定义 → 插件」，
搜索 ChatGPT Web，安装后重新加载窗口。需要 macOS 或 Linux，并能从 PATH 启动
Node.js 22 或更高版本。插件提供网页和实验性两个入口。账号、消息正文和附件保留在
桌面端与服务之间。卸载后重新加载窗口会回到 Ash 聊天。如需退出账号，请先在桌面端退出。
