# 阶段一只读功能测试报告

实例标识：`/root/phase1_test_functional`

## 环境

- 被测目录：`C:\Users\18821\Documents\loop-short-story`
- Python：`3.12.10`
- Git HEAD：`4ddb7633d91b4e505a7a5351bd740820bb940e15`
- 执行模式：`multi_agent`，另测 `single_agent_fallback`
- 测试项目：系统 `TemporaryDirectory`
- 仓库修改：无；所有测试使用 `python -B`，未执行仓库写入命令
- `.codex-runs`：仅读取指定 `phase-1/requirements.md`

## 结果摘要

- PASS：全部下列验收项
- FAIL：0
- NOT_TESTED：0
- 产品阻断项：无
- 结论：阶段一功能验收通过

## 命令与直接证据

### 官方入口

```powershell
python -B -X utf8 scripts/self_test.py
```

Exit code：`0`

```json
{"ok": true, "self_test": "passed", "schema_version": 3}
```

```powershell
python -B -X utf8 scripts/test_quality_routing.py
```

Exit code：`0`

```json
{"ok": true, "quality_routing": "passed", "schema_version": 3}
```

```powershell
python -B -X utf8 scripts/test_opportunity_contract.py
```

Exit code：`0`

```json
{"ok": true, "opportunity_contract": "passed", "schema_version": 3, "claim_contract_version": 2}
```

### 质量路由

独立临时项目直接证据：

| 场景 | 直接证据 | 结果 |
| --- | --- | --- |
| 43分、有预算、有安全机会 | `best_score=43`、`optimization_count=0`、`stage=revision_required` | PASS |
| 44分停止 | `stage=copyedit_reviewing`、`quality_stop_reason=stretch_target_reached` | PASS |
| 无安全机会停止 | `quality_stop_reason=no_safe_optimization_opportunity` | PASS |
| 候选失败后换机会 | 首机会进入失败集合，第二机会不同 | PASS |
| 人工接受取舍后继续 | `human_decision_required → revision_required` | PASS |
| 人工拒绝后重新评估 | 恢复最佳稿并调度下一机会 | PASS |
| 预算耗尽停止 | `optimization_count=2`、`optimization_budget_exhausted` | PASS |

### 机会契约

- 合规机会通过。
- 中英文空动作、supports携带缺陷/改写、低信心安全、中风险安全、错误预期增益、未绑定引文、缺契约版本均拒绝。
- 结果：PASS。

### 证据完整性

```json
{
  "byte_identical":{"causality":true,"character":true,"conversion":true,"prose":true},
  "ledger_manifest_event_count":1,
  "validate_before":true,
  "tamper_ok":false,
  "validate_after_restore":true
}
```

结果：PASS。

### T06–T10

- T06：错误引文、浅证据、协调器语义映射均拒绝；合规内容包导入并保持原字节。PASS。
- T07：合法影响清单通过，隐藏修改和虚构claim ID拒绝。PASS。
- T08：复用终校来源拒绝；合法三审一裁进入发布准备；fallback需要人工门。PASS。
- T09：修改语义锚点拒绝；篡改lock后项目验证失败，恢复后通过。PASS。
- T10：无效元数据拒绝，合法元数据发布成功。PASS。

### N05–N07

- N05：旧实例+旧运行、旧实例+新运行、新实例+旧运行、盲比复用作者实例均拒绝；fallback同实例新运行允许。PASS。
- N06：内容关键维度退步恢复最佳稿并换机会；终校任一维度退步恢复最佳稿。PASS。
- N07：`content_reviewing`、`revision_required`、`human_decision_required`及非法元数据均不能发布。PASS。

### 迁移恢复

删除临时项目`state.json`后运行`status --repair-cache`，stage、current/best draft、best score、optimization count、target、next revision、机会ID、批准和已尝试集合均逐字段恢复。PASS。

## 测试工具失误说明

三次探索性内联测试曾因夹具错误exit 1，均由exit 0修正版覆盖：未捕获预期ProjectError、把CLI摘要当完整state比较、终校退步夹具误选内容锁句。均不计产品FAIL。

## 最终结论

**PASS。** T06–T10、N05–N07和迁移恢复均有实际执行证据，未发现FAIL或NOT_TESTED。
