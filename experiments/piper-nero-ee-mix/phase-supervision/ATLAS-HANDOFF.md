# Piper 阶段与通道监督的 Atlas 训练手册

## 1. 确认节点与获取代码

进入刚完成原 Piper + NERO 混训的节点，或者确认另一台获分配的节点具备同一份 XR1 源码、模型权重和训练数据。仓库记录了 .15 和 .33 两台节点的历史访问方式，两台机器的路径和资源要分别核对。登录与入口信息见 [Atlas 登录手册](../../../docs/infrastructure-access-20261126.md#2-atlas-主机登录)。

默认依赖：

- `/mnt/panhe/xr1` 内的 XR1 源码、`.venv-piper-ef/bin/python` 和原混训 YAML。
- `/mnt/panhe/train_nero_piper_ee_sb.sh`，使用原混训的启动器。
- `/mnt/panhe/output` 可写，以及 (按现场配置) 可访问模型权重和 `nero_r1`、`nero_r2`、`piper_v2`。
- 正式运行需要当前任务获分配的八个逻辑 NPU。

如果 Atlas 能访问 GitHub，可以直接在 Atlas 上获取实验分支：

```bash
cd /mnt/panhe
git clone --depth 1 --branch experiment/piper-phase-supervision \
  https://github.com/kayn6554-creator/nero-xr1-experiments.git nero-phase-supervision
cd /mnt/panhe/nero-phase-supervision/experiments/piper-nero-ee-mix
```

如果 Atlas 无法访问 GitHub，从交付的 ZIP 开始。也可在 Windows 的 Git 工作目录里生成分支对应的 ZIP：

```powershell
git fetch origin experiment/piper-phase-supervision
$Tree = 'FETCH_HEAD:experiments/piper-nero-ee-mix'
git archive --format=zip --prefix=piper-phase-supervision/ -o piper-phase-supervision.zip $Tree phase-supervision validation/validate_runtime_dataset.py atlas-export-20261126/xr1_overlay/mibot/data/datasets/json_dataset.py
```

### Windows 分段传输

连接实验室 VPN。在 ZIP 所在文件夹打开 PowerShell。以下用仓库记录的 LAN 入口作示例。如果实验室入口配置有变化，使用当前能完成两次 SSH 登录的入口。

```powershell
Get-FileHash -Algorithm SHA256 .\piper-phase-supervision.zip
scp -P 10022 .\piper-phase-supervision.zip root@172.16.36.16:/tmp/piper-phase-supervision.zip
ssh -p 10022 root@172.16.36.16
```

在入口机的 Linux shell 中执行。这里用 .15 作示例，确认为 .33 时改 `ATLAS_HOST`。

```bash
ATLAS_HOST=10.20.10.15
scp /tmp/piper-phase-supervision.zip "root@${ATLAS_HOST}:/mnt/panhe/piper-phase-supervision.zip"
ssh "root@${ATLAS_HOST}"
```

在 Atlas 上检查文件，确认 SHA256 与 PowerShell 一致。每次在独立目录解包，可以避免混用已经解压的历史版本。

```bash
hostname
cd /mnt/panhe
sha256sum piper-phase-supervision.zip
WORK=$(mktemp -d /mnt/panhe/piper-phase-work-XXXXXX)
unzip -q /mnt/panhe/piper-phase-supervision.zip -d "$WORK"
cd "$WORK/piper-phase-supervision"
pwd
```

## 2. 在 tmux 启动

从上述 Git 或 ZIP 路径进入包含 `phase-supervision/` 和 `validation/` 的目录后：

```bash
ls -l /mnt/panhe/train_nero_piper_ee_sb.sh /mnt/panhe/xr1/.venv-piper-ef/bin/python
df -h /mnt/panhe/output
npu-smi info
tmux new -s piper-phase-supervision -c "$PWD"
```

在 tmux 中执行。默认训练命令已经包含阶段覆盖检查和三步短跑。以下八个 ID 是示例，按本次实际获分配的设备填写。

```bash
export ASCEND_RT_VISIBLE_DEVICES=0,1,2,3,4,5,6,7
bash phase-supervision/train_atlas.sh train
```

按 `Ctrl+B` 后松开，再按 `D`，退出 tmux 界面。之后可以退出 SSH。重新连接同一台 Atlas 后执行：

```bash
tmux attach -t piper-phase-supervision
```

| 模式 | 执行内容 |
|---|---|
| `check` | 创建隔离运行目录，校验现场源码和配置，生成阶段覆盖统计，不启动模型 |
| `smoke` | 检查实际 smoke 索引包含两个来源，跑三步，检查退出日志和非空模型状态文件 |
| `train` | 校验原计划 486,500 有效 anchor，执行三步短跑，随后从 XR1 基座重新初始化，按原计划训练 3 轮、18,246 步 |

需要单独审核阶段覆盖时，可以先执行 `bash phase-supervision/train_atlas.sh check`。第一版默认用夹爪反馈打弱标签，阶段分布留在运行目录的 `phase-audit.json`。人工检查了精对位区间后，可以按 [阶段标签格式](README.md) 提供 `XR1_PHASE_MANIFEST`。

## 3. 看进度和交接

启动后第一行 `Run directory:` 给出这一轮的专属目录。使用这一行的路径，以免误读其他训练的日志。在另一个 Atlas SSH 窗口输入：

```bash
read -r -p '粘贴本次 Run directory 的绝对路径：' RUN
ls -lh "$RUN"
for log in smoke.log formal.log; do
  if [[ -f "$RUN/$log" ]]; then
    tr '\r' '\n' < "$RUN/$log" | tail -n 25
  fi
done
find "$RUN" -type f -name '*model_states.pt' -printf '%p %s bytes\n'
```

当 `formal.log` 出现后，可用 `tail -F "$RUN/formal.log"` 观察训练。第三轮 checkpoint 是默认正式输出。三步短跑只确认模型状态文件写出，正式 checkpoint 的合并、恢复和推理仍需另行验证。

| 现象 | 下一步 |
|---|---|
| `Required Atlas Python, launcher or data config is missing` | 用 `hostname`、`ls -l` 核对当前节点、虚拟环境和文件路径。 |
| `expected one source match` 或模型注册检查失败 | 保存完整错误和文件路径。让接手者比较现场 Dataset、XR1 损失及其导入路径和参考快照，确认实际变化后再调整补丁。 |
| 统计或步数偏离 | 保留 `epoch-plan.log` 或错误输出，核对两份 NERO 索引、Piper 训练集、Dwell Filter、batch 和设备数。 |
| NPU 被占用或 OOM | 查看 `npu-smi info` 和短跑首个 traceback，报告本轮获分配的设备与卡数。 |
| 短跑退出但正式段未开始 | 先查 `smoke.log` 中的退出原因和 DeepSpeed 文件实际位置。 |
| 正式训练中断 | 用日志记录最后 global step、目录和可用 checkpoint。当前入口每次启动都新建目录并从基座初始化，默认只保存第三轮。若确需续训，先核验完整模型和优化器状态，再准备恢复命令。 |

新对话接手时，提供实验分支的 commit、Atlas 节点、`Run directory`、`phase-audit.json`、`epoch-plan.log`、`smoke-plan.log`、已有训练日志的末尾或首个 traceback，以及 checkpoint 文件大小。仓库包含配置约定和运行代码，Atlas 权限、资源归属、实时源码和训练结果由现场证据确认。
