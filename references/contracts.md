# Schema v3产物契约

## 目录

- [事实源与派生值](#事实源与派生值)
- [项目结构](#项目结构)
- [Concepts](#concepts)
- [StorySpec](#storyspec)
- [Architecture](#architecture)
- [正文版本与影响清单](#正文版本与影响清单)
- [发布元数据](#发布元数据)

## 事实源与派生值

只把作者决策、完整正文、原始审稿证据和版本事件当作事实源：

- `concepts.json`保存三个候选、逐项证据比较和作者唯一选择；已有素材入口可不把它作为批准前置。
- `story_spec.json`保存作者批准的创作边界。
- `architecture.json`保存故事架构、连续性和闭合测试。
- `drafts/vN.md`保存不可变完整稿。
- `reviews/`保存各角色未经协调器改写的报告。
- `ledger.jsonl`保存带哈希链的批准、版本和状态事件。

`state.json`是从账本生成的可恢复缓存。总分、是否合格、Loop验收、修订路由和发布资格均由当前事实派生，不另建可手工修改的聚合事实文件。

审稿角色报告仍属于项目Schema v3。历史`claim_contract_version: 2`仅用于既有不可变审稿；新任务使用`claim_contract_version: 3`，以稳定`citation_id`引用`drafts/vN.text.json`，不再重复保存`exact_quote`与位置。内核只在内存中无损展开引用。旧claim形状不可由协调器补字段，必须退回原审稿Agent按[证据与质量规则](review-rubric.md)重新生成。

## 项目结构

```text
<project>/
├── concepts.json
├── story_spec.json
├── architecture.json
├── ledger.jsonl
├── state.json
├── drafts/
│   ├── vN.md
│   └── vN.text.json
├── reviews/
│   └── <phase>-rN-vN/
│       ├── <role>.json
│       ├── literary-gates.json  # 仅内容审稿
│       ├── cold-reader-N.json   # 仅内容审稿，连续2–3份
│       ├── review-input-cold-reader-N.json # 冷读任务契约
│       ├── adjudication.json     # 仅终校
│       └── comparison.json       # 仅优化候选
├── copyedit/
│   ├── lock.json
│   └── exceptions.json
├── release/
│   └── package.json
└── final.md
```

内容review bundle把四份角色原始报告、`literary-gates.json`、2–3份`cold-reader-N.json`和对应`review-input-cold-reader-N.json`作为同一不可变证据集合导入。每份冷读任务契约公开该角色预留的三个困惑点ID、排名、正文指纹和`issue_scan`分类规则；报告通过契约文件名与内容哈希绑定，导入器不得执行其他未公开的引用规则。manifest必须列出每个文件的哈希、字节数、Schema版本和provenance；缺失、增删或历史修改任一文件都会使项目验证失败。所有JSON读取兼容UTF-8和UTF-8 BOM，系统写出的JSON始终为无BOM UTF-8；manifest仍哈希原始字节。文学门的精确字段和失败路由见[内容锁前文学门](literary-gates.md)。

## 机器契约与扩展

用`schema <artifact>`读取Draft 2020-12 JSON Schema；`$id`包含`/v3/`。canonical对象关闭`additionalProperties`，宿主追踪字段只能写入根级`extensions`对象，不能混入语义字段。`next <project> --machine`返回当前阶段、允许动作、输入指纹、输出位置、Schema和分别禁止复用的实例ID/运行ID。

`revision_required`与`copyedit_revision_required`的机器快照必须同时给出修订种类、层级、目标维度、来源指纹、eligible claim的citation及展开证据、候选与impact输出路径和保护项。Agent完成候选后用`prepare-revision`确定性生成可导入impact。`meaning_sensitive`机器快照只发布`prepare-exceptions`与`decide accept`，并给出`copyedit/exceptions.json`路径、Schema、待批准claim和合法风格约束。

每次`record-draft`同时建立`drafts/vN.text.json`。稳定段落/句子ID由原文内容指纹和重复序号派生；新审稿报告只保存`citation_id`，内核核验索引指纹并在内存中展开完整句与位置。索引、历史稿、原始审稿和manifest均不可覆盖。重复导入相同来源返回`idempotent: true`且不追加账本；复制或manifest完成后中断，可在字节完全一致时恢复。

## Concepts

新选题入口使用`concepts.json`，已有正文、设定或大纲使用`init --entry-mode existing_material`并从规格开始。三个候选必须保留各自来源，不得在比较时混写：

```json
{
  "schema_version": 3,
  "candidates": [
    {
      "id": "C1",
      "opening_image": "开篇可见画面",
      "protagonist_pressure": "主角即时压力",
      "central_choice": "中心选择",
      "reader_promise": "核心阅读承诺",
      "expected_payoff": "预期高潮兑现",
      "feasibility": "1000–3000字完成路径",
      "risks": ["具体风险"],
      "reviewer": {
        "instance_id": "宿主实例ID",
        "run_id": "本次运行ID",
        "independence": "host_verified"
      }
    }
  ],
  "comparison": {
    "criteria": [
      "hook_clarity", "differentiation", "emotional_pressure",
      "visual_specificity", "short_form_feasibility"
    ],
    "scores": {
      "C1": {
        "hook_clarity": {"score": 5, "evidence_quote": "候选卡原句"}
      }
    },
    "recommendation": "C1",
    "rationale": "比较结论"
  },
  "selection": {
    "selected_id": "C1",
    "selected_by": "author",
    "rationale": "作者选择理由"
  }
}
```

固定五项比较均为1–5分，每项必须精确引用对应候选卡原句。`multi_agent`要求三个不同实例、三个不同运行和`host_verified`；降级模式要求三个不同运行和`self_declared`。StorySpec的`reader_promise`必须与作者选中候选完全一致，规格批准事件同时锁定`concepts.json`指纹。

## StorySpec

`story_spec.json`使用UTF-8 JSON。旧`story_spec.yaml`必须显式迁移并重新批准，内核不得根据扩展名或内容静默猜测：

```json
{
  "schema_version": 3,
  "premise": {
    "genre": "题材",
    "audience": "目标读者",
    "theme": "一句可争论的主题命题",
    "reader_promise": "全文唯一的核心阅读承诺",
    "central_conflict": "迫使主角付出代价的中心冲突",
    "target_emotion": "希望结尾留下的主导情绪",
    "ending_strategy": "揭示、选择、重估、反讽、释放或开放余韵"
  },
  "protagonist": {
    "identity": "主角具体身份",
    "desire": "外部或内部欲望",
    "flaw": "在压力下反复制造代价的惯性"
  },
  "constraints": {
    "forbidden_tropes": ["至少一项"],
    "style_constraints": [],
    "credibility_constraints": []
  },
  "quality_policy": {
    "qualification_floor": 40,
    "quality_target": 42,
    "stretch_target": 44,
    "max_repair_rounds": 3,
    "max_optimization_rounds": 2,
    "max_copyedit_rounds": 2
  }
}
```

不得填写“待定”“以后再说”或互相矛盾的承诺。批准后修改任何字段都会使后续批准过期。

## Architecture

把旧版`LoopMap`、`BeatSheet`和连续性台账合并为单一事实源：

```json
{
  "schema_version": 3,
  "promise": {
    "hook": "开篇具体承诺",
    "proof": {"scene": "S2", "content": "早期证明"},
    "payoff": {"scene": "S4", "content": "决定性兑现"},
    "overdelivery": {"scene": "S5", "content": "超额价值"},
    "forbidden_drift": ["会背叛承诺的发展"],
    "decisive_test": {
      "required_conclusion": "读者必须能成立的最小结论",
      "strongest_alternative": "同一证据最强的其他解释",
      "decisive_support": "排除替代解释的行动、事实或后果",
      "support_scene": "S4",
      "remaining_uncertainty": "允许开放保留的部分"
    }
  },
  "loops": [
    {
      "id": "L1",
      "question": "问题或期待",
      "progression": [
        {
          "scene": "S2",
          "evidence_or_pressure": "本次重访的新证据或压力",
          "resulting_action": "新增信息触发的行动",
          "cost": "行动造成的代价",
          "knowledge_delta": "本次认知增量"
        }
      ],
      "resolution": "回答、重估或兑现",
      "setup_scene": "S1",
      "payoff_scene": "S4",
      "decisive_test": {}
    }
  ],
  "character": {
    "inertia_choice": "缺陷驱动的惯性选择",
    "inertia_scene": "S2",
    "cost_escalation": [
      {"scene": "S2", "choice": "惯性选择", "cost": "本次可见代价"}
    ],
    "climax_alternatives": ["真实方案一", "真实方案二"],
    "decisive_choice": "造成结局的关键选择",
    "decisive_choice_scene": "S4",
    "counterfactual_result": "删除关键选择后的不同结果",
    "settlement": "情绪结算",
    "emotional_evidence_scene": "S5"
  },
  "continuity": [
    {
      "id": "K1",
      "category": "time",
      "subject": "被跟踪事实",
      "states": [
        {"scene": "S1", "value": "当前值", "reason": "变化原因"}
      ]
    }
  ],
  "scenes": [
    {
      "id": "S1",
      "phases": ["hook"],
      "pre_state": {"knowledge": "入场认知", "relationship": "入场关系", "risk": "入场风险"},
      "goal": "人物本场目标",
      "obstacle": "阻碍",
      "alternative_actions": ["至少一个真实替代行动"],
      "choice": "有真实替代方案的选择",
      "choice_basis": "该选择来自哪些已知信息、欲望、缺陷或前场后果",
      "counterfactual_without_choice": "删除选择后因果链如何断裂",
      "consequence": "不可逆后果",
      "promise_action": "承诺、施压、兑现或余味",
      "loop_ids": ["L1"],
      "continuity_refs": ["K1"],
      "state_delta": {"knowledge": "变化", "relationship": "", "risk": ""},
      "next_pull": "下一场为何必要",
      "target_share": 0.15
    }
  ]
}
```

硬约束：

- 使用2–4条Loop、4–8个场景和1–12条连续性事实。
- 五阶段顺序为`hook → pressure → escalation → decisive_payoff → aftertaste`；可以合并相邻阶段，不得倒退。
- 每条Loop先铺设后兑现，并在自己的铺设场和兑现场被引用。
- 每条Loop用`progression`逐次记录证据/压力→行动→代价→认知增量；每次重访的场景唯一、按顺序推进，并在场景中引用该Loop。
- 每场至少改变知识、关系或风险之一；除最后一场外必须说明`next_pull`。
- 每场必须记录入场的知识、关系和风险、至少一个替代行动、选择依据及删除选择后的反事实。
- 人物Loop必须记录惯性位置、逐场代价、至少两个高潮方案、关键选择位置、反事实结果和情绪证据位置。
- 连续性类别只使用`time`、`count`、`location`、`identity`、`relationship`、`object`、`rule`、`knowledge`。
- 决定性支持不得晚于所声称的兑现位置。
- 所有`target_share`合计在1.0上下0.02以内。

## 正文版本与影响清单

正文第一行必须是Markdown一级标题，正文去除空白后为1000–3000字，精确重复句占比不超过15%。

每个完整版本只能由一个Agent实例完成。账本记录实例ID、运行ID、来源稿、正文指纹、修订种类和唯一层级。历史版本永不覆盖。

初稿不提交影响清单。修订稿必须提交：

```json
{
  "schema_version": 3,
  "kind": "repair",
  "layer": "structure",
  "target_dimension": null,
  "source": "v0.md",
  "source_fingerprint": "sha256",
  "candidate_fingerprint": "sha256",
  "resolved_claim_ids": ["C001"],
  "changes": [
    {
      "before": "原文中唯一出现的完整片段",
      "after": "替换后的完整片段",
      "claim_ids": ["C001"]
    }
  ],
  "protected_invariants": {
    "identity": true,
    "timeline": true,
    "continuity": true,
    "loop_conclusions": true,
    "decisive_evidence": true,
    "character_choice": true,
    "ending_meaning": true,
    "paragraph_order": true
  }
}
```

`resolved_claim_ids`必须来自当前基线审稿：修复只可引用本层失败项，优化只可引用被调度的安全机会，终校只可引用裁决确认的问题或获准的可选提升。每条`changes`用`claim_ids`绑定至少一个问题，替换前文本必须与对应证据完整句重叠；所有声明解决的问题都必须被至少一次修改使用。

`changes`必须按顺序精确重建候选全文，防止Agent只声明局部修改却暗改其他段落。终校必须使用`kind: copyedit`、`layer: prose`，修改比例不超过10%，保留段落数、句子数和全部阿拉伯数字表达。

进入终校时，`copyedit/lock.json`除规格/架构摘要外，还保存内容审稿中支撑因果、承诺、人物和结尾的完整句锚点，以及从身份、连续性、决定性证据和关键选择中提取、确实出现于正文的受保护字面值。终校候选和发布前最终稿都必须保持锚点原位置原句及字面值出现次数；修改它们必须停止自动流程，不能靠`protected_invariants: true`声明放行。

## 发布元数据

发布前提交：

```json
{
  "titles": ["标题一", "标题二", "标题三"],
  "recommended_title": "标题一",
  "hook": "一句话钩子",
  "synopsis": "发布简介"
}
```

标题必须互异，推荐标题必须来自标题数组。脚本把主题、正文指纹、内容质量、通顺性质量、停止原因和确定性校验结果加入`release/package.json`。语义分数必须标明`source: agent_judgment`。

可发布性下限：每个标题2–30个非空白字符；一句话钩子为单行10–80个非空白字符；简介为20–300个非空白字符。该下限只拦截占位文本，不把文案吸引力宣称为机器证明。
