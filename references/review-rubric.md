# 证据与质量规则

## 目录

- [三种可信度](#三种可信度)
- [证据报告](#证据报告)
- [内容质量](#内容质量)
- [语句通顺性](#语句通顺性)
- [裁决报告](#裁决报告)
- [盲比报告](#盲比报告)
- [爬坡与回退](#爬坡与回退)

## 三种可信度

不得把不同性质的判断混为“确定性验收”：

| 等级 | 内容 | 谁负责 |
| --- | --- | --- |
| `deterministic` | 文件存在、哈希、字数、引用位置、ID、阶段、预算、精确改动重建 | Python |
| `reproducible_heuristic` | 精确重复率、修改比例、数字表达、段落数量 | Python，允许规则局限 |
| `agent_judgment` | 因果成立、替代解释强弱、情绪冲击、语言自然、结尾余味 | 审稿Agent与裁决者 |

分数只能属于`agent_judgment`。机器可以验证分数是否有证据，不得声称机器证明分数正确。

## 证据报告

每个角色保存一个JSON对象：

```json
{
  "schema_version": 3,
  "claim_contract_version": 3,
  "phase": "content",
  "role": "causality",
  "reviewer": {
    "instance_id": "宿主实例ID",
    "run_id": "本次独立运行ID",
    "independence": "host_verified"
  },
  "draft": "drafts/v0.md",
  "draft_fingerprint": "sha256",
  "text_index": "drafts/v0.text.json",
  "text_index_fingerprint": "sha256",
  "input_scope": ["draft", "architecture.continuity"],
  "coverage": {
    "paragraph_ids": ["p-...-01", "p-...-01", "p-...-01"],
    "sentence_count": 20
  },
  "coverage_anchor_ids": ["s-...-01", "s-...-01", "s-...-01"],
  "scores": {"causal_logic": 4, "information_progression": 5},
  "tests": {"actions_follow_causes": true},
  "claims": [],
  "summary": "本角色结论"
}
```

`input_scope`必须与编排契约完全一致。它是范围声明，不是隔离证明；只有宿主提供的不同实例ID、运行ID和`host_verified`才构成已验证独立性。降级模式使用`self_declared`。`coverage_anchor_ids`必须为每段引用一条完整句ID，机器从不可变文本索引逐条展开核对；它证明报告扫描到了段落，不证明语义判断必然正确。

每条`claims`记录：

```json
{
  "id": "C001",
  "rule_id": "CAUSAL-03",
  "dimension": "causal_logic",
  "test_id": "actions_follow_causes",
  "verdict": "fails",
  "severity": "major",
  "citation_id": "s-...-01",
  "diagnosis": "首次阅读为什么会误解或因果为何不成立",
  "counterexample": "最强替代解释或反事实",
  "minimal_action": "最小修改动作",
  "confidence": "high",
  "layer": "structure",
  "safe_to_attempt": false,
  "regression_risk": "medium",
  "gap_to_five": null,
  "expected_gain": 0
}
```

约束：

- `verdict`只使用`supports`、`fails`、`opportunity`。
- 新角色报告的`claim_contract_version`必须为`3`。历史不可变v2报告仍可复验，但不得作为新任务模板；旧版claim必须由原审稿Agent按当前契约重新生成，协调器不得添加、翻译或推断语义字段。
- `fails`必须是`major`或`blocker`，并使对应维度不高于3。
- `supports`只能是`none`或`minor`。
- `opportunity`必须是`minor`；只有中/高信心、低回归风险的机会才能标为安全。
- `safe_to_attempt`必须与`opportunity + medium/high confidence + low regression_risk`完全一致，不得把高风险或低信心动作伪装成安全机会，也不得把符合条件的机会任意隐藏。
- 引文必须复现所定位的完整句，不能用单字或片段冒充证据；诊断、反例和最小动作各至少8个非空白字符且信息互异。
- `citation_id`就是“当前证据”，必须来自当前稿不可变`text_index`；内核在内存中展开完整句与位置后核验，不把引文写回原始Agent报告。
- 4分维度必须恰有一条`opportunity`。该claim必须填写至少8个非空白字符的`gap_to_five`、把`minimal_action`绑定到`citation_id`展开的当前完整句、将`expected_gain`写为`1`，并填写`confidence`与`regression_risk`。其余claim的`gap_to_five`必须为`null`、`expected_gain`必须为`0`。
- 安全机会的`minimal_action`必须说明对当前引文执行什么实际操作；“保持不变”“无需修改”“不修改”“keep unchanged”“no revision needed”等空动作无效。除拒绝常见空动作外，校验器还要求修改动词以及对该句、引文或引文内原词的明确绑定，因此换一种空泛说法也不能通过。
- `supports`的`diagnosis`不得描述需要回读、歧义、因果断裂等实质缺陷，`minimal_action`不得要求删除、替换、改写、压缩等修改；有缺陷就使用`fails`或`opportunity`，不能一边报正向证据一边要求改稿。
- `fails`必须给出可执行修复动作；`opportunity`的预期增益只能是从4到5的一分。字段互相矛盾时整份角色报告失败，并退回原Agent重答。
- 每个维度至少有一条不被本角色其他维度重复使用的证据句。4分必须同时有支持证据和恰好一条提升机会；5分需有两个不同位置的支持句且不得伪造机会；3分及以下必须有失败证据。
- 每项读者测试必须有相同`test_id`且结论一致的支持或失败证据。
- 开篇相关证据必须位于前20%；承诺兑现、人物能动性和情绪冲击至少有一条后半程证据；结尾余味必须引用末段；信息递进证据必须跨越前后半程。
- 报告摘要至少12个非空白字符。CLI只能证明证据结构、位置与分布达标，语义可信度仍是`agent_judgment`。

## 内容质量

九项各0–5分：

| 角色 | 维度 |
| --- | --- |
| 因果 | 因果逻辑、信息递进 |
| 转化 | 选题差异、开篇转化、承诺兑现 |
| 人物 | 主角能动性、情绪冲击 |
| 文字 | 文字自然度、结尾余味 |

分数定义：

- 5：当前稿有明确正向证据，反例测试未找到安全且具体的提升空间。
- 4：清楚有效，但存在一项可定位、低风险、预计提升1分的动作。
- 3：存在需要回读、替代解释未排除、动机断裂或重复性问题。
- 0–2：中心承诺、因果或可读性发生根本失败。

内容读者测试共十项：

1. 开篇能否让读者说出继续阅读的中心理由？
2. 早期证明是否支持而非装饰核心承诺？
3. 关键行动是否来自目标、阻碍或此前后果？
4. 时间、次数、地点、身份和规则是否与连续性事实一致？
5. 所有故事Loop是否闭合其中心问题？
6. 正文是否排除了最强替代解释？
7. 删除主角关键选择是否会实质改变结局？
8. 高潮是否只使用此前出现或可推断的关键元素？
9. 结尾是否通过后果交付目标情绪？
10. 专业、事实、空间与程序性表达是否可信？

40分硬门：总分至少40、每项至少4、十项测试全真、没有重大失败证据。42只记录为里程碑；44为自动冲刺终点。

分数硬门通过后仍必须通过[内容锁前文学门](literary-gates.md)：

- `literary-gates.json`按当前稿重建事件与关键选择，逐项核对八类漂移，为核心承诺和每条Loop测试最强替代解释，并覆盖四份角色报告的全部claim与安全机会；
- 逆因果要求`causal_logic<=3`；同等强替代解释要求`causal_logic<=3`或`promise_payoff<=3`；高分与失败结论并存属于报告矛盾，拒绝导入；
- 引文错绑使对应claim和评分失效；未经批准的关键漂移作为`structure`阻断；
- 2–3份只读正文的独立冷读报告全部建议通过，且无明确因果断裂或需要回读的问题，才可建立内容锁；
- 方言、省略句、有意重复、开放结尾和不影响因果的轻微架构调整不是自动失败，必须记录具体首次阅读失败方式才可阻断。

## 语句通顺性

九项各0–5分：

| 角色 | 维度 |
| --- | --- |
| `syntax` | 句法完整、搭配语序、精确压缩 |
| `coherence` | 指代清晰、句间逻辑、局部衔接 |
| `readaloud` | 朗读节奏、重复自然、标点与对白流动 |

三份报告必须覆盖正文全部段落和句子。方言、省略句、短促节奏和人物口语不是自动缺陷；只有能说明首次阅读失败方式时才记录问题。

40分硬门：总分至少40、每项至少4、九项测试全真、没有`confirmed_must_fix`、没有新增回归、可选风格建议最多两项。指代、对白归属和局部逻辑必须首次阅读即可理解。

## 裁决报告

终校增加`adjudication.json`：

```json
{
  "schema_version": 3,
  "phase": "copyedit",
  "role": "adjudicator",
  "reviewer": {
    "instance_id": "独立实例",
    "run_id": "独立运行",
    "independence": "host_verified"
  },
  "draft": "drafts/v0.md",
  "draft_fingerprint": "sha256",
  "decisions": [
    {"claim_id": "F001", "disposition": "confirmed_must_fix", "reason": "原文确实需要回读"}
  ],
  "content_lock": {
    "identity": true,
    "timeline": true,
    "continuity": true,
    "loop_conclusions": true,
    "decisive_evidence": true,
    "character_choice": true,
    "ending_meaning": true,
    "paragraph_order": true
  },
  "new_regressions": [],
  "summary": "裁决摘要"
}
```

裁决者必须处理全部claim且不得新增未知claim。`disposition`只使用：

- `confirmed_must_fix`：确认影响理解，必须修复。
- `optional_style`：不影响理解的偏好，最多保留两项。
- `meaning_sensitive`：修改可能改变含义，立即交给作者。
- `rejected`：误判、正向证据或不应修改的有意表达。

裁决者不修改正文、不改角色评分。

## 盲比报告

任何优化或终校候选都提交`comparison.json`：

```json
{
  "schema_version": 3,
  "phase": "content",
  "baseline": {"draft": "v0.md", "fingerprint": "sha256"},
  "candidate": {"draft": "v1.md", "fingerprint": "sha256"},
  "target_dimension": "causal_logic",
  "votes": [
    {
      "role": "causality",
      "instance_id": "new-independent-instance",
      "run_id": "new-independent-run",
      "independence": "host_verified",
      "preference": "candidate",
      "baseline_quote": "基线准确原文",
      "candidate_quote": "候选准确原文",
      "regressions": [],
      "reason": "候选为什么更好"
    }
  ],
  "overall_preference": "candidate"
}
```

隐藏版本标签，使用新的独立实例与运行。每个角色必须同时引用两稿；多Agent模式分别禁止投票`instance_id`或`run_id`与基线审稿、候选审稿、裁决或正文作者的任一旧值重复，不能靠重新配对绕过；降级模式至少要求全新运行ID。多Agent来源必须为`host_verified`。总偏好由票数派生，不得手填与票数冲突的结果。

## 爬坡与回退

内容质量与终校共用：

- `<40`：不合格，定向修复。
- `40–41`：合格，有安全机会和预算时自动优化。
- `42–43`：达到目标，仍自动冲44。
- `≥44`：达到冲刺目标，结束当前阶段。
- 没有安全机会或预算耗尽：保留当前最佳合格稿。

自动接受候选必须同时满足：

1. 目标维度至少提高1分。
2. 候选仍通过40分硬门。
3. 内容优化的开篇转化、因果逻辑、承诺兑现不下降；这些关键分数下降也直接回退，不进入人工覆盖；终校任何维度不下降。
4. 盲比总体偏向候选。
5. 没有内容锁失败或新增更严重问题。

不满足时自动恢复最佳稿；只出现非关键内容维度下降时请求作者取舍。分数不能覆盖失败证据，预算耗尽不能把不合格稿变成合格稿。
