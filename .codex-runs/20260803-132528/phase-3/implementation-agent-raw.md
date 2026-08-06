# agent-dx 原始回传

实例标识：`/root/agent_dx`

> 阶段三实现完成，全量回归稳定通过。
>
> 新增轻量`agent_dx.py`，现有workflow/evidence继续负责状态和语义门禁，未引入调度引擎。新报告claim v3使用citation_id，原始Agent报告不重复保存引文，内核仅在内存展开；历史v2保留只读兼容。StorySpec统一为story_spec.json，旧story_spec.yaml fail closed。
>
> 实现版本化Draft 2020-12 JSON Schema、严格additionalProperties与根extensions；新增schema、scaffold architecture、prepare-review content/copyedit、next --machine；预填路径/指纹/input_scope/test_id/coverage/枚举/provenance；每版正文生成不可变vN.text.json；失败结果含code/json_pointer/expected/actual/hint；next输出阶段、角色、输入/输出、Schema、禁止复用provenance和恢复键；draft/prepare/review重复导入幂等，复制或manifest中断可恢复；Windows UTF-8、中文空格路径已验证。
>
> 修改SKILL、AGENT_TEST_GUIDE、四份reference和cli/evidence/integrity/literary_gates/model/schemas/workflow/self_test及相关测试；新增agent_dx.py与test_agent_dx.py。
>
> compileall、self_test、opportunity_contract、quality_routing、literary_gates、agent_dx、quick_validate和diff check全部通过。
>
> 环境限制：已测Windows PowerShell/Python 3.12；未在真实WSL/POSIX执行，仅验证POSIX路径结构化诊断。独立新Agent接手由协调器另行验证。
