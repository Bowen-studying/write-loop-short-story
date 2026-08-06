# 内容锁前文学门

## 执行边界

内容审稿目录除四份角色报告外，必须包含一份`literary-gates.json`和2–3份`cold-reader-N.json`。聚合审计者可读取当前正文、已批准StorySpec、已批准Architecture和四份内容角色报告；冷读者的`input_scope`必须严格为`["draft"]`，不得读取规划文件、旧报告或其他冷读报告。

Python核验Schema、来源指纹、JSON指针、事件引用、完整句位置、claim覆盖、机会字段一致性和provenance。因果、语义漂移、替代解释强弱及引文是否支持诊断仍是`agent_judgment`。协调器只导入原始报告并执行门禁，不代填或改写结论。

## 时间因果重建

- `trigger`：每次完整内容稿进入审稿，及任何结构修订后。
- `inputs`：仅以当前正文重建事件；不得用后续Architecture答案替正文补因果。
- `steps`：按正文位置列事件；定位关键选择；为每次选择列出当时已知事件和实际依据事件；逐项比较发生顺序。
- `evidence_required`：每个事件和选择的段落、句子、完整原句；事件ID、连续序号、已知事件ID和依据事件ID。
- `pass_condition`：所有选择只由当时已经发生且可知的信息解释，没有未决因果。
- `failure_action`：标记`structure`阻断；任何后发事件被用作先发选择依据时，`causal_logic`最高3分并禁止内容锁。
- `allowed_exceptions`：正文在选择前已经建立且本次选择明确使用的预知规则；仅有作者设想不构成例外。

## 架构漂移检查

- `trigger`：完整正文首次审稿、结构修订或准备内容锁时。
- `inputs`：当前正文、批准指纹仍有效的StorySpec与Architecture。
- `steps`：依次核对数字、时间、身份、关键事件、选择顺序、决定性证据、结尾含义和物件状态；从源文件读取JSON指针和值；比较关系、顺序与因果功能。
- `evidence_required`：`source`、`source_pointer`、精确`source_value`、正文完整句及`semantic_comparison`。
- `pass_condition`：无未批准关键漂移；轻微调整不改变因果、承诺、关键选择或结尾含义。
- `failure_action`：未批准`critical_drift`进入`structure`并禁止内容锁；需要改变架构时重新批准Architecture。
- `allowed_exceptions`：批准产物中可由指纹和JSON指针核验的明确例外；不影响因果的场景压缩、措辞或轻微呈现变化。

不得用关键词同时出现来声称语义一致。比如“袋子”在两处都出现，不能消除“先撕开袋装物、后拧回盖子”的物件状态矛盾。

## 最强替代解释

- `trigger`：核心承诺或任一故事Loop声称闭合时。
- `inputs`：当前正文及Architecture中`promise`和所有`loops`目标。
- `steps`：为`promise`和每个Loop生成最强竞争解释；定位排除或显著削弱它的正文证据；把允许开放的部分与核心结论分开。
- `evidence_required`：目标ID、机制、竞争解释、正文完整句、`excluded`/`weakened`/`equally_plausible`判断和理由。
- `pass_condition`：每个核心目标的竞争解释被排除或显著削弱。
- `failure_action`：`equally_plausible`进入`structure`或`promise`阻断，并使`causal_logic`或`promise_payoff`对应维度最高3分。
- `allowed_exceptions`：Architecture明确允许且不动摇核心结论的开放部分；合理开放结尾不要求排除所有余味解释。

## 证据绑定检查

- `trigger`：四份内容角色报告准备导入时。
- `inputs`：当前正文和四份原始角色报告。
- `steps`：逐claim核对位置与完整句；判断完整句是否语义支持诊断；对`fails`和`opportunity`检查动作是否针对该引文。
- `evidence_required`：每个`claim_id`的原始完整引文、存在性、语义支持、动作适用性、动作绑定和理由。
- `pass_condition`：全部claim按原始报告顺序覆盖，引用真实存在并支持诊断，适用动作绑定该句。
- `failure_action`：错绑使对应claim和评分无效；整份bundle拒绝导入并退回原审稿Agent重答。
- `allowed_exceptions`：`supports`没有修改动作，使用`action_applicable: false`与`action_targets_quote: null`。

## 安全机会检查

- `trigger`：出现4分维度或`safe_to_attempt: true`机会时。
- `inputs`：当前正文和机会claim原始字段。
- `steps`：核对当前证据和`gap_to_five`；确认`minimal_action`会实际修改引文；核对`expected_gain`与`regression_risk`。
- `evidence_required`：`claim_id`、原样保留的实际动作、预期增益、回归风险、预期效果和可执行判断。
- `pass_condition`：动作非空、可执行、绑定当前引文，预期增益为1，风险与claim一致。
- `failure_action`：使机会无效，不得用它推进优化或作为“仍有安全机会”的依据。
- `allowed_exceptions`：确实没有安全机会时`opportunity_checks`为空数组；不能用“无需修改”伪造机会。

## 冷读者检查

- `trigger`：任何内容稿准备建立内容锁时。
- `inputs`：2–3个全新隔离实例各自只读取当前完整正文。
- `steps`：独立重建阅读承诺、关键选择、因果链和最强替代解释；列出前三个首次阅读困惑；扫描数字、空间、物件和对白。
- `evidence_required`：每份报告的当前稿指纹、全新实例/运行provenance、正文完整句、三个排序困惑和四类扫描索引。
- `pass_condition`：全部报告建议`pass`，没有明确`causal_break`或`requires_reread`阻断。
- `failure_action`：任一阻断进入`structure`并禁止生成`copyedit/lock.json`。
- `allowed_exceptions`：方言、省略句、有意节奏重复和开放结尾在主体、含义、因果与关键结论首次阅读仍清楚时可作为非阻断观察。

## 落盘和失败路由

`literary-gates.json`保存五项聚合检查结果、当前稿与批准产物指纹、审计者provenance和原始claim的逐条绑定。`cold-reader-1.json`至`cold-reader-3.json`各自保存独立冷读结果。文件必须与角色报告一起进入不可变review bundle、manifest和账本；历史修改会使`validate project`失败。

合法语义失败不是Schema错误：它作为`P2-TIMELINE`、`P2-DRIFT`、`P2-ALT`或`P2-COLD`阻断进入`revision_required/structure`。来源、引文、字段、provenance或分数上限矛盾属于不可导入错误，必须由产生该语义的原Agent按结构化错误重答。
