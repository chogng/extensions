# 提交插件和 Skill

## 提交新版本

| 开发目标 | 指南 | 版本目录 |
| --- | --- | --- |
| 服务、命令、编辑器资源或附带工作流的插件 | [如何开发插件](templates/plugin/README.md) | `src/plugins/<id>/<version>/` |
| 独立工作流 | [如何开发 Skill](templates/skill/README.md) | `src/skills/<name>/<version>/` |

新插件 ID 由维护者[登记发布者和来源](docs/publishing.md#plugin-registration)。提交时附上插件 ID、作者和上游项目地址。更新已有包时沿用原 ID，新建未发布且未撤销的 SemVer 目录。包根目录包含 `plugin.json`、`README.md` 和适用的 `LICENSE`。

## 验证与测试

在仓库根目录运行以下命令。将示例中的插件名、版本号和基线换成实际值。

```bash
# 仅校验一个版本。选择器适用于所有包类型，使用目录名、包名和 SemVer。
cargo run --locked -p marketplace-tool -- validate . plugins/github/0.2.2

# 校验从分支共同祖先到当前工作区的变动，包含已提交、暂存、未暂存及未忽略的新包文件。
cargo run --locked -p marketplace-tool -- validate-changed . origin/main

# 独立运行插件测试。省略版本时测试该插件所有未撤销的版本。
python3 tests/run_plugin.py github 0.2.2
```

单版本校验核对清单、目录、发布者、包内容、撤销摘要和其他类型中同名同版本的目标冲突。
单版本校验适合工作区内还有其他草稿的情况。增量校验还检查历史、删除和新增版本规则，
改动 `policy/`、`revocations/` 或 `templates/` 时自动执行全仓库校验。基线请替换成实际目标分支。

新插件可直接添加 `tests/plugins/<name>/test.py` 或 `test.mjs`。测试从仓库根目录运行，
第一个参数是要测试的版本。测试脚本、依赖和临时输出放在发布包之外。CI 自动发现测试入口，
每个受影响的插件独立运行。测试可能执行插件代码，请在独立测试环境中运行。发布工具只检查和打包文件。

### 提交前完整检查

```bash
cargo fmt --all -- --check
cargo test --locked --workspace
cargo clippy --locked --workspace --all-targets -- -D warnings
cargo run --locked -p marketplace-tool -- validate .
```

维护者直接更新 `main` 前必须完成这些检查。外部投稿在分支提交后还要执行历史检查。
下面以 `origin/main` 为基线，请按实际目标分支替换。检查通过 `<base>...HEAD` 选择变动路径，
未提交的新文件不会进入历史比较。此步骤会核对版本不可变性和新增官方插件的双语文案。

```bash
cargo run --locked -p marketplace-tool -- check-history . origin/main
```

## 提交 PR

| Change | Workflow |
| --- | --- |
| 仓库所有者开发 engine/schema/tool | 验证后可直接更新 `main` |
| 仓库所有者维护早期自有 package | 验证后可直接更新 `main` |
| 第三方 Plugin 或 Skill | PR + 自动校验 + capability 审查 |
| publisher policy、revocation、trust root | PR 或等价的独立安全审阅 |

外部投稿可使用以下标题。

```text
package(example/code-review): publish 1.0.0
```

PR 应列出能力、[所需权限与副作用](policy/permissions.md)、验证结果和版本不可变性声明。
Marketplace 签名只证明来源和内容完整性，不代表 consumer 自动授予运行权限。
