# Extensions

产品无关的、受签名保护的 capability registry。仓库负责 package 发现信息、版本化且不可覆盖的 payload、
publisher namespace、精确撤销和 TUF 发行；任何产品都可以选择消费，也可以完全不使用它。

本仓库是远端 Extensions 资源仓库，不是本地安装器。它通过 GitHub Pages/HTTPS 发布 TUF metadata、签名 catalog、
revocations 和 package targets。每个消费产品在自己的进程内实现 Marketplace Manager，负责下载后的
校验落盘、安装、更新、卸载、lease 与 capability handoff；本仓库不提供 Manager 进程、JSONL 服务、
安装数据库或产品专属 adapter。远端消费契约见
[`docs/marketplace-distribution-api-v1.md`](docs/marketplace-distribution-api-v1.md)。

在线目录：[chogng.github.io/extensions](https://chogng.github.io/extensions/)，[Agent Plugins 1.0 投稿指南](https://chogng.github.io/extensions/contributeschema/)。

## 快速开始

新版本使用两种包类型。独立 Skill 放在 `src/skills/`，其他集成都放在 `src/plugins/`。主题、语言、编辑器和本地化可以作为插件的唯一能力，也可以组合发布。

每个版本只维护一份市场清单和一个包目录。发布工具从清单生成签名元数据和网站目录。
多语言简介、概览正文、项目主页和下载量开关都写在[同一份清单](CONTRIBUTING.md#简介与正文)里。

1. 按[包类型与目录对照表](docs/package-authoring.md)选择模板。
2. 将模板的 `package/` 内容复制到版本目录。例如 [Skill 模板](templates/skill/) 对应 `src/skills/example-workflow/0.1.0/`。
3. 编辑根目录的 Agent Plugins 1.0 清单 `plugin.json`。在 `extensions["io.github.chogng.extensions"]` 中填写[获准的发布者](policy/allowed-publishers.txt)和来源。更新时创建新的 SemVer。
4. 在仓库根目录校验，再按[投稿指南](CONTRIBUTING.md#4-验证)完成其余检查。

   ```bash
   cargo run --locked -p marketplace-tool -- validate .
   ```

多人并行开发时，每个插件用独立分支。同一台机器上的多个任务可以分配到不同的 Git worktree。
用下面的命令单独检查一个版本，或检查当前分支和工作区相对基线新增的版本。
详见[按插件开发与测试](CONTRIBUTING.md#4-验证)。

```bash
cargo run --locked -p marketplace-tool -- validate . plugins/github/0.1.3
cargo run --locked -p marketplace-tool -- validate-changed . origin/main
python3 tests/run_plugin.py github 0.1.3
```

MCP 服务随插件发布。即使只提供一个服务，也使用[插件模板](templates/plugin/)，在根目录的 `mcp.json` 中配置服务。以下命令可将官方 MCP Registry 条目导入为固定版本的插件。

```bash
cargo run --locked -p marketplace-tool -- \
  import-mcp . marketplace <official-registry-server-name> latest
```

导入只生成待审核源码，不会发布或签名；`latest` 会在导入时解析成精确版本。支持范围与安全限制见
[`docs/package-authoring.md`](docs/package-authoring.md#importing-from-the-official-mcp-registry)。

## 本地 Pages 预览

修改目录页面或卡片交互后，可以先在本地预览与 GitHub Pages 相同的完整分发产物：

```bash
./tools/preview-pages.sh
```

脚本会依次运行 `validate`、`build` 和 `verify`，然后在
`http://127.0.0.1:4173/` 提供静态页面。它使用系统临时目录中的一次性 TUF 密钥和构建目录，
不会使用生产密钥，也不会写入 GitHub Releases 或 Pages。需要换端口时可以运行
`MARKETPLACE_PREVIEW_PORT=4174 ./tools/preview-pages.sh`；按 `Ctrl-C` 会停止服务并清理临时文件。

## Source layout

```text
extensions/
├── catalog/<family>/<name>/<version>.json         # 已发布版本的只读归档
├── src/<family>/<name>/<version>/                 # 包内容和 plugin.json
├── tests/plugins/<name>/                         # 插件专属测试，不进入分发包
├── templates/                                    # 无 consumer 依赖的起始模板
├── policy/allowed-publishers.txt                  # 当前部署允许的 namespace
├── revocations/revocations.json                   # exact package tombstones
├── site/index.html                                 # 静态目录页面骨架
├── site/catalog.css                                # 目录页面样式
├── site/catalog.ts                                 # 通用目录卡片与交互
├── site/catalog.js                                 # TypeScript 编译产物
├── site/tsconfig.json                              # 前端构建配置
├── package.json                                    # 前端构建脚本
├── distribution/trusted-root.json                 # 公共 TUF trust anchor
├── tools/marketplace-tool/                        # 独立 validator/publisher/verifier
└── .github/                                       # 投稿验证和受控的 main 发布
```

## Canonical contracts

| Surface | Authority |
| --- | --- |
| Package identity | package family + catalog path + `PackageManifest::{packageType, source, id, version}` |
| Payload integrity | `package::load_package` + `marketplace-package-v1` normalized digest |
| Capability paths | `PackageManifest::capabilities` + payload scanner |
| Language discovery | Plugin `languages[]` + signed `marketplace/languages/index.json` |
| Language server launch | `languages[].languageServer` + referenced executable `runtime` |
| UI localization discovery | Plugin `localizations[]` + opaque static locale catalogs |
| Remote consumer boundary | signed catalog metadata, revocations and exact TUF package targets |
| Web catalog presentation | validated manifests → `catalog-data.json` → `site/catalog.ts` / `site/catalog.js` card component |
| Legacy transition metadata | schema 1-only opaque `.marketplace/consumers/` data retained for immutable history |
| Publisher scope | `policy/allowed-publishers.txt` + `publishers/<publisher>` TUF delegation |
| Revocation | append-only exact `(id, version, digest)` tombstone; permits removal without identity reuse |
| Distribution verification | `verify::verify_distribution` using TUF directly |

`marketplace-tool` 没有任何产品源码依赖。它只依赖通用 crates，并在没有 consumer repository、
consumer release 或 consumer trust pin 的情况下完成 validate、build 和 verify。

## 开发与投稿

仓库所有者在早期开发 Marketplace 工具、schema 和自有 package 时，可以本地验证后直接更新
`main`；不要求为了个人开发创建 PR。第三方提交 package、Skill、Theme，或修改 publisher、撤销、
trust root 等安全边界时，应使用 PR 和独立审查。

## 当前状态

| 能力 | 状态 |
| --- | --- |
| Plugin（含 MCP）、Skill、Language、Editor、Theme、Localization 独立 packaging | ✅ |
| 按语言发现与签名语言索引 | ✅ |
| 产品无关模板与 catalog schema | ✅ |
| 新包禁止旧版消费者适配器 | ✅ |
| deterministic ZIP 和通用 normalized digest | ✅ |
| publisher delegation、TUF metadata 与独立 verifier | ✅ |
| no-overwrite history、revoked deletion 与 append-only revocation | ✅ |
| GitHub Pages 可搜索目录、品牌图标、中英文与明暗主题 | ✅ 已接线 |
| Release 下载量与逐卡显示控制 | ✅ 已接线 |
| HTTPS/TUF 静态分发与 fail-closed 独立 verifier | ✅ 已接线 |
| 产品本地 Marketplace Manager | ❌ 不属于本仓库，由各消费产品拥有 |
| 第三方 publisher onboarding | 尚未开放，工具和策略边界已具备 |

远端分发边界见 [`docs/marketplace-distribution-api-v1.md`](docs/marketplace-distribution-api-v1.md)，
Authoring 见 [`docs/package-authoring.md`](docs/package-authoring.md)，发布与密钥职责见
[`docs/publishing.md`](docs/publishing.md)。
