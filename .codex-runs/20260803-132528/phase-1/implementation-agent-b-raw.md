# quality-routing 原始回传

实例标识：`/root/quality_routing`

> 阶段一 Agent B（quality-routing）已完成，无阻断。
>
> 修改文件：
>
> - `scripts/loop_short_story/model.py`
> - `scripts/loop_short_story/workflow.py`
> - `scripts/test_quality_routing.py`
>
> 状态语义：
>
> - 新增 `target_opportunity_id`：当前修订对应的不可变审稿快照与 claim ID。
> - 新增 `attempted_opportunity_ids`：已经调度过的机会。
> - 新增 `failed_opportunity_ids`：盲比失败、硬门失败或人工拒绝的机会。
> - accept：候选成为最佳稿，然后重新判断44分、预算和剩余机会。
> - reject/硬失败：恢复最佳稿、记录失败机会，然后尝试其他尚未尝试的机会。
> - 内容Loop现在仅有三种正常停止条件：
>   - `stretch_target_reached`
>   - `no_safe_optimization_opportunity` / `no_untried_safe_optimization_opportunity`
>   - `optimization_budget_exhausted`
> - 43分且仍有预算和机会时不会进入终校。
> - 机会ID写入append-only ledger和state cache；同一最佳审稿快照中的机会不会重复调度。
>
> 聚焦测试覆盖：43分继续、accept后继续、reject与硬失败后改选、44/无机会/预算耗尽停止，以及机会状态持久化。
>
> 原始测试结果：self_test、test_quality_routing、compileall、git diff --check、quick_validate全部通过。
>
> 限制：机会身份按“不可变review路径 + claim ID”确定；跨新审稿快照的同类机会可重新出现，但最多两轮优化预算仍提供确定性硬上限。
