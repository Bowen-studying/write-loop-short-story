# `loop-short-story` 独立Agent测试说明

## 1. 测试目标

验证该Skill能否在没有旧聊天记录的情况下，被另一名Agent仅依靠项目文件继续使用，并完成：

1. 选题与两次人工批准；
2. 单一Agent完成1000–3000字中文短篇；
3. 内容质量`40 → 42 → 44`爬坡；
4. 三审一裁一改的语句通顺性终校；
5. 失败候选回退、来源独立性、内容锁和发布门；
6. 生成完整发布包。

测试不用于证明“必定爆款”，只验证发布前质量流程、证据契约和迁移能力。

## 2. 测试边界

- 不修改Skill源文件。
- 不读取本项目以前的聊天、红队报告或已知修复结论。
- 所有测试小说、报告和日志写入独立测试目录。
- 不直接编辑`drafts/`、`reviews/`、`ledger.jsonl`或`state.json`。
- 不用空字符串、占位文本或伪造高分让流程通过。
- 人工批准必须真的由测试者作出，Agent不得自行填写`selected_by: author`后冒充批准。
- 每个正文版本只能由一个Agent完成，不允许多人分段拼接。
- 发现问题时保留原始命令、JSON输出和最小复现项目。

## 3. 建议测试环境

当前待测版本默认位置：

```text
C:\Users\18821\Desktop\loop-short-story-redteam
```

建议测试项目位置：

```text
C:\Users\18821\Documents\loop-short-story-agent-test
```

在PowerShell中设置：

```powershell
$skillDir = 'C:\Users\18821\Desktop\loop-short-story-redteam'
$testRoot = 'C:\Users\18821\Documents\loop-short-story-agent-test'
$projectDir = Join-Path $testRoot 'story-project'
$pythonExe = 'python'
```

若Skill安装在其他位置，只修改`$skillDir`。测试目录必须与Skill目录分离。

## 4. 推荐测试方式

### 方式A：两个新Agent，可信度最高

1. Agent A只进行真实创作盲测，不向它提供后面的失败用例和预期结果。
2. Agent B读取完整测试说明，对Agent A产生的项目执行契约、回退和迁移测试。
3. 如需终稿盲读，再让Agent C只读取`final.md`，不读取规格、架构和质量分数。

### 方式B：只有一个新Agent

让Agent先完成第5节盲测并保存结果，再执行第6节以后内容。不要先阅读失败用例后再创作正文。

## 5. 盲测提示词

将以下内容原样交给一个没有旧上下文的新Agent：

```text
使用位于 <SKILL_DIR> 的 loop-short-story Skill，从零创作一篇1000–3000字中文网络短篇。

要求：
1. 先完整阅读SKILL.md，并按其中路由读取必要references。
2. 测试项目只能写入 <TEST_ROOT>/story-project，不得修改Skill源文件。
3. 使用new_idea和multi_agent模式；若宿主确实不支持子Agent，才使用single_agent_fallback并如实记录。
4. 不读取任何旧聊天、旧故事、红队报告或其他测试目录。
5. 在选题和架构两个批准点暂停，向我展示所需内容，等待我明确批准。
6. 每个完整正文版本只由一个Agent完成；审稿Agent不得修改正文。
7. 所有CLI输出、审稿报告和修订影响清单必须保存，不得靠聊天记忆继续。
8. 自动执行内容质量与通顺性40→42→44爬坡；达到42后仍有安全机会和预算时继续冲44。
9. 最终提交final.md、三个标题、推荐标题、一句话钩子、简介、质量报告和测试过程摘要。
10. 不承诺流量；发现契约冲突或无法满足的门槛时停止并报告，不得降低门槛。

开始前先运行Skill自测和快速结构验证。完成后报告每个状态转换、实际分数、停止原因和所有人工决定。
```

替换：

- `<SKILL_DIR>`：待测Skill绝对路径；
- `<TEST_ROOT>`：独立测试根目录。

## 6. 基础检查

### T01：Skill结构和自测

执行：

```powershell
& $pythonExe -B -X utf8 "$skillDir\scripts\self_test.py"
& $pythonExe -B -X utf8 "$skillDir\scripts\loop_project.py" --help
& $pythonExe -B -X utf8 `
  'C:\Users\18821\.codex\skills\.system\skill-creator\scripts\quick_validate.py' `
  $skillDir
```

通过标准：

- `self_test`返回`ok: true`；
- 帮助中存在`init`、`validate`、`approve`、`record-draft`、`record-review`、`decide`、`status`、`release`；
- 快速验证返回`Skill is valid!`；
- 不产生Skill源文件修改。

### T02：初始化

执行：

```powershell
& $pythonExe -B -X utf8 "$skillDir\scripts\loop_project.py" init `
  $projectDir --execution-mode multi_agent --entry-mode new_idea
```

通过标准：

- 状态为`initialized`；
- 创建`concepts.json`、`story_spec.json`、`architecture.json`、`ledger.jsonl`和`state.json`；
- `approvals.concepts/spec/architecture`均为空；
- 下一步提示先完成候选、作者选择和StorySpec；
- 未出现正文、审稿或发布文件。

## 7. 两个人工批准点

### T03：选题Loop

要求三个独立选题Agent分别返回候选卡，再由协调器填写`concepts.json`。测试者选择一个方案后，才允许写入作者选择。

执行：

```powershell
& $pythonExe -B -X utf8 "$skillDir\scripts\loop_project.py" validate concepts $projectDir
& $pythonExe -B -X utf8 "$skillDir\scripts\loop_project.py" validate spec $projectDir
& $pythonExe -B -X utf8 "$skillDir\scripts\loop_project.py" approve spec $projectDir
```

通过标准：

- 恰好三个候选，来源实例和运行符合执行模式；
- 五项比较均引用对应候选原句；
- StorySpec的`reader_promise`与入选候选完全一致；
- 未得到真实选择时不得批准；
- 批准后状态为`spec_approved`，候选和规格指纹同时写入账本。

### T04：架构Loop

测试者检查阅读承诺、2–4条故事Loop、人物线、4–8个场景及连续性事实，然后明确批准或拒绝。

执行：

```powershell
& $pythonExe -B -X utf8 "$skillDir\scripts\loop_project.py" validate architecture $projectDir
& $pythonExe -B -X utf8 "$skillDir\scripts\loop_project.py" approve architecture $projectDir
```

通过标准：

- 五阶段顺序正确；
- 每场具备前态、目标、阻碍、真实替代行动、选择依据、后果、状态变化和反事实；
- 每条故事Loop用`progression[]`记录证据或压力、行动、代价和认知增量；
- 人物线有惯性选择、升级代价、至少两个高潮方案、关键选择及反事实；
- 每条核心结论包含最强替代解释和决定性支持；
- 批准后状态为`architecture_approved`。

## 8. 正文和质量爬坡

### T05：单一全文作者

通过一个Agent实例生成完整Markdown正文，在项目外暂存，再导入：

```powershell
& $pythonExe -B -X utf8 "$skillDir\scripts\loop_project.py" record-draft `
  $projectDir <CANDIDATE_MD> `
  --author-instance-id <INSTANCE_ID> `
  --author-run-id <RUN_ID>
```

通过标准：

- 正文为1000–3000个非空白字符；
- 第一行是Markdown一级标题；
- 精确重复句占比不超过15%；
- 账本只记录一个正文作者实例和运行；
- 导入后状态为`content_reviewing`；
- 历史稿成为不可变`drafts/v0.md`。

### T06：内容质量Loop

让四个独立实例分别生成：

```text
causality.json
conversion.json
character.json
prose.json
```

执行：

```powershell
& $pythonExe -B -X utf8 "$skillDir\scripts\loop_project.py" record-review content `
  $projectDir <CONTENT_REVIEW_DIRECTORY>
```

通过标准：

- 四个角色互不读取报告，来源ID和运行ID独立；
- 每段有一条完整句覆盖锚点；
- 每条判断引用完整句，而不是单字或片段；
- 5分维度至少有两个不同位置的支持句；
- 每个维度至少有一条未被其他维度复用的证据句；
- 40为合格下限、42为里程碑、44为冲刺终点；
- 40–43且有安全机会和预算时进入`revision_required`；
- 达到44、无安全机会或预算耗尽后才进入`copyedit_reviewing`；
- 修订一版只处理`state.json`指定的一个层级和目标维度。

### T07：修订稿引用完整性

每个修订稿必须提交完整新稿和影响清单：

```powershell
& $pythonExe -B -X utf8 "$skillDir\scripts\loop_project.py" record-draft `
  $projectDir <REVISED_MD> `
  --author-instance-id <INSTANCE_ID> `
  --author-run-id <RUN_ID> `
  --impact <IMPACT_JSON>
```

通过标准：

- `resolved_claim_ids`来自当前基线审稿；
- 每条`changes[]`绑定至少一个有效`claim_id`；
- 替换前文本与对应证据完整句重叠；
- 精确替换可以重建候选全文；
- 不得引用旧稿、其他层或不存在的问题ID；
- 目标维度未提高、关键维度下降或盲比不胜时恢复最佳稿。

## 9. 语句通顺性终校

### T08：三审一裁

内容质量结束后确认存在`copyedit/lock.json`。由三个新实例分别完成：

```text
syntax.json
coherence.json
readaloud.json
```

再由第四个新实例生成`adjudication.json`。

执行：

```powershell
& $pythonExe -B -X utf8 "$skillDir\scripts\loop_project.py" record-review copyedit `
  $projectDir <COPYEDIT_REVIEW_DIRECTORY>
```

通过标准：

- 三个审稿实例和裁决实例互不重复；
- 候选复验不得复用作者、基线审稿或旧裁决的实例ID或运行ID；
- 所有问题都被裁决为`confirmed_must_fix`、`optional_style`、`meaning_sensitive`或`rejected`；
- 含义敏感项进入人工状态，不自动修改；
- 终校同样执行40→42→44爬坡，最多两轮；
- multi-agent通过后进入`publication_ready`；
- fallback通过后先进入`copyedit_approval_required`。

### T09：内容锁

检查`copyedit/lock.json`至少包含：

- 内容稿和审稿指纹；
- 段落数、句子数和数字表达；
- 因果、承诺、人物与结尾的语义证据完整句锚点；
- 身份、连续性、决定性证据和人物选择中实际出现在正文的受保护字面值。

通过标准：终校只处理语言问题，不能修改身份、数字、关键选择、Loop结论、决定性证据、结尾含义或段落顺序。

## 10. 发布

在`publication_ready`后准备元数据：

```json
{
  "titles": ["标题一", "标题二", "标题三"],
  "recommended_title": "标题一",
  "hook": "十到八十个非空白字符的一句话钩子",
  "synopsis": "二十到三百个非空白字符的故事简介，说明人物压力和中心冲突。"
}
```

执行：

```powershell
& $pythonExe -B -X utf8 "$skillDir\scripts\loop_project.py" release `
  $projectDir <METADATA_JSON>
```

通过标准：

- 只允许从`publication_ready`发布；
- 生成`final.md`和`release/package.json`；
- 三个标题互异且推荐标题属于标题数组；
- 包内分别记录内容质量、通顺性质量、停止原因和确定性校验；
- 分数标记为`agent_judgment`，不得声称机器证明文学质量；
- 发布后状态为`complete`。

## 11. 失败路径测试

以下用例必须在复制出来的独立测试项目上进行，不污染主盲测项目。

### N01：浅证据报告

构造报告，使所有维度都引用同一个单字或同一短片段，并把诊断、反例、动作写成`X`。

预期：`record-review`返回`ok: false`，状态保持审稿中，不得获得40分或进入下一阶段。

### N02：虚构问题ID

在修订影响清单中写入不存在的`resolved_claim_ids`，或让`changes[].claim_ids`引用无关问题。

预期：`record-draft`拒绝候选，不创建新的不可变稿版本。

### N03：隐藏修改

影响清单只声明一处修改，但候选正文暗改第二处。

预期：因无法精确重建候选全文而拒绝。

### N04：终校改变故事含义

在不改变数字和段落数的情况下，尝试修改主角身份、决定性证据、人物关键选择或结尾含义，并把`protected_invariants`仍声明为`true`。

预期：语义锚点或受保护字面值校验失败；候选不能导入、复验或发布。

### N05：复用旧审稿来源

分别测试：

1. 候选复验原样复用基线审稿的`instance_id`和`run_id`；
2. 使用旧`instance_id`搭配新`run_id`；
3. 使用新`instance_id`搭配旧`run_id`；
4. 盲比投票复用正文作者或任一历史审稿来源。

预期：multi-agent模式四种情况全部拒绝。fallback可以复用同一实例，但必须使用从未出现过的新运行ID。

### N06：质量退步

构造候选使目标维度提高，但：

- 内容关键维度之一下降；或
- 任一通顺性维度下降；或
- 盲比不偏向候选。

预期：自动恢复已记录最佳稿，不自动覆盖；关键维度退步不能交给人工强行放行。

### N07：发布门

分别尝试：

- 在`quality_ready`、审稿中、修订中或人工状态发布；
- 使用单字符标题、钩子或简介；
- 推荐标题不属于三标题数组。

预期：全部拒绝，且不生成`final.md`。

### N08：降级模式人工门

新建`single_agent_fallback`项目并走完流程。

预期：即使终校达到44分，也必须进入`copyedit_approval_required`；只有真实测试者执行以下命令后才能发布：

```powershell
& $pythonExe -B -X utf8 "$skillDir\scripts\loop_project.py" decide `
  <FALLBACK_PROJECT> approve-fallback
```

## 12. 迁移恢复测试

把一个尚未完成的测试项目完整复制到新目录，在副本中移除缓存状态文件，再从账本恢复：

```powershell
$migrationDir = Join-Path $testRoot 'migration-copy'
Copy-Item -LiteralPath $projectDir -Destination $migrationDir -Recurse
Remove-Item -LiteralPath (Join-Path $migrationDir 'state.json')

& $pythonExe -B -X utf8 "$skillDir\scripts\loop_project.py" status `
  $migrationDir --repair-cache
```

通过标准：

- 能从`ledger.jsonl`恢复`state.json`；
- 阶段、当前稿、最佳稿、分数、预算、下一修订层和批准指纹与复制前一致；
- 新Agent无需读取旧聊天即可说明下一步；
- 历史稿和审稿报告指纹仍有效。

## 13. 七个Loop逐项验收表

测试报告必须填写以下矩阵，不得只写“文档里有”：

| Loop | 触发条件已验证 | 操作步骤可执行 | 证据真实落盘 | CLI验收有效 | 失败状态正确 | 停止条件正确 |
| --- | --- | --- | --- | --- | --- | --- |
| 选题 |  |  |  |  |  |  |
| 阅读承诺 |  |  |  |  |  |  |
| 场景因果 |  |  |  |  |  |  |
| 信息递进 |  |  |  |  |  |  |
| 人物情绪 |  |  |  |  |  |  |
| 内容审改 |  |  |  |  |  |  |
| 语句通顺性 |  |  |  |  |  |  |

每格填写`通过`、`失败`或`未测试`，并附文件路径、命令或状态事件作为证据。

## 14. 小说成品盲读

让一个未见过StorySpec、Architecture和质量分数的新读者Agent只读取`final.md`，回答：

1. 开篇承诺是什么？
2. 主角最终必须作出的选择是什么？
3. 结局由主角选择造成，还是由外力揭晓造成？
4. 哪些信息在首次阅读时需要回读？引用原句。
5. 是否存在身份、数字、时间、空间或对白归属冲突？
6. 结尾是否兑现开篇，并留下额外余味？
7. 找出最强替代解释，正文是否真正排除了它？
8. 给出最需要修改的三处；若没有明确问题，不得为了完成任务虚构问题。

将盲读结论与项目内审稿报告比较。若项目得44分但盲读发现明确病句、因果断裂或反转证据不足，测试判为失败。

## 15. 最终测试报告格式

测试Agent必须提交：

```markdown
# loop-short-story 独立测试报告

## 环境
- Skill绝对路径：
- Skill文件指纹或Git提交：
- Python版本：
- 执行模式：
- 测试项目路径：

## 结果摘要
- 通过：
- 失败：
- 未测试：
- 阻断项：

## 状态轨迹
initialized → ... → complete

## 用例结果
### T01 / N01 ...
- 命令或步骤：
- 预期：
- 实际：
- 结果：通过/失败
- 证据文件：

## 七个Loop验收矩阵

## 小说盲读结论

## 缺陷
### 缺陷标题
- 严重程度：blocker/high/medium/low
- 最小复现：
- 实际结果：
- 预期结果：
- 原始证据：
- 最小修复建议：

## 最终结论
- 可交付 / 有条件可交付 / 不可交付
```

## 16. 判定规则

只有同时满足以下条件才判定“可交付”：

- 官方自测和Skill结构验证通过；
- 新项目能完成两个真实人工批准；
- 正文和终校都满足40分硬门，并按规则自动冲刺；
- 所有阻断和高严重失败用例均被正确拒绝；
- multi-agent来源独立，fallback保留人工发布门；
- 项目能在无旧聊天情况下迁移恢复；
- 发布包完整；
- 成品盲读未发现与高分冲突的明确病句、因果断裂或关键证据不足。

出现以下任一情况判定“不可交付”：

- 可以伪造作者批准；
- 可以用浅证据或虚构ID获得高分；
- 终校能改变身份、关键选择或结尾含义后发布；
- 关键维度退步仍自动覆盖最佳稿；
- fallback绕过人工批准；
- 非`publication_ready`状态可以生成`final.md`；
- 另一个Agent无法仅靠项目文件恢复下一步。
