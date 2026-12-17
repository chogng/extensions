# 如何开发独立 Skill

独立 Skill 把一个可重复的任务写成工作流，例如按团队约定整理评审意见。需要同时发布服务、命令或编辑器资源时，改用[插件附带 Skill](../plugin/README.md#附带-skill)。

## 创建工作流

以下命令从仓库根目录复制[模板](package/)，将工作流命名为 `review-notes`。

```sh
mkdir -p src/skills/review-notes
cp -R templates/skill/package src/skills/review-notes/0.1.0
mv src/skills/review-notes/0.1.0/skills/example-workflow src/skills/review-notes/0.1.0/skills/review-notes
```

### 完整的 plugin.json

独立 Skill 使用标准 Agent Plugins 清单。以下是[模板原文](package/plugin.json)。

```json
{
  "$schema": "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json",
  "name": "example-workflow",
  "version": "0.1.0",
  "description": "A minimal independently installable Skill package.",
  "extensions": {
    "io.github.chogng.extensions": {
      "publisher": "example",
      "packageType": "skill",
      "source": "thirdParty",
      "displayName": "Example Workflow",
      "uiTargets": [
        "ide",
        "agents"
      ]
    }
  }
}
```

将 `name` 改成 `review-notes`，`version` 与版本目录一致。更新英文简介和显示名称，按实际发布者和支持的窗口填写 `extensions` 中的登记信息。模板中的 `example` 仅为占位值，发布者须在[允许列表](../../policy/allowed-publishers.txt)中。

## 编写 SKILL.md

编辑 `skills/review-notes/SKILL.md`。下面的例子约定了输入、分组方式和信息缺失时的行为。

```markdown
---
name: review-notes
description: 将代码评审意见整理成按文件分组的待办清单。
---

读取给定的评审意见，按文件路径分组。
每条待办保留原始行号和需要解决的问题。
缺少路径的意见列在“未定位”下，不猜测文件名或行号。
已解决的意见单独汇总。
```

每个独立包只包含一个工作流。脚本、参考文档和 `assets/` 放在入口旁边。图标如需显示在市场中，应在清单的登记信息中显式引用[符合要求的 SVG](../plugin/README.md#插件图标)。补充包根目录的使用说明和许可证。

## 验证工作流

在仓库根目录运行以下命令。

```sh
cargo run --locked -p marketplace-tool -- validate . skills/review-notes/0.1.0
```

发布工具检查文件结构，宿主负责解释 `SKILL.md` 的内容和头部。用两条指向同一文件的意见、一条缺少路径的意见和一条已解决的意见试运行。预期结果包含一个文件分组、一条未定位意见和一条已解决记录。提交前完成[投稿检查](../../CONTRIBUTING.md#验证与测试)。
