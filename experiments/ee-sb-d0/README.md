# EE-SB-D0 · 双视角深度微调

**已有作业请先看[12 月 21 日交接和只读命令](../../docs/D0-HANDOFF.md)。以下复现步骤只用于新实验。**

## 从一条样本理解 D0

例如抓温度计时，模型需要知道夹爪怎样靠近手柄。相机给出当前图像，关节读数经正运动学变成末端状态。D0 额外读取同一时刻的两张深度图。目标是让动作生成器利用距离信息，是否改善对位仍需实验。

1. 训练从 Piper + NERO 已混训的 XR-1 step18000 模型权重开始，优化器重新建立。当前数据只取 NERO 八个成功任务，每条轨迹只取一次。训练关闭分步文本，保留阶段边界标签。
2. front、wrist RGB 和整句任务指令送入冻结的 Qwen3-VL。末端位置 3 维、姿态 6 维和夹爪 1 维放进 60 维状态容器。
3. 两个相机的毫米深度分别以最近邻缩至 128×128。输入通道依次为前视距离、腕部距离、前视有效掩码、腕部有效掩码。仅保留 0 < d < 2000 mm，除以 2000。无效值归零。深度缓存使用每条轨迹内的帧号，RGB 视频内部的 start 偏移只用于 RGB。
4. 四层卷积、池化和投影生成 [B,1,1024]，加到 state_projector 输出，再交给 DiT。最后一层权重和偏置从零开始，两路全部无效时屏蔽残差。使用原有 Flow Matching 训练目标，VLM 参数冻结，DiT、深度编码器和其余原可训练的非 VLM 参数参与更新。没有额外几何监督。
5. 每次预测 30 步。动作容器 60 维中，9 维表示相对末端平移与旋转、绝对夹爪目标、第三关节增量、步骤边界。Step Flag 不是成功判定。推理还需实现同样的深度处理与逆运动学，现有 6719 不能直接接收 D0 权重。

## 查代码时从哪里开始

| 想确认什么 | 入口 |
|---|---|
| 白名单、打包、绑定 JSON、按任务拆分、创建新目录 | [入口](src/__main__.py) |
| 无损视频解码与缓存、训练取帧 | [cache.py](src/cache.py) 的 frames 和 [d0_input.py](src/d0_input.py) |
| 为什么能加载老权重、CNN 插在哪里 | [stage.py](src/stage.py) 复制现场源码后修改 Dataset、XR-1、BaseRunner。旧权重只允许整组新增深度参数缺失 |
| 用真实样本验证输入 | [d0_cpu.py](d0_cpu.py) 调用现场 JsonDataset 和 CustomCollate。原 Collate 自动组批新增字段 |
| 谁启动谁 | [auto_train.sh](auto_train.sh) → 生成目录内的 [run.sh](src/run.sh) → torch.distributed.run → tools/train.py → [verify.py](src/verify.py) |
| 如何只读看状态 | [d0_status.py](d0_status.py) 读取日志，不查询设备，不启动训练 |

## 复现前准备

仓库保存了本轮交付工具源码，现场可能另有改动。自动启动器按当时提供的命令整理，新增显式工作目录和防重复启动。CPU 工具包含首次准备后的路径解析修复。现场版本是否逐字节相同尚未核验。不要把仓库覆盖到正在训练的目录。

需要已有完整 Atlas XR-1 工程、Python 3.11 环境、CANN、匹配版本的 NPU PyTorch、Qwen3-VL processor 和原混训模型状态文件。仅对可信实验室权重使用 torch.load。路径默认值见 run.sh 开头。数据和权重不在 GitHub。102 需要 Python、NumPy、FFmpeg 的 FFV1 解码支持。训练工程根目录默认 /mnt/panhe/xr1，D0_ROOT 只用于数据准备与定位，迁移机器还要单独核对 XR1_DIR、XR1_PYTHON、XR1_CANN_SETUP、XR1_BASE_VLM、NERO_INIT_SHARD 及 JSON 内部绝对路径。

**本地构建与测试。** 从仓库根目录开始，使用干净源码目录。zipapp 会打包 src 下的所有文件。以下测试使用合成视频和替身脚本，不需要 NPU。

```bash
cd experiments/ee-sb-d0
PYTHONPATH=src python3 -B test_cache.py
python3 -B test_handoff.py
python3 -m zipapp src -o d0_full.pyz
```

**已有 d0-all.zip 可跳过采集机。** 需要重建时，在 102 的空目录放入构建好的 d0_full.pyz，执行 `python3 -u d0_full.pyz pack all`。默认只读 /data/panhe/lerobot_data 下的八个正式 v1 目录。排除 _trash、失败前缀和其他任务。输出 d0-all.zip 与 SHA256。只打包一个任务可用 pack ircup，不能作为全量训练验收。失败时检查 .part 和剩余空间，换新目录重试。

**Atlas 准备。** 使用获准的传输路径，先核对同名文件，保留现有版本。需要跨机传输时，在本地 PowerShell 构建目录执行下列示例。若 Atlas 已有对应的数据包和工具，直接使用已有文件。不要覆盖现场文件。动态地址与账号使用当次确认值。

```powershell
$Collector = Read-Host "102 用户名@地址"
$Atlas = Read-Host "Atlas 用户名@地址"
scp "${Collector}:~/d0-all.zip" .
Get-FileHash .\d0-all.zip -Algorithm SHA256
scp -P 10023 .\d0-all.zip .\d0_full.pyz .\d0_cpu.py .\auto_train.sh "${Atlas}:/mnt/panhe/"
```

采集机示例假设压缩包位于该账号家目录。三端核对哈希。本次 Atlas 报告的包哈希为 `5a3066b4898fe328c7407305861765ea210f99d6b520352b3c8895c292900503`。重新打包产生的 ZIP 元数据可能不同，应比较同一次传输两端的结果。

```bash
cd /mnt/panhe
sha256sum d0-all.zip
PY=/mnt/panhe/xr1/.venv-piper-ef/bin/python
"$PY" -B -u d0_full.pyz prepare d0-all.zip
```

记下 WORK 后面的绝对路径。已准备过可直接复用这一路径，勿把 PREPARED 后面的提示文字一起复制。以下命令在同一 Atlas shell 执行。

```bash
read -rp '本次新工程 WORK 路径: ' D0_WORK
export D0_WORK
set -o pipefail
"$PY" -B -u d0_cpu.py "$D0_WORK" 2>&1 | tee "$D0_WORK/cpu-check.log"
```

核查配对、跳过项、cache/mapping.csv 与 cpu-*/quality.csv。READY 表示生成了缓存，部分样本跳过时也可能存在。CPU 检查通过仍要审阅有效率和运动偏移。每任务仅抽一个片段做运动相关性检查，不会自动改帧。没有独立深度时间戳时不能证明同步。出现数量或长度差异应先找对应原始记录，不得补齐或改编号凑数。

| 任务 | 训练轨迹 | 留出轨迹 | 过滤后训练起点 |
|---|---:|---:|---:|
| ircup | 18 | 2 | 3,448 |
| noise | 76 | 8 | 14,104 |
| ph | 20 | 2 | 4,096 |
| stemp | 18 | 2 | 4,075 |
| tds | 20 | 2 | 3,990 |
| temp | 43 | 5 | 14,909 |
| weigh | 100 | 11 | 19,418 |
| wind | 92 | 10 | 25,313 |
| 合计 | 387 | 42 | 89,353 |

## 新作业启动边界

仅在明确要求新训练、现场确认资源分配、CPU 检查无失败且完成数据复核后执行。前面已设置 D0_WORK，应指向全新工作目录。不要对本次正在运行的目录执行。

```bash
cd /mnt/panhe
read -rp '已分配的逻辑 NPU 编号，逗号分隔: ' ASCEND_RT_VISIBLE_DEVICES
export ASCEND_RT_VISIBLE_DEVICES
bash auto_train.sh
```

外层默认每卡 8，4,200 步，预热 200，每 700 步触发保存。按设备数和显存重新核算，必要时在启动前导出 D0_BATCH、D0_STEPS、D0_WARMUP、D0_INTERVAL。内层 run.sh 单独运行的默认值不同。梯度累积 1、峰值学习率 1e-5、BF16、DeepSpeed ZeRO-2。按原混训权重初始化两次，冒烟测试 3 步成功后才从原权重重新开始正式训练。冒烟检查要求日志确认步数、存在非空末步文件、深度参数形状正确且数值有限、零初始化的投影权重已变成非零。如果有 D0 gradient 记录，还要求格式正确、全部有限且至少一次非零。完全缺少记录时会明确提示，仍须通过 verify.py。这个替代检查仅适用于当前从无深度分支的 step18000 初始化的训练，不适用于已有深度参数的续训。未验证整模重载或推理。

遇到 OOM 先确认分配与占用，缩小 batch 后用新目录重新冒烟。权重不匹配先查来源和配置，勿关闭校验。若已有训练日志或 .d0-launch，仓库版外层脚本会拒绝再次启动。中断后不会自动续训。检查最新有效 checkpoint 后再单独决定恢复方案。

## 结果怎样才有意义

留出集只隔离本次微调，原混训可能已经见过同一轨迹的 RGB 和动作。当前脚本未自动评测留出集。下一步固定初始化、训练预算和数据划分比较 RGB 与 RGB-D，用相同观测和随机噪声测试真实、置零、错配深度，按任务和阶段报告误差。输出变化只说明敏感性，收益还需新场景真机成功率验证。
