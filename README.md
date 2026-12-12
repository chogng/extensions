# Extensions

产品无关的、受签名保护的 capability registry。仓库负责 package 发现信息、版本化且不可覆盖的 payload、
publisher namespace、精确撤销和 TUF 发行；任何产品都可以选择消费，也可以完全不使用它。

本仓库是远端 Extensions 资源仓库，不是本地安装器。它通过 GitHub Pages/HTTPS 发布 TUF metadata、签名 catalog、
revocations 和 package targets。每个消费产品在自己的进程内实现 Marketplace Manager，负责下载后的
校验落盘、安装、更新、卸载、lease 与 capability handoff；本仓库不提供 Manager 进程、JSONL 服务、
安装数据库或产品专属 adapter。远端消费契约见
[`docs/marketplace-distribution-api-v1.md`](docs/marketplace-distribution-api-v1.md)。

在线目录：[chogng.github.io/extensions](https://chogng.github.io/extensions/)，[Schema 2 投稿指南](https://chogng.github.io/extensions/contributeschema/)。

## 快速开始

1. 从 `templates/plugin`、`templates/skill`、`templates/mcp`、`templates/language`、
   `templates/editor`、`templates/theme` 或 `templates/localization` 选择匹配的模板。
2. 将 `package/` 和 `catalog.json` 放入对应的 source root 与 catalog root：

   ```text
   src/plugins/<package>/<version>/        catalog/plugins/<package>/<version>.json
   src/skills/<package>/<version>/         catalog/skills/<package>/<version>.json
   src/mcp/<package>/<version>/            catalog/mcp/<package>/<version>.json
   src/languages/<package>/<version>/      catalog/languages/<package>/<version>.json
   src/editors/<package>/<version>/        catalog/editors/<package>/<version>.json
   src/themes/<package>/<version>/         catalog/themes/<package>/<version>.json
   src/localizations/<package>/<version>/  catalog/localizations/<package>/<version>.json
   ```

3. 将 publisher 加入 [`policy/allowed-publishers.txt`](policy/allowed-publishers.txt)，然后运行：

   ```bash
   cargo run --locked -p marketplace-tool -- validate .
   ```

官方 MCP Registry 中的条目可以先转换成固定版本、可审查的本仓库 package：

```bash
cargo run --locked -p marketplace-tool -- \
  import-mcp . marketplace <official-registry-server-name> latest
```

导入只生成待审核源码，不会发布或签名；`latest` 会在导入时解析成精确版本。支持范围与安全限制见
[`docs/package-authoring.md`](docs/package-authoring.md#importing-from-the-official-mcp-registry)。

模板使用中性的 `example/*` identity，不包含产品专属目录或 manifest。首批仓库自带 package 位于
`marketplace/*` publisher identity，catalog manifest 通过 `source: "official"` 标记来源；publisher
只保留在 manifest 和签名 delegation 中，不参与目录层级。

每个版本只维护一份 `catalog/<family>/<package>/<version>.json`。多语言简介、概览正文、项目主页和
下载量开关都写在这份清单里。发布工具从中生成签名元数据和网站目录。参见[清单示例](CONTRIBUTING.md#简介与正文)。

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
├── catalog/plugins/<package>/<version>.json                     # Plugin 发现信息
├── catalog/skills/<package>/<version>.json                      # Skill 发现信息
├── catalog/mcp/<package>/<version>.json                         # MCP 发现信息
├── catalog/languages/<package>/<version>.json                   # Language 发现信息
├── catalog/editors/<package>/<version>.json                     # Editor 发现信息
├── catalog/themes/<package>/<version>.json                      # Theme 发现信息
├── catalog/localizations/<package>/<version>.json                # Localization 发现信息
├── src/
│   ├── plugins/<package>/<version>/                             # Plugin payload
│   ├── skills/<package>/<version>/                              # Skill payload
│   ├── mcp/<package>/<version>/                                 # MCP payload
│   ├── languages/<package>/<version>/                           # Language payload
│   ├── editors/<package>/<version>/                             # Editor payload
│   ├── themes/<package>/<version>/                              # Theme payload
│   └── localizations/<package>/<version>/                        # Localization payload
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
| Language discovery | `language` manifests + signed `marketplace/languages/index.json` |
| Language server launch | `languages[].languageServer` + referenced executable `runtime` |
| UI localization discovery | `localization` manifests + opaque static locale catalogs |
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
| Plugin、Skill、MCP、Language、Editor、Theme、Localization 独立 packaging | ✅ |
| 按语言发现与签名语言索引 | ✅ |
| 产品无关模板与 catalog schema | ✅ |
| schema 2 package 禁止 consumer-specific metadata | ✅ |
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
