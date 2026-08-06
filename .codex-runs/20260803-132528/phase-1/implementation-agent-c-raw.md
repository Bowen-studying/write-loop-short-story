# opportunity-contract 原始回传

实例标识：`/root/opportunity_contract`

> 阶段一实现Agent C（opportunity-contract）已完成并通过测试。
>
> 修改：`model.py`、`evidence.py`、`self_test.py`、`test_quality_routing.py`、新增`test_opportunity_contract.py`，并更新`review-rubric.md`、`contracts.md`、`orchestration.md`。
>
> 项目Schema保持v3，角色报告新增`claim_contract_version: 2`；claim将旧`action`演进为`minimal_action`，新增`gap_to_five`和`expected_gain`，`exact_quote`作为当前稿证据。
>
> 4分机会必须有具体距5分差距、预期增益1分、绑定当前引文的真实最小修改，以及合法信心和低回归风险。安全标志必须与opportunity、中高信心、低风险完全一致。中英文空动作、supports携带实质缺陷或改写要求、风险/信心/预期增益矛盾均拒绝。
>
> `test_opportunity_contract.py`、`test_quality_routing.py`、`self_test.py`、compileall与diff check均通过。
>
> 兼容性：旧角色报告不兼容claim契约v2；协调器不得迁移、推断或补写，必须退回原审稿Agent重新生成。
