# ChatGPT Web

Install from Customize → Plugins → Discover on Ash desktop for macOS or Linux.
Review the process permission. Use Node.js 22+ on PATH and an Ash build that
supports browser sync.

## Sync with a visible browser

1. Right-click **New Chat**, choose **Start syncing ChatGPT Web**, check the
   site and allow sync. Sign in to ChatGPT in the temporary Ash browser tab.
   Keep the tab open with the website sidebar expanded.
2. Choose a conversation in Ash. Use **Load more chats** to open a project.
   Ash shows visible titles and rendered text. Load older content on the site
   to make it available. Very long conversations show recent messages only.
3. Send text in Ash to start or continue a chat. Ash submits it once in the
   tab and mirrors the rendered reply. Use one conversation at a time. Leave
   the website composer empty. Check the website before retrying a send.
4. **Stop syncing ChatGPT Web**, close the tab or uninstall to disconnect.
   The live list and transcript disappear. Messages already sent stay on the
   website. Reconnecting requires approval and a new sign-in.

The live plugin supplies site rules. Ash handles the tab and page updates
locally. The live tool receives no transcript, login details or outgoing text.
Site layout and sign-in restrictions may interrupt sync. Manage projects,
attachments and non-text replies on the website. The regular website action
opens a separate session.

## Open ChatGPT and read an export

- Right-click **New Chat** and choose **Open ChatGPT Web**. Review the address
  and open it in Ash or the default browser. Sign in on the website to work
  with current conversations, projects, attachments and replies.
- To read a copy in the native sidebar, [export your ChatGPT data](https://help.openai.com/en/articles/7260999-exporting-your-chatgpt-history-and-data)
  and extract the ZIP. Choose **Import ChatGPT Web history…** and select the
  conversation JSON files together. Confirm before the local reader sees their
  contents. Choose only files you want to share with that local process.
- The sidebar shows text from the selected branch, grouped by project when
  project metadata exists. A project ID is used if the name is missing. Media,
  hidden messages and other branches are skipped. The copy is read-only. Open
  the original from the conversation to continue on the website. A missing
  conversation link opens the homepage.
- Import again to refresh. Each import replaces this profile's previous copy
  for this installation source. A failed import leaves that copy intact.
  Limits are 64 files and 64 MiB total, 4,096 conversations, 1,024 projects and
  4,096 visible messages per conversation. Each file must contain an array
  with at least one readable conversation.
- To remove the copy, run **Clear imported ChatGPT Web history…** from the
  command palette before uninstalling. Removing the plugin hides the source
  and preserves the local copy for reinstalling. Website sign-out is separate.

The standalone `chat-archive` contribution starts `server/chatgpt-web.mjs`.
Its app-only `chat_archive` tool reads the selected bytes over stdio and returns
normalized messages. It never opens local paths or makes network requests.
Ash handles the browser and local storage. The reader has no access to the
website's login state or live history.

## 中文

在 macOS 或 Linux 版 Ash 的「自定义 → 插件 → 发现」中安装并检查进程权限。
需要支持浏览器同步的 Ash 和 PATH 中的 Node.js 22 或更高版本。

### 在线同步

1. 右键「新建聊天」，选择「开始同步 ChatGPT Web」，核对网站并允许同步。在 Ash 的临时浏览器标签页中登录，保持标签页打开并展开网站侧栏。
2. 在 Ash 侧栏选择聊天，或用「加载更多聊天」打开项目。Ash 显示网页已加载的标题和正文。更早的内容需要先在官网加载。超长聊天仅显示最近的消息。
3. 在 Ash 发送文本即可新建或继续聊天。Ash 将消息提交到该标签页并实时显示回复。一次使用一个聊天，保持网页输入框为空。发送中断时请先检查官网再重试。
4. 停止同步、关闭标签页或卸载后，在线列表和正文从 Ash 消失，已发送的消息保留在官网。重新连接需要再次授权和登录。

在线插件只声明网页规则。Ash 在本地处理页面变化，在线工具不会收到聊天正文、登录信息或待发送文本。网页改版和登录限制可能影响同步。项目管理、附件和非文本回复请在官网处理。单独的官网入口使用另一个浏览器会话。

### 官网入口与只读副本

1. 在聊天模式中右键「新建聊天」，选「打开 ChatGPT Web」。核对地址后可在 Ash 或默认浏览器中打开。登录官网后可使用在线历史、项目、附件和续聊。
2. 如需在原生侧栏阅读，先[导出 ChatGPT 数据](https://help.openai.com/en/articles/7260999-exporting-your-chatgpt-history-and-data)并解压。在同一菜单选「导入 ChatGPT Web 历史记录…」，一次选中所有会话 JSON 文件。确认后，本地 MCP 进程会读取所选文件的内容。
3. 侧栏仅显示当前分支的可见文字。导出文件包含项目字段时按项目分组，缺少名称时显示项目 ID。只读副本不会自动同步。点「打开 ChatGPT Web」可回官网续聊，缺少有效会话链接时打开首页。
4. 每次导入最多 64 个文件，共 64 MiB，含 4,096 个会话、1,024 个项目，每个会话最多 4,096 条可见消息。每个文件须含至少一个可读会话。成功导入后替换当前配置中的旧副本，失败时保留旧副本。
5. 如需删除本地副本，卸载前在命令面板执行「清除从 ChatGPT Web 导入的历史记录…」。卸载会隐藏入口，保留副本供重装使用。退出网站账号需在官网操作。

独立的 `chat-archive` 通过标准输入输出接收选中的文件内容，不读取浏览器登录状态，也不发起网络请求。

## Search an export / 检索导出记录

Use the separate read-only search_export tool only for an explicitly selected local
conversations.json or numbered export (up to 64 MiB). Provide its absolute path and
a case-sensitive query. Optional role filters user or assistant messages. Pass
next_start as start for another page. Matching excerpts enter the agent conversation.
The tool has no access to the live browser or the imported sidebar database.

指定本地 conversations.json 或带编号的会话导出文件后，可按关键词和角色检索当前分支的可见消息。
单文件最多 64 MiB，每页最多 20 条。匹配片段会返回给当前智能体。此工具不查询浏览器或侧栏数据库。
