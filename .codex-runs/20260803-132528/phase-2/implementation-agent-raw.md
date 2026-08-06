# literary-gates 原始回传

实例标识：`/root/literary_gates`

> 阶段二实现完成，无阻断、无Git操作。
>
> 新增内容锁前聚合门`literary-gates.json`，强制同一内容审稿包包含2–3份连续编号的`cold-reader-N.json`。六项SOP都具有trigger、inputs、steps、evidence_required、pass_condition、failure_action、allowed_exceptions。
>
> 已实现正文、StorySpec、Architecture指纹，完整句位置与架构JSON Pointer源值验证；逆因果限制causal_logic最高3分；同等强替代解释限制causal_logic或promise_payoff最高3分；未批准关键漂移、冷读因果断裂或需回读阻止内容锁；claim逐条覆盖与安全机会一致性；冷读只允许input_scope=[draft]并验证全新provenance。所有新增原始文件纳入manifest和历史篡改验证。
>
> 修改SKILL.md、五个既有references并新增literary-gates.md；新增literary_gates.py和test_literary_gates.py；修改model/evidence/integrity/workflow/self_test/test_quality_routing。
>
> 全量测试：quick_validate、self_test、opportunity_contract、quality_routing、literary_gates全部通过。文学门测试覆盖7个负例、5个正常对照、6项SOP契约。
>
> 兼容影响：新内容review必须提供literary-gates与2–3份冷读；旧bundle不能静默升级。项目Schema仍为3，新增literary_gate_contract_version=1及cold_reader_contract_version=1。
>
> Python不能自动证明语义支持、漂移是否实质、替代解释强弱或宿主真实隔离；这些保持agent_judgment，机器只验证结构、来源、证据绑定和隔离声明。
