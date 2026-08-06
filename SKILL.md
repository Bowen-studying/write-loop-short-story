---
name: loop-short-story
description: 使用文件系统项目、可执行写作SOP、证据化盲审、单一全文作者、40→42→44双阶段质量爬坡和内容锁，创作、审查、修订并发布1000–3000字中文网络短篇。适用于从选题开始创作、把已有设定或大纲扩写为完整短篇、诊断并修订现有正文，以及让另一个Agent无需旧对话即可从项目状态继续工作。
---

# Loop短篇小说创作

把Loop作为反馈方法，不强制故事包含时间循环、反转或平台公式。提高发布前的点击、完读和情绪传播潜力，但不承诺实际流量或收益。

## 明确三层责任

- 让Python只验证文件、指纹、引用、版本、批准、状态、预算和发布包；不得把文学分数称为机器证明。
- 让写作与审稿Agent依照SOP判断因果、承诺、人物、情绪和语言；把结论标记为`agent_judgment`。
- 让宿主负责调度、隔离实例和人工确认。Skill不绑定工作流引擎；任何宿主都从`state.json`继续。

开始前按需要读取：

- 创建规格和架构时读取[写作SOP](references/loop-craft.md)与[产物契约](references/contracts.md)。
- 派发Agent时读取[编排契约](references/orchestration.md)。
- 审稿、爬坡或终校时读取[证据与质量规则](references/review-rubric.md)；内容审稿和内容锁前另读取[文学门契约](references/literary-gates.md)。

## 初始化和进入项目

使用作者指定的目录；未指定时使用`stories/<short-slug>/`。从本文件位置相对定位脚本。

```text
python <skill-dir>/scripts/loop_project.py init <project> --execution-mode multi_agent --entry-mode new_idea
```

无隔离子Agent能力时使用`single_agent_fallback`。面对已有正文、设定或大纲，使用`--entry-mode existing_material`，先在受管项目外保存原稿，推断临时规格和架构并取得两次批准，再用`record-draft`导入；不得直接覆盖`drafts/`，也不得为已有素材伪造三份候选。

始终先读取`state.json`。它是便于Agent继续工作的缓存；`ledger.jsonl`是追加式事实源。若二者失配，运行：

```text
python <skill-dir>/scripts/loop_project.py status <project> --repair-cache
```

## 1. 选题和规格批准

按选题SOP生成三个独立候选，由协调器比较，作者选择一个。把三份候选、逐项比较证据和作者选择写入`concepts.json`，再把选定结果写入`story_spec.json`；不得混合未经作者批准的候选，规格中的核心阅读承诺必须与入选候选完全一致。

```text
python <skill-dir>/scripts/loop_project.py validate concepts <project>
python <skill-dir>/scripts/loop_project.py validate spec <project>
python <skill-dir>/scripts/loop_project.py approve spec <project>
```

规格批准后锁定题材、主题、阅读承诺、主角、中心冲突、目标情绪和约束。改变任何一项都必须重新批准。

## 2. 架构批准

把阅读承诺、2–4条故事Loop、人物Loop、4–8个场景和连续性事实统一写入`architecture.json`。为核心兑现和每条故事Loop完成最强替代解释测试。

```text
python <skill-dir>/scripts/loop_project.py validate architecture <project>
python <skill-dir>/scripts/loop_project.py approve architecture <project>
```

两次批准完成前不得写正文。

需要跨Agent接手时只读取机器快照，并从代码生成骨架或审稿模板：

```text
python <skill-dir>/scripts/loop_project.py next <project> --machine
python <skill-dir>/scripts/loop_project.py schema <artifact>
python <skill-dir>/scripts/loop_project.py scaffold architecture <project>
python <skill-dir>/scripts/loop_project.py prepare-review content <project> <role> --instance-id <id> --run-id <id>
python <skill-dir>/scripts/loop_project.py prepare-review copyedit <project> <role> --instance-id <id> --run-id <id>
python <skill-dir>/scripts/loop_project.py prepare-revision <project> <candidate> --claim-id <id> --output <impact.json>
python <skill-dir>/scripts/loop_project.py prepare-exceptions <project>
```

`prepare-review`由代码预填当前路径、指纹、输入范围、固定测试ID、枚举边界和全文覆盖；Agent只填写评分、测试判断、`citation_id`、诊断、动作、信心与风险。不得粘贴或复制正文引文；每版正文的`drafts/vN.text.json`是唯一证据目录，导入时由内核在内存中展开ID并核验，原始Agent文件保持不变。冷读模板还会写入同目录不可变`review-input-cold-reader-N.json`：三个困惑点ID、排名和`issue_scan`分类规则均由代码预留；冷读报告必须提交该文件名和哈希，不能自造ID或依赖导入器隐藏规则。

修订接手只使用`next --machine`列出的`eligible_claim_ids`。完成候选全文后运行`prepare-revision`，让代码生成来源/候选指纹、修订种类、层级、目标、保护项和精确影响清单。`meaning_sensitive`只允许先运行`prepare-exceptions`，填写每条理由与已批准风格约束，再执行`decide accept`；此状态没有`reject`动作。

## 3. 单一Agent完成全文

只让一个正文Agent返回一篇带一级标题的1000–3000字完整稿。禁止多人分场拼接、协调器补写连接段或用投票选择段落。

把候选稿保存在受管项目外，再导入不可变版本：

```text
python <skill-dir>/scripts/loop_project.py record-draft <project> <candidate.md> --author-instance-id <instance-id> --author-run-id <run-id>
```

修订稿必须额外提交能精确重建候选稿的影响清单：

```text
python <skill-dir>/scripts/loop_project.py record-draft <project> <candidate.md> --author-instance-id <instance-id> --author-run-id <run-id> --impact <impact.json>
```

## 4. 内容质量Loop

让因果、转化、人物、文字四个角色独立审查当前完整稿。角色只返回自己的证据报告，不修改正文，不读其他角色报告。协调器不得填写或改写角色分数。

四份角色报告完成后，让一个全新文学审计实例按`literary-gates.json`重建时间因果、核对架构漂移、测试最强替代解释并逐claim检查证据绑定和安全机会；再让2–3个全新冷读实例各自只读取正文，分别返回`cold-reader-N.json`。实例隔离和原始文件要求见文学门契约。

```text
python <skill-dir>/scripts/loop_project.py record-review content <project> <review-directory>
```

每条判断必须提交当前`drafts/vN.text.json`中的稳定`citation_id`、反例、诊断和最小动作；每段另提交一个`coverage_anchor_id`。内核在内存中展开完整原句和位置并核验，不把引文复制回原始Agent报告。5分需要两个不同位置的支持句ID，不能用同一ID和占位文字支撑多个维度。40分只是合格，42分只是里程碑；存在安全机会和预算时自动冲44。优化候选必须由全新实例盲比获胜、目标维度提高且关键维度不下降，否则恢复最佳稿。修复最多三轮，优化最多两轮。

逆时间因果使`causal_logic`最高3分；同等强替代解释使`causal_logic`或`promise_payoff`最高3分；未批准关键漂移或任一冷读者明确报告因果断裂/需要回读时，必须进入`structure`修复，不能建立内容锁。错绑证据使对应claim和评分无效，空动作不能成为安全机会。

按`state.json`的`next_revision_kind`、`next_layer`和`target_dimension`执行唯一层级修订。结构变化先修改并重新批准架构。

## 5. 语句通顺性Loop

内容质量停止爬坡后自动建立`copyedit/lock.json`。锁定身份、数字、时间、连续性、Loop结论、决定性证据、人物关键选择、结尾含义和段落顺序。

让`syntax`、`coherence`、`readaloud`三个新实例独立阅读全文，再让独立`adjudicator`裁决问题；只让一个`copyeditor`修改完整稿。

```text
python <skill-dir>/scripts/loop_project.py record-review copyedit <project> <review-directory>
```

终校同样自动执行40→42→44爬坡，最多两轮。影响清单必须列出全部精确替换，每条替换绑定当前裁决中的有效问题ID；脚本会重建候选并限制修改比例为10%。内容锁保存内容审稿的语义证据完整句锚点与受保护字面值，候选导入、复验和发布前都会实际比对。任一内容锁失败、目标维度未提高、通顺性维度下降或盲比不胜都恢复最佳终校稿。

多Agent独立性必须由宿主提供不同`instance_id`、`run_id`和`host_verified`证明；候选复验和盲比的实例ID、运行ID必须分别未在作者或历史审稿中出现，不能只换其中一个。降级模式允许复用实例但必须更换运行ID，即使达到44分也进入`copyedit_approval_required`：

```text
python <skill-dir>/scripts/loop_project.py decide <project> approve-fallback
```

## 6. 发布

只有`publication_ready`可发布。准备包含三个互异标题、推荐标题、一句话钩子和简介的元数据JSON：

```text
python <skill-dir>/scripts/loop_project.py release <project> <metadata.json>
```

发布生成`final.md`和`release/package.json`。分数明确记录为Agent判断；确定性校验单独记录。

## 不得绕过的保护

- 不得修改历史稿、审稿报告或`ledger.jsonl`。
- 不得用非空字符串、布尔声明或高总分掩盖缺失证据。
- 不得把作者预设答案当作正文已经证明的结论。
- 不得让润色改变结构、身份、数字、决定性证据或结尾含义。
- 不得在预算耗尽时降低门槛或伪报完成。
