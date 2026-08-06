# phase-1 test-adversarial 原始测试报告

实例标识：`/root/phase1_test_adversarial`

## 环境

- 被测目录：`C:\Users\18821\Documents\loop-short-story`
- Git HEAD：`4ddb7633d91b4e505a7a5351bd740820bb940e15`
- Python：`3.12.10`
- 只读仓库；测试项目均位于系统临时目录
- 仓库开始与结束状态完全一致
- 未读取`.codex-runs`中除指定requirements外的文件

## 结果摘要

- 产品FAIL：0
- 必测主路径PASS：非法语义字段、空动作、supports矛盾、历史完整性、comparison、provenance、内容质量路由、发布门、迁移恢复
- NOT_TESTED：copyedit 40→42→44候选修订爬坡动态分支；源码不存在的`quality_ready`状态；非阶段一真实创作与小说盲读
- 阶段一对抗切片结论：PASS
- 完整独立验收结论：有条件可交付

## 命令和直接证据

### 官方入口

`self_test.py`、`test_quality_routing.py`、`test_opportunity_contract.py`及CLI help全部exit 0。

### 语义字段及机会矩阵

| 用例 | ok | 直接错误 | 状态/账本不变 | 导入目录 |
| --- | --- | --- | --- | --- |
| 非法`verdict=pass` | false | verdict/severity invalid | true | 0 |
| 浮点`confidence=0.95` | false | confidence/risk invalid | true | 0 |
| 非法`test_id` | false | outside responsibility | true | 0 |
| 中文空动作 | false | minimal_action is a no-op | true | 0 |
| 英文空动作 | false | minimal_action is a no-op | true | 0 |
| 泛化非动作 | false | executable revision/bind quote | true | 0 |
| supports描述歧义并要求改写 | false | substantive defect/revision | true | 0 |

所有源报告`source_bytes_unchanged=true`。PASS。

### 历史证据、manifest、comparison、lock

- 内容与终校源文件和落盘文件逐字节一致。
- 内容manifest含4文件/4 provenance；终校manifest含4文件/4 provenance；候选manifest含comparison共5文件/8 provenance。
- 四个`review_bundle_imported`事件的manifest hash均与文件SHA-256一致。

| 篡改目标 | 验证结果 | 恢复后 |
| --- | --- | --- |
| 历史角色报告 | false | true |
| 内容manifest | false | true |
| 历史adjudication | false | true |
| 终校manifest | false | true |
| copyedit lock | false | true |
| 非当前历史审稿 | false | true |
| 历史comparison | false | true |

结果：PASS。

### N05 provenance复用

multi-agent下旧实例/旧运行的全部组合、复用正文作者、盲比复用作者或历史审稿均拒绝，且状态、账本、review目录不变。fallback允许旧实例+新运行，拒绝旧运行+新实例。PASS。

### T06/N06内容路由

- 43分继续revision；44分以stretch停止；43分无机会以no_safe停止。
- 关键维度退步恢复最佳稿并换机会。
- 盲比不偏候选即使总分44仍拒绝并恢复。
- 非关键退步accept/reject都重新路由，不直接终止。
- 内容分支PASS；通顺性候选退步动态分支NOT_TESTED。

### N07发布门

所有当前可达非发布状态、fallback门、无效元数据均拒绝；合法发布成功。源码无`quality_ready`状态，该项NOT_TESTED。

### 迁移恢复与负例

- 删除缓存后合法恢复：PASS且state精确重建。
- 篡改历史审稿、manifest、lock、comparison或ledger后恢复：全部返回失败，不放行状态或发布。
- 结果：PASS。

### 测试harness失误

- 首次完整性矩阵误导入不存在的`read_ledger`，作废后使用`replay_ledger`完整重跑。
- 首次provenance夹具架构与规格不一致，作废后使用官方合法bootstrap重跑。
- 均不计产品FAIL。

## 最终结论

本次阶段一对抗切片通过：证据完整性、非法语义输入、空动作、provenance、内容质量路由、发布门和迁移负例均正确fail closed。由于终校动态爬坡及非本阶段创作盲测未由本Agent独立执行，完整项目结论为“有条件可交付”。
