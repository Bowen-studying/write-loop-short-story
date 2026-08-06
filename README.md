# loop-short-story

面向 1000-3000 字中文网络短篇的可迁移 Agent 写作质量工作流。

`loop-short-story` 将选题、架构、完整初稿、审稿、修订、终校和发布包组织为可验证的反馈闭环。这里的 Loop 指“生成 -> 审查 -> 定向修订 -> 复验”，不要求故事本身使用时间循环设定。

> 项目优化的是发布前质量代理指标，不承诺实际流量、收益或读者数据表现。

## 它解决什么

- 让一个完整故事能在不同 Agent 之间交接，而不依赖旧聊天记录。
- 让一个作者 Agent 完成全文，避免多人分段拼接造成叙事矛盾。
- 让审稿、修订和接受决定都关联到版本、证据、指纹和项目状态。
- 在内容质量结束后锁定关键事实，再单独检查全文的语句通顺性。
- 生成可发布的定稿、标题备选、一句话钩子、简介和质量摘要。

## 工作方式

```text
选题与规格批准
  -> 架构批准
  -> 单一作者完成初稿
  -> 内容审改爬坡
  -> 内容锁
  -> 语句通顺性终校
  -> 发布包
```

作者在规格和架构两个节点作最终批准。正文始终由一个作者 Agent 一次完成；审稿角色只返回结构化判断和证据，不能直接改写正文。

内容审改由因果、转化、人物、文字四个角色独立完成。系统以 45 分制记录 Agent 判断：40 分为合格门槛，42 分为进度目标，44 分为有条件自动追求的冲刺目标。候选稿只有在目标维度提高、关键维度不下降且盲比获胜时才能替换最佳稿。

内容锁建立后，`syntax`、`coherence`、`readaloud` 三个角色分别检查句法、局部逻辑和朗读流动性；裁决角色合并问题，单一 `copyeditor` 统一修改全文。终校不得改变身份、数字、关键选择、决定性证据、结尾含义或段落顺序。

## 可靠性边界

Python 内核负责验证文件、状态、指纹、引用、批准、预算和发布门；因果、人物、情绪和文字质量仍是 Agent 的判断，不被表述为机器证明。

多 Agent 宿主可使用独立实例完成作者与审稿角色。若宿主不支持隔离子 Agent，项目可使用 `single_agent_fallback`，但会保留额外的人工发布批准门。

项目不会内置模型 API、平台 API 或流量承诺。任何真实读者点击、完读、分享和评论数据都应在发布后单独验证。

## 跨 Agent 交接

项目文件保存规格、架构、正文版本、审稿报告、修订影响清单、内容锁和发布包。新 Agent 从 `state.json` 和 `ledger.jsonl` 恢复工作；`next --machine` 返回当前任务、输入、输出、Schema、指纹和来源隔离要求。

```text
python scripts/loop_project.py next <project> --machine
python scripts/loop_project.py schema <artifact>
python scripts/loop_project.py prepare-review content <project> <role> --instance-id <id> --run-id <id>
```

审稿输入由系统预填路径、指纹、覆盖范围和合法枚举。冷读任务额外使用不可变任务快照，导入时会验证角色、正文和快照指纹。历史审稿证据以原始字节哈希记录，篡改会被拒绝。JSON 工件兼容 UTF-8 与 Windows 常见的 UTF-8 BOM，系统生成文件保持标准 UTF-8。

## 快速开始

要求：Python 3。项目不依赖第三方 Python 运行库。

```bash
git clone https://github.com/Bowen-studying/loop-short-story.git
cd loop-short-story
python scripts/loop_project.py init my-story --execution-mode multi_agent --entry-mode new_idea
python scripts/loop_project.py next my-story --machine
```

使用已有设定、大纲或正文时，将 `--entry-mode` 改为 `existing_material`。完整步骤和每个状态的可导入产物见 [SKILL.md](SKILL.md)。

## 文档

- [写作流程与每个 Loop 的 SOP](references/loop-craft.md)
- [项目文件、Schema 与验收契约](references/contracts.md)
- [Agent 编排与降级模式](references/orchestration.md)
- [审稿、质量爬坡与终校规则](references/review-rubric.md)
- [文学判断门禁](references/literary-gates.md)
- [独立 Agent 测试说明](AGENT_TEST_GUIDE.md)

## 验证与限制

仓库包含确定性自测、契约测试、质量路由测试、文学门禁测试和 Agent 交接测试。可运行：

```bash
python scripts/self_test.py
python scripts/test_agent_dx.py
python scripts/test_literary_gates.py
```

这些测试验证工作流、证据契约和可迁移性；它们不等同于真实读者测试，也不构成对作品市场表现的预测。

## License

[MIT](LICENSE)
