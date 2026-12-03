# 2026-12-01 实际仓库与附件复核

> Piper 当前训练与部署状态见 [2026-12-03 交接](AI-HANDOFF-2026-12-03-PIPER-EE-SB.md)。下文保留原训练前记录及设计细节。

## 范围与证据

本轮先通过已连接 GitHub 工具读取 main README、提交和递归树，基准提交为 `e23da02e135412bbcc151508137d5b117037ac13`，再读取两份原始上传附件。不是根据旧对话摘要重建代码。main 已有接手入口、两条研究路线、两个原包展开目录和前检工具；本轮只追加已确认的改进。

逐文件结果见 [机器可读清单](validation/source-reconciliation-20261201.json)：Atlas 导出 30 文件、伴随工程 77 文件，共 107 文件。每个上传文件的 SHA256 与既有 SOURCE-ARCHIVE-MANIFEST 相符，按原始字节计算的 Git blob SHA1 与 GitHub main 递归树相符。两份归档完整保留，不应覆盖或重新生成归档内 manifest。此结论仅证明上传包与仓库一致，不证明当前 Atlas 未发生变化。

证据等级：
- **本轮仓库核验**：107 文件逐项指纹一致；46 Python 文件 AST 解析通过；修改后的前检 shell 通过本地 Bash 语法检查。
- **用户报告，2026-11-26，2026-12-01 请求重申**：Atlas Python 3.11.18 ARM64、CANN 9.0.0、torch 2.9.0+cpu / torch_npu 2.9.0.post2、8 NPU；94 依赖安装与核心库导入、opencv headless 覆写；NERO/Piper 样本形状与 mask、3611 JSON 全量统计及共享 vLLM 占用。本轮没有重新远端实测。
- **历史测试**：既有文档的 10 pytest、4 depth 测试来自此前环境。本轮 Windows Python 3.14.4 未安装 pytest，未重跑这些单元测试，不能把旧通过数当作本轮结果。
- **未知/阻塞**：成功 NPU Smoke、正式训练、模型恢复、113 接入及真机评测仍未完成。全程没有访问 Atlas 或执行远端命令。

## Piper 工程复核

| 项目 | 结论与必须保留的验收 |
|---|---|
| 来源与版本 | Atlas 现场 launcher 默认 check-only，显式双开关才启动；伴随工程 launcher 会在 check-only 退出前同步配置，因此不属于严格只读工具。两者不可互换。 |
| 数据路径 | Atlas YAML 指向 xr1_ee_sb_mix_20261125 的 nero_r1 / nero_r2 / piper_v2。路径、软链接目标、JSON/video 存在性只有现场检查能确认。 |
| 重复与泄漏 | 2×NERO 表示同一 NERO 数据的两份索引，不是两个独立数据集。按原始 episode 分组划分 held-out，两个 alias 必须同组；Piper val 不得进入训练。 |
| 混合比例 | 504 NERO episode ×2 + 2603 Piper = 3611；141330×2 + 293693 = 576353 raw。不是“2:1 的有效 anchor 比例”。Dwell 后需分别报告来源计数；不能由总数486500推导各源比例。 |
| State/action | State有效10维：flange pos3 + rot6d6 + gripper；action有效9维：local translation3 + rotvec3 + gripper + elbow + Step Flag，容器60维、horizon30。FK、局部坐标、单位与夹爪尺度须和部署一致；单位旋转对齐未证明全工作空间标定。 |
| Masks | NERO监督slot7 elbow和有可靠step_index时的slot8；Piper均屏蔽。padding屏蔽。检查loss确实应用mask，不能仅看到输出张量形状就认定监督正确。 |
| Normalization | action mean/std 与 state q01/q99 分开追溯；记录生成代码、训练split、Dwell及重复索引策略、有效维度和配置hash。训练/部署必须使用同一统计量。现有数值存在不等于本轮重新从数据验证。 |
| Batch/steps | 用户报告 raw576353−removed89853=486500；ceil(ceil(486500/8)/10)=6082，3epoch=18246。DistributedSampler补齐4条/epoch；核对drop_last、accumulation及实际日志，不能把steps×80视为唯一有效样本数。 |
| Checkpoint | base XR1 初始化与同实验完整恢复分开。恢复须匹配代码/数据/normalization/optimizer/scheduler/global_step；仅有模型权重不证明可完整恢复。Atlas launcher支持XR1_RESUME_CKPT，但本轮未加载权重。 |
| 环境/资源 | freeze记录与实时导入不同；资源所有者确认前不得试卡。OOM仅有用户归因，原日志未入包。禁止停止同事容器、进程或服务。 |
| 日志与训练后 | 唯一输出目录，记录提交、命令、配置/数据hash、环境、分配、loss、实际global_step和退出状态；Smoke要证明forward/backward和checkpoint写读；训练后核验epoch3分片完整性、config及hash。 |
| NERO部署 | companion adapter是待集成工具。先离线FK/IK与normalization回归、WebSocket Dry、Client Dry，再经明确授权Live。保持M5端口6713；Step Flag不是任务成功信号。 |

## 本轮修正

前检缺失 Atlas launcher 时由警告改为失败，避免不完整检查显示完成；调用已核对hash的launcher时显式禁用训练许可。修正 Piper 文档旧planner路径中的多余 atlas_new 层。未改变任何现场代码、训练默认值或原包。

## 新人操作与下一步

本地读仓库、核对manifest、静态审查和CPU单测可继续；本轮授权提交main。任何Atlas登录/检查须另获授权，本次明确禁止；preflight会导入NPU库、执行现场CANN脚本和扫描数据，并非零开销的纯文件浏览，其“只读”指不主动启动训练或修改共享服务，第三方库可能有缓存副作用。不得上传原始进程转储或凭据。

Piper优先补：现场版本漂移核对、各源有效anchor比例、统计量来源、资源授权、成功8卡Smoke与恢复测试，再正式训练。M6优先补：真实RGB-D episode与join证据、采集修复回归、端到端输入契约，再模型实验。缺这些证据时可以继续准备代码和测试，不能宣称已可一键开训或部署。
