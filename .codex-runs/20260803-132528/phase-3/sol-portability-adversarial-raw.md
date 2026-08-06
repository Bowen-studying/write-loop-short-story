# 阶段三 portability-adversarial 独立只读测试报告

- 实例标识：`/root/phase3_sol_portability`
- 平台：Windows `win32` / PowerShell / Python 3.12
- 结论：**PASS**
- 仓库修改：无；生成物均位于系统临时目录，并禁用 Python bytecode 写入
- 问题严重性：未发现阻断、重大或一般问题

## 命令与证据

- `python scripts\test_agent_dx.py`：PASS，输出 `agent_dx: passed`，覆盖 `revision_required`、`human_decision_required`、`copyedit_reviewing`。
- `python scripts\loop_project.py schema story-spec`：发布 Draft 2020-12 `/v3/` Schema；canonical 对象严格，只有根级 `extensions` 可扩展。
- 公开 CLI 对抗校验：非法枚举、漏字段、嵌套/根级附加字段、非对象 `extensions` 均返回精确的五字段诊断；合法根级 `extensions` 对象通过。
- 中文空格和 Windows PowerShell 路径：`next --machine`、`prepare-review`、指纹和幂等重复准备均通过。
- POSIX 路径诊断：Windows 上返回结构化 `PROJECT_ERROR`，根 JSON Pointer 为合法空字符串。
- 中断恢复与重复导入：预复制 1/7 或完整 7/7 review JSON 均能补建 manifest；重复导入账本增量为 0；冲突字节 fail closed。
- 历史格式：`schema_version: 2` 与仅有 `story_spec.yaml` 的项目均 fail closed，并给出迁移说明。

## 完整输出

阶段三 portability-adversarial 独立只读测试报告

- 实例标识：`/root/phase3_sol_portability`
- 平台：Windows `win32` / PowerShell / Python 3.12
- 结论：**PASS**
- 仓库修改：无；生成物均位于系统临时目录，并禁用 Python bytecode 写入
- 问题严重性：未发现阻断、重大或一般问题

命令与证据：

- `python scripts\test_agent_dx.py`
  - PASS，输出：`agent_dx: passed`
  - `schema_version: 3`
  - `reference_claim_contract_version: 3`
  - 覆盖 `revision_required`、`human_decision_required`、`copyedit_reviewing`

- `python scripts\loop_project.py schema story-spec`
  - `$id`：`https://schemas.local/loop-short-story/v3/story-spec.schema.json`
  - Draft 2020-12
  - 5 个 canonical 对象全部 `additionalProperties: false`
  - 仅根级 `extensions` 为 `additionalProperties: true`

- 公开 CLI 对抗校验：非法枚举、漏字段、嵌套及根级附加字段、非对象 extensions 和合法根级 extensions 对象均按预期处理；每个失败诊断精确包含 `code`、`json_pointer`、`expected`、`actual`、`hint`。

- 中文、空格及 Windows PowerShell 路径：`next --machine`、`prepare-review` 指纹及同一 provenance/output 的幂等准备均通过。

- POSIX 路径诊断：Windows 上返回 `PROJECT_ERROR` 和精确五字段诊断；根 JSON Pointer 为合法空字符串 `""`。

- 中断恢复与重复导入：部分复制 1/7、完整复制 7/7 review JSON 均补建 manifest；重复导入账本增量为 0；冲突字节时 fail closed。

- 历史格式：`schema_version: 2` 返回 `/schema_version` 和 `SCHEMA_VERSION_UNSUPPORTED`；仅存在旧 `story_spec.yaml` 时验证失败并要求迁移至 `story_spec.json` 后重新批准。
