# 阶段三：降低跨Agent使用成本

## 需求ID

- `P3-SCHEMA`：发布版本化JSON Schema；canonical schema严格；宿主扩展仅允许`extensions`容器。
- `P3-CLI-SCHEMA`：增加`schema <artifact>`，输出指定产物的机器Schema。
- `P3-SCAFFOLD`：增加`scaffold architecture`，生成合法架构骨架。
- `P3-PREP-CONTENT`：增加`prepare-review content <project> <role>`。
- `P3-PREP-COPYEDIT`：增加`prepare-review copyedit <project> <role>`。
- `P3-NEXT`：增加`next --machine`，输出stage、合法下一步、角色、输入、输出路径、Schema和禁止复用provenance。
- `P3-ERRORS`：错误结构至少包含`code`、`json_pointer`、`expected`、`actual`和`hint`。
- `P3-PREFILL`：代码预填路径、指纹、输入范围、枚举、固定test_id和覆盖信息；Agent只填评分、判断、引用ID、诊断、动作和风险。
- `P3-SENTENCE-ID`：为正文建立稳定段落/句子ID；原句只保存一次，报告以ID引用并由内核展开/核验。
- `P3-SPEC`：统一StorySpec格式；选择真正YAML或`story_spec.json`，不得再用YAML扩展名存JSON。
- `P3-IDEMPOTENCY`：中断恢复和重复导入不得产生重复账本事实或覆盖不可变产物。
- `P3-VERSION`：历史Schema版本错误给出结构化、可操作的失败。

## 接手测试

全新Agent不读旧聊天，分别从`revision_required`、`human_decision_required`、`copyedit_reviewing`读取`next --machine`并生成下一份可导入产物，不得由协调器补字段。

## 对抗兼容测试

非法枚举、漏字段、任意附加字段；中文和空格路径；Windows PowerShell；可用时WSL/POSIX路径诊断；中断恢复、重复导入；历史Schema版本错误。

## 阶段门

确定性测试全部通过；fresh-agent-handoff与portability-adversarial两个新只读测试Agent均通过；不允许协调器手工补字段；现有阶段一、二测试无回归。最多三轮修复。
