# 维护扩展目录

## 展示与排序

[推荐列表](recommended-packages.txt)按优先级从高到低排列，每行一个完整包 ID。
有本地化文案的最新公开、未撤销版本按此顺序获得推荐排名。调整顺序后[重新发布](../PUBLISH.md#发布)，无需修改包版本。

新版本的 `plugin.json` 可设置 `show_download_count` 为 `false` 来隐藏下载量。

## 自动更新 npm 依赖

[更新任务](../.github/workflows/update-npm-dependencies.yml)每月 1 日 01:23 UTC 运行，也可从 `main` 手动触发。
它只更新[登记的包](npm-dependencies.json)，跟踪稳定的 `latest`，可能跨主版本。移除条目即可暂停。

以完整包 ID 为键，登记 npm 包名、完整的 `bin` 映射、Node 版本范围和许可证。每项选择一个入口。

| 字段 | 取值 |
| --- | --- |
| `server` | MCP 服务 ID，启动器位于 `./server/` |
| `script` | Skill 脚本路径 `skills/<id>/scripts/<file>` |
| `cli` | 清单中的 Node CLI ID |

启动器中用双引号固定一次精确版本，如 `"package@1.2.3"`。使用 `versioning: patch` 可独立递增包的补丁版本。

运行 `python3 tools/update_npm_dependencies.py` 预览，追加 `--write` 生成新版本。
遇到弃用、运行环境、许可证、命令入口、非稳定版本或撤销冲突时，先审查上游变化，再更新基线和配置。
自动任务校验通过后推送到 `main`，由[发布流程](../PUBLISH.md)签名分发。
