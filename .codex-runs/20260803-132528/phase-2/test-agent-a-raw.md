# 阶段二只读负例测试报告 A

实例标识：`/root/phase2_negative_tester`

## 结论

**PASS**

- 产品FAIL：0
- NOT_TESTED：0
- 仓库修改：无
- 测试数据均位于系统临时目录并清理
- 未读取其他Agent报告

## 总入口

`python scripts\test_literary_gates.py`，exit 0：

```json
{"ok": true, "literary_gates": "passed", "negative_cases": 7, "normal_controls": 5, "sop_contracts": 6}
```

## 1. 逆时间因果

- 4分拒绝：`causal_logic must be at most 3 when timeline has reverse or unresolved causality`
- 3分时结构有效但文学门失败，blocker=`P2-TIMELINE`
- 状态：`revision_required`，route/next_layer=`structure`，未生成内容锁
- 判定：PASS

## 2. 撕开袋装物后拧回盖子

- `object_state=critical_drift`
- gate有效但`gate_passed=false`，blocker=`LIT-DRIFT-object_state/P2-DRIFT`
- 即使总分45仍进入`revision_required/structure`且没有内容锁
- 判定：PASS

## 3. 关键选择顺序漂移

- `choice_order=critical_drift`
- blocker=`LIT-DRIFT-choice_order/P2-DRIFT`
- 总分45仍进入`revision_required/structure`且没有内容锁
- 判定：PASS

## 4. 未解释巧合/同等替代解释

- `promise_payoff=4`拒绝，必须最高3；3分时blocker=`P2-ALT`
- `causal_logic=4`拒绝，必须最高3；3分时blocker=`P2-ALT`
- causal分支进入`revision_required/structure`且无锁
- promise分支安全`stopped`、route=`premise`且无锁
- 判定：PASS

## 5. 引文与诊断错绑

- `diagnosis_supported=false`使validate失败：`quote does not support its diagnosis`
- record失败并保持`content_reviewing`，未变更状态、未建锁
- 判定：PASS

## 6. 空动作安全机会

- `无需修改，保持当前完整句不变即可`被拒绝
- 错误包括`minimal_action is a no-op`和`must specify an executable minimal revision`
- 状态保持`content_reviewing`，未建锁
- 判定：PASS

## 7. 冷读因果断裂

- `kind=causal_break, blocking=true, lock_recommendation=block`
- blocker=`P2-COLD/cold_reader_first_read_blocker`
- 总分45仍进入`revision_required/structure`，未建锁
- 判定：PASS

## 8. 冷读需要回读

- 报告明确首次阅读必须回读并标记blocking/block
- blocker=`P2-COLD/cold_reader_first_read_blocker`
- 总分45仍进入`revision_required/structure`，未建锁
- 判定：PASS

## SOP契约

`validate_sop_contracts()`返回`ok=true, sop_version=1`。PASS。
