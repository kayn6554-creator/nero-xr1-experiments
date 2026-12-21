# NERO × XR-1 实验仓库

NERO 七关节单臂上的 Xiaomi-Robotics-1（XR-1）下游适配、训练、部署与真实机器人实验档案。仓库保存项目自有改动、配置、补丁、代码快照、实验协议和 AI 交接材料；不包含完整实验室上游仓库、数据集、模型权重或运行环境。

> **正在接手 D0 训练？** 先看 [D0 现场交接和只读检查](docs/D0-HANDOFF.md)，再看 [代码与复现](experiments/ee-sb-d0/README.md)。负责人已报告启动，先查日志，避免重复运行。

新 AI / 新同学请先读 [AGENTS.md](AGENTS.md) 和 [接手指南](docs/AI-START-HERE.md)，再按下表选择实验线。

## 项目状态（2026-12-21）

既有主线已经迭代到 M5 Step Flag。下表列出四项后续实验及其权重来源。

| 实验线 | 研究问题 | 当前状态 | 核心约束 |
|---|---|---|---|
| [**EE-SB-D0 RGB-D**](docs/D0-HANDOFF.md) | 真深度能否帮助 NERO 末端操作 | 429 条配对，CPU 检查通过。负责人报告已启动，具体阶段待核 | 原混训 step18000 → NERO 成功轨迹微调，深度残差进入 DiT |
| **M5 Phase 2.1 prefix** | 失败遥操作中已成功完成的前几步能否改善 NERO 策略 | 113 正式训练已完成 1,000 步。6717 预设已纳入仓库，线上部署等待实机核验 | 从 M5 Phase 1 合并权重继续，以 RGB、七关节与夹爪运行，保留 Step Flag |
| **M6 RGB-D** | 深度信息是否改善 NERO 的空间理解、接近和接触动作 | 设计与数据接入准备 | 以 M5 为基线，保持 `nero_joint_sb` / 30-step / Step Flag；只扩展 RGB-D |
| **Piper + NERO EE-SB 混训** | Piper V2 数据能否增强 NERO 策略 | 原混训已完成。6718 修复候选用 step18000 跑通一次称重真机任务，由负责人现场确认。6719 连接已确认，离线单块中位耗时从 9.122 s 降至 0.340 s，待同场景真机对照。由该权重初始化的 NERO 分步指令微调已在 Atlas 启动 | 独立 `nero_ee_sb` 动作/状态空间，NERO 是最终部署目标 |

M6 第一阶段只验证 RGB-D。Piper 混训采用 XR-1 预训练权重和独立的 EE-SB 契约。M5-P21-Prefix 的训练设计和代码由 [后训练仓库](https://github.com/kayn6554-creator/nero-xr1-feedback-posttraining) 维护。

## 最新交接与研究文档

- [新 AI 接手指南](docs/AI-START-HERE.md)
- [NERO EE-SB 分步指令微调与 Atlas 启动记录](docs/AI-HANDOFF-2026-12-07-NERO-EE-SB-STEP-PROMPT.md)
- [M5-P21-Prefix 与 102 采集台版本核对](docs/AI-HANDOFF-2026-12-05-M5-P21-PREFIX.md)
- [Piper EE-SB 6719 加速实测与 102 网页预设](docs/PIPER-EE-SB-6719-FAST.md)
- [Piper EE-SB 6718 修复、称重真机记录与耗时](docs/AI-HANDOFF-2026-12-05-PIPER-EE-SB-6718.md)
- [Piper EE-SB 训练结果与 113 部署交接](docs/AI-HANDOFF-2026-12-03-PIPER-EE-SB.md)
- [NERO 遥操作失败数据归档与训练接入交接](docs/AI-HANDOFF-2026-12-03-NERO-FAILURE-DATA.md)
- [113 传输、恢复服务和离线回放](experiments/piper-nero-ee-mix/deploy-step18000/README.md)
- [2026-11-26 历史交接](docs/AI-HANDOFF-2026-11-26.md)
- [M6：NERO RGB-D 研究与工程路线](docs/research-lines/M6-RGBD.md)
- [Piper + NERO EE-SB 混训方案与训练前清单](docs/research-lines/PIPER-NERO-EE-MIX.md)
- [三机 / Atlas 登录与资源安全](docs/infrastructure-access-20261126.md)
- [三端源码与 RGB-D 工程状态](docs/m6-context-20261126.md)
- [Piper 混训原始工程归档](experiments/piper-nero-ee-mix/README.md)

## 仓库结构

| 路径 | 内容 |
|---|---|
| `code/xr1-overlay/` | Atlas XR-1 训练配置、脚本与项目改动；不是完整上游 |
| `code/inference-overlay/` | 113 推理服务补丁、包装器和辅助工具 |
| `code/collector/` | 102 Client/Web/采集辅助代码 |
| `code/plugins/` | NERO follower/teleoperator 与 ROS 相机插件 |
| `code/snapshots/` | 按机器/来源保留的历史源码快照，不覆盖 |
| `experiments/piper-nero-ee-mix/` | Piper 混训伴随工程和 2026-11-26 Atlas 导出 |
| `docs/` | 操作、实验、研究路线、证据边界和 AI 交接 |
| `patches/` | 对明确上游版本的增量补丁 |
| `env/` | 历史环境文件；不能视为当前三台机器的完整锁定环境 |

## 机器角色

- **102：** 真机、ROS、RGB/RGB-D 采集、Client/Web。
- **113：** RTX 4090 推理服务；历史 M5 服务端口 6713。
- **Atlas `.15` / `.33`：** 不同主机；训练和数据工作目录主要记录在 `/mnt/panhe/xr1`。资源状态必须实时检查。

登录路径和端口隧道见 [基础设施访问手册](docs/infrastructure-access-20261126.md)。仓库不保存密码、私钥或 Token。

## 重要安全边界

- 不要将本仓库直接覆盖到正在运行的 Atlas、113 或 102。
- 不要擅自终止其他人的进程、容器、训练、推理或 tmux 会话。
- 不要在未确认资源归属时启动训练。
- 不要替换 M5 6713 或其他已部署服务来测试 M6/Piper 模型。
- 不要绕过 NERO IK、Client、Follower 的关节限位、动作限幅、控制锁或急停保护。
- 不要把 Step Flag 当成任务成功信号。
- 不要上传数据集、模型权重、视频、凭据或完整 Python 环境。
- 公开仓库只保留无凭据的操作命令；实验室若要求隐藏内网拓扑，应将访问文档迁移到私有资料库。

## 历史记录

M0–M5 的模型差异、训练布局、部署细节和实验协议保留在 `docs/model-evolution-and-mechanisms.md`、`docs/model-matrix.md`、`docs/deployment-20261116.md`、`docs/experiment-protocol-20261116.md` 等历史文件中。旧文件中的日期和状态不要自动更新成“当前”。

## 2026-11-26 可接手性审计增量

- 新增 [仓库可接手性审计](docs/REPO-AUDIT-2026-11-26.md)，明确新 AI 可以独立开展的工作和必须依赖真实机器/数据的事项。
- Piper 混训新增 [Atlas 只读前检](experiments/piper-nero-ee-mix/preflight_atlas.sh) 与真实 `JsonDataset` 检查工具；尚未在 Atlas 实测。
- M6 深度录制修复了 episode 开头缺失深度帧造成的 RGB-D frame_index 错位风险，见 `code/collector/nero_depth.py` 和 `tests/test_nero_depth_alignment.py`；尚未部署到 102。
- Piper 伴随工程本地测试入口：`bash experiments/piper-nero-ee-mix/run_companion_tests.sh`。


## 2026-12-01 复核入口

[历史实际复核报告](docs/REPO-AUDIT-2026-12-01.md)记录了原包 107 个文件与当时 main 的核对结果。
