# portability-adversarial 首轮原始报告

实例标识：`/root/phase3_portability`

总体结论：**FAIL**。仓库未修改；Windows与WSL测试均在临时目录。

## PASS

- 官方Agent DX入口、七类版本化Schema、严格additionalProperties和根extensions。
- 非法枚举、漏字段、嵌套extensions、Schema v2、legacy YAML、未知citation均拒绝。
- 根extensions合法。
- Windows中文空格路径与PowerShell子进程。
- WSL Ubuntu-New真实运行：Schema、POSIX中文空格路径init、不存在路径五字段诊断。
- 中断恢复、重复draft/review导入。
- 所有诊断对象含code/json_pointer/expected/actual/hint。

## 唯一FAIL：未知根字段误诊

输入`schema_version: 3`并添加根字段`unexpected_host_trace`，虽然命令exit 1，但实际诊断为：

```json
{
  "code": "SCHEMA_VERSION_UNSUPPORTED",
  "json_pointer": "/schema_version",
  "expected": 3,
  "actual": "StorySpec must contain exactly [...] plus optional extensions"
}
```

真实错误应为`SCHEMA_SHAPE_INVALID`并指向`/unexpected_host_trace`。当前诊断会误导用户重复进行无效版本迁移。因此总体FAIL，NOT_TESTED为0。
