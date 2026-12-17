# MCP 运行时与依赖

[本地 MCP 入门](README.md#本地-mcp)中的 `command` 位于 `mcp.json`。服务运行时写在 `plugin.json` 的 `extensions["io.github.chogng.ash"].servers[服务 ID].runtime`。多服务插件分别锁定各自的依赖。

## 第三方 stdio 沙箱

在 Ash 中，服务启动时只能读取插件包、受管运行时和必要系统文件。持久状态写入 `PLUGIN_DATA`。临时文件写入系统临时目录，服务退出时清理。工作区默认不挂载。宿主无法执行所需隔离策略时会拒绝启动。

本地服务默认离线。访问公开 API 需要[声明主机并获批](../../policy/permissions.md#network)。客户端应使用宿主注入的 `HTTPS_PROXY`，经 HTTP CONNECT 连接获批主机的 443 端口。客户端不支持代理时，应明确报错。包内的远程 MCP 地址不会给本地脚本增加联网权限。[OpenAlex](../../src/plugins/openalex/0.2.0/server/literature_mcp.py) 演示了 Python 标准库的代理配置。

## 锁定依赖

下例只展示 Node.js 的运行时字段。完整的 Python 服务见 [Crossref](../../src/plugins/crossref/0.1.2/plugin.json)。

```json
{
  "runtime": {
    "type": "node",
    "version": ">=20",
    "dependencies": [
      {
        "name": "is-number",
        "version": "7.0.0",
        "artifacts": [
          {
            "target": "any",
            "sha256": "7b75c1057198cf97696909a9bee176c9c5e9bcb5b03bf3ecef2f484defadd51e"
          }
        ]
      }
    ]
  }
}
```

| 项目 | 要求 |
| --- | --- |
| 解释器 | `.py` 使用 `python`，`.cjs`、`.mjs`、`.js` 使用 `node`。`version` 是非空的解释器版本范围。生成的 MCP 配置最多 64 KiB。 |
| 依赖清单 | 直接和间接依赖合并成一个列表，最多 128 个不同名称。每项锁定三段版本号和原始归档的小写 SHA-256。 |
| Python | 名称使用小写和连字符。`wheel` 相对 `https://files.pythonhosted.org/packages/`。纯 Python 3 wheel 可用 `any`，包括 `py2.py3-none-any`。原生依赖为每个目标提供 CPython wheel 并限制 ABI 次版本。 |
| Node.js | 每项使用 npm 官方源的一个 `any` 压缩包。依赖须能在扁平的 `node_modules` 中运行，无安装脚本。安装目录留在插件包外。 |

原生目标平台由 `x86_64` 或 `aarch64` 配合 `pc-windows-msvc`、`apple-darwin`、`unknown-linux-gnu` 或 `unknown-linux-musl` 组成。运行时不支持从源码构建、安装脚本、可编辑依赖、Python wheel 数据重定位或 `.pth` 文件。

发布工具只检查声明。宿主准备隔离环境时会校验归档并可复用缓存。依赖变更需要新版本。验证时应在没有预装第三方库的环境中启动服务，并检查工具列表与一次实际调用。

## 离线安装

常规安装省略 `dependencySource` 或设为 `"registry"`。明确要求离线分发时，所有托管的 stdio 服务都使用 `"bundled"`。保留版本号、目标、摘要和 wheel 路径，把原始归档放到包根目录的 `mcp-dependencies/` 下。

- Python 文件名为 `<小写 SHA-256>.whl`，Node.js 为 `<小写 SHA-256>.tgz`。同一文件可被多项依赖复用。
- 单文件上限 16 MiB，包上限 256 MiB。发布工具检查所有声明的目标。宿主按当前平台选择文件，校验失败时终止安装。
- 使用 Python 3.11 或更高版本，在仓库根目录运行[打包脚本](../../tools/bundle_mcp_dependencies.py)。第一条命令下载锁定的归档，第二条复用已有文件。两个输出目录都应为新目录。

```sh
python3 tools/bundle_mcp_dependencies.py plugins/docs/0.12.3 dist/offline/docs --download
python3 tools/bundle_mcp_dependencies.py plugins/docs/0.12.3 dist/rebuilt/docs --archives dist/offline/docs/mcp-dependencies
```

输出目录尚未签名。核对再分发许可和运行时要求后，以新版本提交。断网测试应覆盖正常安装和缺失归档两种情况。宿主仍须提供解释器和可信的插件安装来源。

## 工具命名与文档连接器

自有工具按应用和动作命名，动作使用 `snake_case`。例如 Word 服务 `word` 的 `read_document` 通常显示为 `mcp_ash_word_read_document`。第三方工具保留原名。名称冲突或超过 64 个 ASCII 字符时，使用宿主实际公布的名称，包括追加的摘要。清单预览和协议测试使用原始工具名。

文件处理需要独立运行时时，可单设 `<应用>-files` 服务，在文件工具上用 `_meta["ash/toolNamespace"]` 指定应用名。别名不改变路由和授权。

[Word 插件](../../src/plugins/docs/0.12.3/plugin.json)展示了本地应用绑定。生成的 `document-provider` 连接器通过 `mcpServer` 指向服务。只有应用调用 `document_provider` 完成描述、连接、绑定和断开。实时操作各自提供带类型的工具，从 `params._meta["ash/document"]` 获取已确认的句柄。写入前检查版本，修改后使快照失效。工具参数和返回结果都不应包含句柄。
