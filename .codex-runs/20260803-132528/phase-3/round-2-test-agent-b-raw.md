# portability-adversarial 第2轮复验原始报告

实例标识：`/root/phase3_portability_retest`

总体结论：**FAIL**。仓库未修改，临时目录执行。

## PASS

- 官方DX入口、八类Draft 2020-12 Schema、严格根/嵌套对象与根extensions。
- 根未知字段精确指针、历史Schema、legacy YAML。
- Windows中文空格路径、WSL Ubuntu-New真实中文空格路径与next。
- 中断残留恢复、重复draft/review、state缓存修复、稳定句子索引。
- 所有诊断含五字段。

## 唯一FAIL

以下错误虽被拒绝，`json_pointer`均为空：

```text
/premise/rogue
/premise/reader_promise
/continuity/0/category
/scenes/0/rogue
/claims/0/citation_id
```

未知citation诊断为通用`VALIDATION_ERROR`且pointer为空，无法让新Agent精确修正。故整体FAIL。

## NOT_TESTED

- 原生Linux/macOS；任意字节位置强杀进程；StorySpec之外所有历史Schema迁移。
