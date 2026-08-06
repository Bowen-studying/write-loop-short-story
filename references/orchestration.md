# Agent编排与权限契约

## 角色不是工作流引擎

把角色理解为审查视角，不把通用Agent宣传为新的专用能力。宿主负责并行、重试、人工暂停和实例隔离；Skill只定义可迁移的输入、输出和证据协议。

允许Codex子Agent、其他Agent框架或成熟工作流引擎实现同一协议。不得把宿主特定API写入项目事实文件。

## 权限边界

协调器独占项目写权限：

- 创建和读取项目状态；
- 把Agent原始返回写入外部临时位置；
- 校验通过后导入不可变稿件和报告；
- 展示人工批准或取舍；
- 执行确定性CLI。

子Agent只能返回指定产物：

- 选题Agent：一张候选卡；
- 正文或修订Agent：一篇完整Markdown正文，修订时另附影响清单；
- 审稿Agent：一个职责受限JSON报告；
- 裁决Agent：一个裁决JSON；
- 比较Agent：一个角色盲比票。

禁止子Agent直接编辑`story_spec.json`、`architecture.json`、`drafts/`、`reviews/`、`ledger.jsonl`或`state.json`。

跨Agent接手先运行`next <project> --machine`，只传递其中列出的输入、输出、Schema和禁止复用的provenance。审稿前由宿主用实例ID与运行ID调用`prepare-review`；宿主不得手工补路径、指纹、范围、测试ID、覆盖或枚举字段。

修订Agent只选择机器快照中的eligible claim，返回完整候选后由`prepare-revision`生成机械影响字段。含义敏感项没有自动拒绝路径；作者先用`prepare-exceptions`取得待填模板，把每个claim绑定到已批准风格约束并说明理由，之后才可`decide accept`。

## 独立性证明

`agent_id`字符串不能证明独立性。多Agent模式必须由宿主提供：

- 不同`instance_id`；
- 不同`run_id`；
- `independence: host_verified`；
- 角色之间不可读取彼此报告；
- 比较复验使用新的运行，而不是原审稿上下文续写。

脚本只能验证这些证明的一致性，不能自行证明宿主真的隔离。宿主不能提供证明时使用`single_agent_fallback`和`self_declared`；终校通过后仍须作者批准。

## 单一全文作者

每个完整稿版本必须由一个且仅一个Agent实例完成：

- 不按场景拆给多人；
- 不拼接多个正文候选；
- 不让协调器补写连接段或统一文风；
- 不用投票选择段落；
- 修订Agent读取完整基线稿并返回完整新稿；
- 允许不同版本更换Agent，但每个版本记录唯一实例和运行ID。

影响清单必须列出全部修改，并把每条替换绑定到当前基线审稿中可用的问题ID。脚本按顺序重放精确替换并与候选全文比对，防止“声明只改一处，实际重写全文”。

## 选题调度

1. 同时或顺序启动三个隔离实例。
2. 只提供同一份作者需求、禁用套路和目标字数。
3. 每个实例只返回一张完整候选，不看其他候选。
4. 协调器等待三张卡后比较，不让一个Agent补写另一个Agent。
5. 协调器把三张原卡、五项带候选原句的比较、推荐和风险写入`concepts.json`。
6. 作者选择后把唯一选择和理由写入`concepts.json`，通过`validate concepts`后才填写StorySpec；推荐不等于批准。

宿主没有并发能力时可以顺序运行，但必须清除前一个候选上下文，或明确标记为降级模式。

## 内容审稿调度

| 角色 | 精确`input_scope` | 负责维度 | 允许路由 |
| --- | --- | --- | --- |
| `causality` | `draft`, `architecture.continuity` | 因果逻辑、信息递进 | `structure` |
| `conversion` | `draft`, `story_spec.reader_promise` | 选题差异、开篇转化、承诺兑现 | `premise`, `promise` |
| `character` | `draft`, `story_spec.protagonist`, `story_spec.target_emotion` | 主角能动性、情绪冲击 | `character` |
| `prose` | `draft`, `story_spec.style_constraints`, `story_spec.credibility_constraints` | 文字自然度、结尾余味 | `prose` |

四份角色报告完成后，启动一个未参与正文或历史审稿的`literary_auditor`。它读取当前正文、批准产物和四份原始报告，只返回`literary-gates.json`，不得改写claim或评分。随后启动2–3个彼此隔离的`cold_reader`；每个冷读实例的精确`input_scope`只能是`draft`，只返回自己的`cold-reader-N.json`，不得读取StorySpec、Architecture、旧报告、审计结论或其他冷读报告。

文学审计者、冷读者、四个内容角色和正文作者在`multi_agent`模式下必须分别使用从未出现过的实例ID与运行ID，并为`host_verified`；降级模式至少使用全新运行ID和`self_declared`。任一冷读者明确报告因果断裂或需要回读时，协调器只能执行`structure`失败路由，不能用其他报告投票覆盖。

因果角色不得读取作者预设结局、Loop resolution或主题答案。它必须从正文和连续性事实独立推断核心结果、最强替代解释与决定性支持。

其他角色也只读取本职所需约束。协调器可以预填当前稿路径和指纹，不得预填评分、测试结果或结论。

新角色报告必须使用`claim_contract_version: 3`，并以`citation_id`引用当前稿的不可变文本索引；历史v2报告只允许原样复验。4分机会由角色本人同时提供`gap_to_five`、绑定该`citation_id`的`minimal_action`、`expected_gain: 1`、信心和回归风险。协调器不得粘贴引文、把“无需修改”改写成动作、把浮点信心映射为枚举，也不得为旧报告补齐字段；校验失败时把原始结构化错误交回同一角色重答。

## 终校调度

三审一裁一改：

1. `syntax`、`coherence`、`readaloud`使用三个不同实例，输入范围均为`draft`, `copyedit.lock`。
2. 三者阅读全文、互不读报告、只返回证据JSON。
3. 新的`adjudicator`核对原文、合并重复、驳回误判、标出含义敏感项，不改正文。
4. 一个`copyeditor`读取完整锁定稿和确认清单，返回完整新稿及全部精确替换。
5. 新一组三个实例复验；`instance_id`和`run_id`必须分别未在作者、基线审稿或既有裁决中出现，不得让原审稿实例仅换一个运行ID后证明自己的建议正确。
6. 优化候选使用不同于作者、基线审稿、候选审稿和裁决的新实例与新运行进行盲比；多Agent模式分别禁止复用任一旧实例ID或旧运行ID，而不是只禁止相同二元组。降级模式允许同一实例顺序执行，但每次必须使用未出现过的新运行ID。

含义敏感项立即进入人工处理，不消耗自动校改预算。只有作者用`copyedit/exceptions.json`把它与具体风格约束关联后，才可保留或继续修改。

## 状态驱动调度

每次CLI后重新读取`state.json`，只按记录字段调度：

```text
initialized
→ spec_approved（新选题入口须先通过concepts校验）
→ architecture_approved
→ content_reviewing
→ revision_required（内容修复或优化）
→ copyedit_reviewing
→ copyedit_revision_required
→ publication_ready
→ complete
```

人工状态：

- `human_decision_required`：非关键内容退步、终校退步或含义敏感项。
- `copyedit_approval_required`：降级模式通过后等待作者批准。
- `stopped`：题材失败或三轮内容修复仍不合格。

协调器不得自行推测下一阶段。状态缓存失配时从`ledger.jsonl`修复，不得手改状态。

## 过期与失败

- 新正文产生后，上一版报告不能复用。
- 规格变化使规格和架构批准过期；架构变化使架构批准过期。
- 任一历史稿、账本事件或报告引用失配时停止。
- Agent输出格式错误时只要求该Agent重新返回，不由协调器代填结论。
- 角色冲突通过独立裁决或人工取舍解决，不取平均数掩盖冲突。
- 工作流引擎重试只能重试同一受限任务，不得静默扩大上下文或修改作者决策。
