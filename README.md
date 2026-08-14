# Marketplace

产品无关的、受签名保护的 capability registry。仓库负责 package 发现信息、版本化且不可覆盖的 payload、
publisher namespace、精确撤销和 TUF 发行；任何产品都可以选择消费，也可以完全不使用它。

Marketplace 不解析某个产品的私有 manifest。产品额外语义只能作为可选
`consumers.<consumer>` adapter metadata 存在；没有 consumer adapter 的 package 仍然是完整、可验证、
可发布的 Marketplace package。

在线目录：[chogng.github.io/marketplace](https://chogng.github.io/marketplace/)

## 快速开始

1. 从 `templates/plugin`、`templates/skill`、`templates/mcp`、`templates/language` 或
   `templates/theme` 选择匹配的模板。
2. 将 `package/` 和 `catalog.json` 放入对应的 source root 与 catalog root：

   ```text
   src/plugins/<package>/<version>/        catalog/plugins/<package>/<version>.json
   src/skills/<package>/<version>/         catalog/skills/<package>/<version>.json
   src/mcp/<package>/<version>/            catalog/mcp/<package>/<version>.json
   src/languages/<package>/<version>/      catalog/languages/<package>/<version>.json
   src/themes/<package>/<version>/         catalog/themes/<package>/<version>.json
   ```

3. 将 publisher 加入 [`policy/allowed-publishers.txt`](policy/allowed-publishers.txt)，然后运行：

   ```bash
   cargo run --locked -p marketplace-tool -- validate .
   ```

模板使用中性的 `example/*` identity，不包含产品专属目录或 manifest。首批仓库自带 package 位于
`marketplace/*` publisher identity，catalog manifest 通过 `source: "official"` 标记来源；publisher
只保留在 manifest 和签名 delegation 中，不参与目录层级。

## Source layout

```text
marketplace/
├── catalog/plugins/<package>/<version>.json                     # Plugin 发现信息
├── catalog/skills/<package>/<version>.json                      # Skill 发现信息
├── catalog/mcp/<package>/<version>.json                         # MCP 发现信息
├── catalog/languages/<package>/<version>.json                   # Language 发现信息
├── catalog/themes/<package>/<version>.json                      # Theme 发现信息
├── src/
│   ├── plugins/<package>/<version>/                             # Plugin payload
│   ├── skills/<package>/<version>/                              # Skill payload
│   ├── mcp/<package>/<version>/                                 # MCP payload
│   ├── languages/<package>/<version>/                           # Language payload
│   └── themes/<package>/<version>/                              # Theme payload
├── templates/                                    # 无 consumer 依赖的起始模板
├── policy/allowed-publishers.txt                  # 当前部署允许的 namespace
├── revocations/revocations.json                   # exact package tombstones
├── site/catalog-display.json                      # 可修改的逐卡展示控制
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
| Consumer metadata | bounded opaque JSON in `.marketplace/consumers/`, bound to the package digest |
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
| Plugin、Skill、MCP、Language、Theme 独立 packaging | ✅ |
| 按语言发现与签名语言索引 | ✅ |
| 产品无关模板与 catalog schema | ✅ |
| 可选 opaque consumer adapters | ✅ |
| deterministic ZIP 和通用 normalized digest | ✅ |
| publisher delegation、TUF metadata 与独立 verifier | ✅ |
| no-overwrite history、revoked deletion 与 append-only revocation | ✅ |
| GitHub Pages 可搜索目录、品牌图标、中英文与明暗主题 | ✅ 已接线 |
| Release 下载量与逐卡显示控制 | ✅ 已接线 |
| 第三方 publisher onboarding | 尚未开放，工具和策略边界已具备 |

Authoring 见 [`docs/package-authoring.md`](docs/package-authoring.md)，发布与密钥职责见
[`docs/publishing.md`](docs/publishing.md)。
