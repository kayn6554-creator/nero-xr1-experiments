# NERO EE-SB 分步指令微调交接

记录日期为 2026-12-07（北京时间）。项目负责人已确认 Atlas 开始训练。当前证据包括启动前的资源与数据预检、首次短跑的首个异常，以及修复后的启动确认。最终步数、正式 checkpoint 和真机结果待训练日志核验。

## 本轮训练

| 项目 | 配置 |
| --- | --- |
| 权重来源 | 原 Piper＋NERO 混训的 `epoch2-step18000.ckpt` 模型权重。微调使用新的 optimizer 和 scheduler |
| 数据 | 经过去重的 NERO 四阶段轨迹。按任务拆分整条轨迹，训练 388 条，留出 41 条。另排除 75 条失败或前缀轨迹 |
| 文本与边界 | `step_prompt=true`、`step_merge23=false`。当前步骤作为文本条件，Step Flag 继续监督 30 帧动作块中的步骤边界 |
| 动作表示 | `nero_ee_sb`，沿用原混训的归一化统计和绝对夹爪目标。与 M5 共享人工分步交互思路 |
| 默认计划 | 8 个逻辑 NPU，每卡 batch 4，梯度累积 1。短跑 3 步，正式训练 1,000 步，每 250 步保存 |

| 任务 | 训练轨迹 | 留出轨迹 |
| --- | ---: | ---: |
| `ircup` | 18 | 2 |
| `noise` | 76 | 8 |
| `ph` | 20 | 2 |
| `stemp` | 18 | 2 |
| `tds` | 20 | 2 |
| `temp` | 44 | 4 |
| `weigh` | 100 | 11 |
| `wind` | 92 | 10 |

测水温的输入按当前阶段拼接为 `<task> Step k/4: <step text>.`。训练样本依次使用 `grasp the thermometer`、`move above the container`、`insert the thermometer into the water and measure`、`put the thermometer back`。留出轨迹写入 `training-inputs.json`，供后续验证。

## 首次短跑与修复

首次短跑通过轨迹预检后，训练进程在 `AutoProcessor.from_pretrained` 报 `LocalEntryNotFoundError`。Hydra 的 `model.params.model.vlm_config_path` 设置的是模型配置路径。数据加载器的 `CustomCollate` 从 `XR1_BASE_VLM` 读取 processor 路径。环境变量漏设时，数据加载器使用 Hugging Face 模型 ID，离线缓存中缺少对应文件。

已归档的 [Atlas 启动入口](../experiments/piper-nero-ee-mix/nero-step-prompt/atlas-nero-step-prompt.sh) 将 `XR1_BASE_VLM` 和 Hydra 模型配置指向同一个本地 Qwen3-VL 目录，并在启动 `torchrun` 前实例化 `CustomCollate`，检查 processor、tokenizer 和动作 token 初始化。脚本已通过本地 Bash 语法检查与模拟流程测试。现场使用哪一版脚本，以运行记录或启动脚本哈希为准。

## 复跑和日志

已经运行的作业可以在其现有 tmux 会话中查看。原启动脚本也可通过显式设置 `XR1_BASE_VLM` 复跑。启动新实验时，在确认逻辑设备分配后，从仓库根目录执行下列命令。脚本把每次运行写到新目录，`train` 要求有来自同一组训练输入和设备配置的短跑记录。

```bash
job_script=experiments/piper-nero-ee-mix/nero-step-prompt/atlas-nero-step-prompt.sh
bash "$job_script" check

# Set the list to the logical devices assigned to this job.
export ASCEND_RT_VISIBLE_DEVICES=0,1,2,3,4,5,6,7
export XR1_BASE_VLM=/mnt/wzh/checkpoints/Qwen3-VL-4B-Instruct
bash "$job_script" smoke && bash "$job_script" train
```

启动时打印 `运行目录`，正式训练日志在 `nero-eesb-step-train-*/train.log`。结束后核对日志里的实际 global step、`max_steps=1000 reached` 和末步的 `mp_rank_00_model_states.pt`，同时保留解析后的配置、`training-inputs.json` 和权重 SHA256。

## 真机验收

113 端用新 checkpoint 完成服务握手和录制观测回放，再通过 102 Dry 核对每步传入的文本、边界索引与动作前缀。网页手动提交下一条文本的接入仍待验证，现有 M5 等待逻辑可作为参考。真机先测水温，分开记录每步实际是否完成，以及客户端是否持续保持位置和夹爪，直到操作者提交下一条指令。

原混训基线和部署记录见 [12 月 5 日交接](AI-HANDOFF-2026-12-05-PIPER-EE-SB-6718.md)。阶段加权混训仍见[独立实验分支](https://github.com/kayn6554-creator/nero-xr1-experiments/tree/experiment/piper-phase-supervision)。
