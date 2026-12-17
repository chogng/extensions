# 发布扩展

## 发布前

1. 确认待发布版本已进入 `main`，并通过[完整检查](CONTRIBUTING.md#提交前完整检查)。
2. 在 [Actions](https://github.com/chogng/extensions/actions/workflows/validate.yml) 确认对应提交的校验通过。
3. 如需检查目录和文档，运行 `./tools/preview-pages.sh`，打开 <http://127.0.0.1:4173/>。

首次部署时，在 GitHub 的 `marketplace-production` 环境配置四个签名密钥。
每项填入对应 PKCS#8 私钥的 Base64 编码。

| Secret | 签名范围 |
| --- | --- |
| `TUF_TARGETS_KEY_PK8_BASE64` | 顶层目标和委托策略 |
| `TUF_PUBLISHER_KEY_PK8_BASE64` | 发布者名下的包 |
| `TUF_SNAPSHOT_KEY_PK8_BASE64` | 快照 |
| `TUF_TIMESTAMP_KEY_PK8_BASE64` | 时间戳 |

根私钥离线保管。仓库只保存[受信任的根元数据](distribution/trusted-root.json)。

## 市场翻译

发布任务从 Ash 主分支读取 `localization/languages.json` 和 `extensions/*/package.json` 中的界面语言。私有仓库需要在 `marketplace-production` 环境配置只读的 `ASH_READ_TOKEN`。

自动翻译需要该环境的 `OPENAI_API_KEY`。可用变量 `TRANSLATION_MODEL` 指定模型，默认使用 `gpt-4.1-mini`。任务只提交缺少译文的英文摘要、说明和 MCP 服务预览。缺少密钥或服务失败时，未翻译的字段回退到英文。摘要和说明一起回退。

市场按语言、插件、字段和英文原文的 SHA-256 复用译文。人工修订优先于历史版本和自动翻译缓存。修订写入 [translation-overrides.json](policy/translation-overrides.json)，仅在英文原文完全一致时生效。下面的示例修改 OpenAlex 的服务名称。

```json
{
  "zh-CN": {
    "ash/openalex": {
      "servers/openalex-public/label": {
        "en": "OpenAlex public search",
        "text": "OpenAlex 公开检索"
      }
    }
  }
}
```

本地可从扩展市场仓库生成相同的翻译文件。下列命令假设 Ash 位于相邻目录。

```bash
mkdir -p dist
cargo run --locked -p marketplace-tool -- translation-source . dist/listings.json
python3 tools/translate_catalog.py ../ash dist/listings.json dist/translation-cache.json dist/translations.json
export MARKETPLACE_TRANSLATIONS="$PWD/dist/translations.json"
```

`build` 和 `verify` 使用同一份翻译文件。译文进入签名元数据和网站目录，发布包内容保持不变。

## 发布

打开 [Publish Extensions](https://github.com/chogng/extensions/actions/workflows/publish.yml)，
选择 **Run workflow**，分支选 `main`，留空 `reset_download_count`。

也可以在仓库根目录执行以下命令。

```bash
gh workflow run publish.yml --ref main
```

普通推送只触发校验。每周定时发布会刷新签名元数据，并发布当时 `main` 上的待发版本。

仅在需要清零下载量时填写 `reset_download_count`，例如 `ash/github@0.1.3`。
此操作会删除并重新上传相同的 Release 附件。

## 确认发布结果

- 核对运行记录的提交号，确认签名验证和 `Verify deployed Marketplace paths` 均通过。
- 在 [Releases](https://github.com/chogng/extensions/releases) 核对版本和 ZIP 附件。
- 对于公开展示的包，在 Pages 目录核对版本、文案和下载链接。

如果同版本的 ZIP 摘要不匹配，发布会中止。保留原附件，修复后提交新版本。

## 撤销版本

在原版本源码仍存在时运行以下命令，示例中的包 ID 和版本号换成实际值。

```bash
cargo run --locked -p marketplace-tool -- revoke . marketplace/package-name 1.2.3
cargo run --locked -p marketplace-tool -- validate .
```

核对 [撤销记录](revocations/revocations.json) 中的 ID、版本和摘要。
记录只能追加。完成[独立审查](CONTRIBUTING.md#提交-pr)并合入 `main` 后，重新发布。

检查线上 `targets/marketplace/revocations.json` 包含该记录。
目录应回退到最近的可用版本，没有可用版本时隐藏该包。原 ZIP 可能仍可下载。

签名密钥疑似泄露时，按[安全策略](SECURITY.md)处理。
