# evidence-integrity 原始回传

实例标识：`/root/evidence_integrity`（Newton）

> 阶段一A已完成，无Git操作。
>
> 修改文件：
>
> - `scripts/loop_short_story/integrity.py`（新增）
> - `scripts/loop_short_story/workflow.py`
> - `scripts/self_test.py`
>
> 已实现：
>
> - 原始Agent JSON按字节复制并校验，拒绝任何语义映射。
> - 每个审稿bundle生成含文件哈希、Schema、正文指纹和provenance的manifest。
> - 账本新增`review_bundle_imported`事件并引用manifest hash。
> - `validate project`核验全部历史报告、裁决、comparison、manifest和内容锁。
> - 检测未入账、缺失、重复或被篡改的历史bundle。
> - provenance检查覆盖全部历史报告，不再只检查最佳报告。
> - 非法枚举、浮点confidence和自定义test_id无法导入。
> - 历史role报告、裁决、manifest或lock被修改后，项目验证必定失败。
>
> 验证结果：
>
> ```text
> python scripts\self_test.py
> {"ok": true, "self_test": "passed", "schema_version": 3}
>
> python -m compileall -q scripts
> exit 0
>
> git diff --check
> exit 0（仅CRLF提示）
> ```
>
> 已知限制：没有manifest的旧项目会按fail-closed原则验证失败，因为系统无法事后证明原始Agent输出来源。当前聚焦fixture未运行真实优化候选的comparison路径，但comparison已纳入相同的文件清单、哈希和provenance校验机制，建议交由阶段一对抗测试Agent专项覆盖。
