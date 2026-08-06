# 阶段三定向补救

范围限于两项已确认阻断：

1. 冷读报告的 `issue_scan` 引用必须由公开、不可变的任务快照约束；
2. 所有 JSON 工件读取必须兼容 UTF-8 与 UTF-8 BOM，同时保留原始字节证据。

预算：最多两轮实现、确定性测试和两名全新 `gpt-5.6-sol/high` 只读验收代理。阶段四继续被阻塞，直到本阶段通过。

验收：新 Agent 仅凭 `next --machine`、Schema、快照和正文生成可导入冷读报告；快照/引用篡改 fail closed；BOM 与无 BOM JSON 语义结果一致且 manifest 哈希原始字节。
