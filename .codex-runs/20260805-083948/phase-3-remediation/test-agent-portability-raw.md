实例 ID：`PORT-P3-20260805-01`

总体结论：**PASS**。未发现阻断级、高、中、低严重性问题。15 个黑盒用例全部通过，另有两组现有回归套件通过。

验收依据来自 `SKILL.md`、必要契约与公开 CLI；全程只读仓库，测试产物仅位于系统临时目录，未使用 `--help`，未读取禁止目录或旧报告。

| 验收项 | 结果 | 关键证据 |
| --- | --- | --- |
| PowerShell 5 风格 BOM+CRLF StorySpec | PASS | 文件前缀 `efbbbf7b0d0a2020`；`validate spec`、`approve spec` 均退出 0 |
| BOM 状态及其他 JSON 读取 | PASS | `status` 可读；`status --repair-cache` 重写后无 BOM |
| BOM 审稿报告与任务快照 | PASS | `record-review content` 退出 0；原始字节完整复制 |
| manifest 原始字节哈希 | PASS | 报告 SHA `1cd13b...5249`、快照 SHA `0244bb...5290`，均与 manifest 完全一致 |
| 系统 JSON 无 BOM | PASS | 新生成 `manifest.json`、修复后的 `state.json` 均无 BOM |
| BOM manifest 中断恢复 | PASS | `record-review`、`validate project` 均退出 0；账本哈希与 BOM manifest 原始 SHA `e526f7...2cc0` 一致 |
| 未知冷读 ID | PASS | 退出 1，未导入；诊断指出 `issue_scan.numbers must reference confusion ids` |
| 重复冷读 ID | PASS | 退出 1，未导入；同时报告预填 ID 不符及 ID 必须唯一 |
| 快照指纹错配 | PASS | `FINGERPRINT_MISMATCH`，未导入 |
| 快照内容错配 | PASS | 公共契约不匹配并报告指纹过期，未导入 |
| 快照角色错配 | PASS | 公共契约不匹配，未导入 |
| 快照正文错配 | PASS | 公共契约不匹配，未导入 |
| 报告正文指纹错配 | PASS | `targets a stale draft snapshot`，未导入 |
| `../outside.json` 路径逃逸 | PASS | 拒绝非已发布任务契约路径，未导入 |
| 快照缺失 | PASS | `REQUIRED_VALUE_MISSING`，未导入 |
| 精确中断恢复与重复审稿导入 | PASS | 首次恢复成功；第二次 `idempotent: true`；账本行数保持 `7 → 7` |
| 冲突中断恢复 | PASS | 退出 1，`PROJECT_ERROR`；未生成 manifest |
| 重复正文导入 | PASS | `idempotent: true`；账本行数保持 `4 → 4` |
| 中文空格路径 | PASS | 所有上述用例均在 `<系统临时目录>\\中文 空格 验收\\...` 下执行 |

代表性命令：

```text
python scripts/loop_project.py validate spec "<临时项目>"
python scripts/loop_project.py status "<临时项目>" --repair-cache
python scripts/loop_project.py record-review content "<临时项目>" "<临时审稿 bundle>"
python scripts/loop_project.py validate project "<临时项目>"
python scripts/loop_project.py record-draft "<临时项目>" "<候选稿>" --author-instance-id "<id>" --author-run-id "<id>"
```

所有拒绝结果均返回非零退出码、`ok: false`，并提供由 `code/json_pointer/expected/actual/hint` 五字段组成的结构化 `diagnostics`。

回归命令及结果：

```text
python scripts/test_agent_dx.py
# agent_dx: passed

python scripts/test_literary_gates.py
# literary_gates: passed; negative_cases=7; normal_controls=5
```

问题严重性：**无已发现问题**。阶段三 portability 补救可验收通过。
