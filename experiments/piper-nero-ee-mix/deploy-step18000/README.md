# 原混训 step18000 的 113 部署手册

先读 [当前状态、训练结果与证据](../../../docs/AI-HANDOFF-2026-12-03-PIPER-EE-SB.md)。已有部署时，从「复查和验证」开始。

> 6716 原版部署使用本手册。需要复建或排查 6718 候选时，先读 [12 月 5 日修复交接](../../../docs/AI-HANDOFF-2026-12-05-PIPER-EE-SB-6718.md)，并用 [候选生成器](make_ik_gripper_candidate.py) 从隔离 staging 生成脚本。

> [6719 加速候选与 102 预设热更新](../../../docs/PIPER-EE-SB-6719-FAST.md) 记录加速验证、独立启动及网页接入。

## 1. 文件与职责

| 文件 | 用途 |
|---|---|
| `stage_113.py` | 从 113 当前 XR1 源码生成独立 runtime。装入训练版本的 IO、FK 和 IK，使用伴随工程的 EE-SB 适配器，为 OpenPI 服务加入 `nero_ee_sb`，并把模型配置中的 VLM 路径改为 113 的本地处理器。 |
| `run_113.sh` | 校验目标文件和端口，指定单个物理 GPU，以该 GPU 内的 `cuda:0` 启动，输出独立运行目录及 `serve.log`。 |
| `probe_113.py` | 通过 WebSocket 校验元数据，可选用一帧实录观测验证一次模型推理和 EE-SB 解码。 |
| `transfer_from_atlas.sh` | 适用于 Atlas 能直接 SSH 到 113 的网络。2026-12-03 现场直连超时，实际转运用 Windows。 |

已交付的脚本保持当时部署包里的代码。依赖源码来自仓库的 [原 Atlas 导出](../atlas-export-20261126/) 和 [伴随工程](../source-project-v0.2.0-preview/)。服务基于 [113 OpenPI overlay](../../../code/inference-overlay/scripts/serve_openpi_policy.py)，生成目录位于 `/data/hep/panhe/nero-ee-sb-113-run-*`。服务检查模型布局与有效动作 mask，把客户端的 8 维 NERO 关节和夹爪状态转成训练使用的 60 维容器。动作先反归一化，再检查 Step Flag 边界、对有效前缀做 IK，返回 30 步绝对关节和夹爪目标。Stage 布局、边界与夹爪范围异常会抛错。

## 2. 重建 ZIP 和迁移权重

如果需要 ZIP，在能读到本提交的 Git 工作目录执行：

```bash
MIX=experiments/piper-nero-ee-mix
git archive --format=zip --prefix=nero-piper-step18000-113/ \
  -o nero-piper-step18000-113.zip HEAD \
  "$MIX/deploy-step18000" \
  "$MIX/atlas-export-20261126/xr1_overlay/mibot/server/deploy.py" \
  "$MIX/atlas-export-20261126/xr1_overlay/mibot/utils/io.py" \
  "$MIX/atlas-export-20261126/xr1_overlay/mibot/utils/ef_align.py" \
  "$MIX/atlas-export-20261126/xr1_overlay/mibot/utils/nero_kin.py" \
  "$MIX/atlas-export-20261126/xr1_overlay/mibot/utils/piper_kin.py" \
  "$MIX/source-project-v0.2.0-preview/src/nero_piper_ee/deployment/ee_to_nero.py" \
  "$MIX/source-project-v0.2.0-preview/src/nero_piper_ee/deployment/nero_ee_sb_server_adapter.py" \
  code/inference-overlay/scripts/serve_openpi_policy.py
```

原训练日志是 `/mnt/panhe/output/nero-piper-ee-sb-retry-20261202-092550.log`。在已获授权的原训练 Atlas 上执行以下命令。若已有完整中转目录，可直接复查目录内的 SHA256，跳过复制。新建中转目录前检查可用空间。

```bash
(
  set -euo pipefail
  ID=nero-piper-ee-sb-retry-20261202-092550
  SRC="/mnt/panhe/output/$ID/project_xr1-910c-joint-full/$ID"
  SHARD=epoch2-step18000.ckpt/checkpoint/mp_rank_00_model_states.pt
  RELAY=/tmp/nero-step18000-relay
  NAME=nero-piper-ee-sb-step18000

  cd "$SRC"
  test "$(stat -c %s "$SHARD")" = 11004891453
  mkdir -p "$RELAY/$NAME"
  rsync -rtR --partial ./config.py "./$SHARD" "$RELAY/$NAME/"
  sha256sum config.py "$SHARD" > "$RELAY/$NAME/SHA256SUMS"
  cd "$RELAY/$NAME"
  sha256sum -c SHA256SUMS
)
```

Windows 能分别访问 Atlas SSH 和 113 时，可以做双跳。先配置实验室分配的 **Windows 能登录的 Atlas SSH 入口**。登录后可用 `hostname` 和 `SSH_CONNECTION` 区分端口映射到 Atlas 本身还是另一台跳板机。若入口落在跳板机，请先划清机器角色并使用由实验室确认的有效路径；可在获授权的中转机器复制上述同结构的目录。历史入口条件见 [访问手册](../../../docs/infrastructure-access-20261126.md#2-atlas-主机登录)。

在 Windows PowerShell 输入分配的 Atlas SSH 入口地址和端口。Windows 和 113 都要有容纳约 11 GB 权重的空间。以下命令只传指定文件。若三个文件已经从 Atlas 下载到桌面目录，直接从「上传到 113」开始。

### 从 Atlas 下载到 Windows

```powershell
$AtlasEntry = Read-Host "Atlas SSH 入口地址"
$AtlasPort = Read-Host "Atlas SSH 入口端口"
$Name = "nero-piper-ee-sb-step18000"
$Shard = "epoch2-step18000.ckpt/checkpoint/mp_rank_00_model_states.pt"
$ModelRoot = Join-Path $env:USERPROFILE "Desktop\nero-step18000-transfer\$Name"
$AtlasModel = "root@${AtlasEntry}:/tmp/nero-step18000-relay/$Name"

New-Item -ItemType Directory -Force (Join-Path $ModelRoot "epoch2-step18000.ckpt\checkpoint") | Out-Null
foreach ($File in @("config.py", "SHA256SUMS", $Shard)) {
    $Target = Join-Path $ModelRoot $File
    scp -P $AtlasPort "$AtlasModel/$File" "$Target"
    if ($LASTEXITCODE -ne 0) { throw "下载失败：$File" }
}
```

### 上传到 113

整段可以在新 PowerShell 窗口执行。它重新定义路径，检查三个来源都是文件、权重字节数吻合，再传输。若出现回收站或其他无关文件名，立即按 Ctrl+C。用 113 上的只读列表定位可能已经写入的额外目录，清理前先核对目录归属和内容。

```powershell
$Server = Read-Host "113 SSH 用户与主机"
$Name = "nero-piper-ee-sb-step18000"
$ModelRoot = Join-Path $env:USERPROFILE "Desktop\nero-step18000-transfer\$Name"
$Shard = "epoch2-step18000.ckpt/checkpoint/mp_rank_00_model_states.pt"
$Dest = "/data/hep/panhe/models/$Name"

foreach ($File in @("config.py", "SHA256SUMS", $Shard)) {
    $Source = Join-Path $ModelRoot $File
    if (-not (Test-Path -LiteralPath $Source -PathType Leaf)) { throw "找不到文件：$Source" }
}
if ((Get-Item -LiteralPath (Join-Path $ModelRoot $Shard)).Length -ne 11004891453) {
    throw "权重大小与 Atlas 记录不一致"
}

ssh $Server "mkdir -p '$Dest/epoch2-step18000.ckpt/checkpoint' && df -h '$Dest'"
if ($LASTEXITCODE -ne 0) { throw "113 目标目录检查失败" }
Push-Location -LiteralPath $ModelRoot
try {
    scp .\config.py .\SHA256SUMS "${Server}:$Dest/"
    if ($LASTEXITCODE -ne 0) { throw "配置或校验清单上传失败" }
    scp .\epoch2-step18000.ckpt\checkpoint\mp_rank_00_model_states.pt "${Server}:$Dest/$Shard"
    if ($LASTEXITCODE -ne 0) { throw "权重上传失败" }
} finally {
    Pop-Location
}
ssh $Server "cd '$Dest' && sha256sum -c SHA256SUMS"
if ($LASTEXITCODE -ne 0) { throw "113 模型校验失败" }
```

把第一步生成的 ZIP 放到桌面上的 `nero-step18000-transfer` 目录，再单独传：

```powershell
$Zip = Join-Path $env:USERPROFILE "Desktop\nero-step18000-transfer\nero-piper-step18000-113.zip"
if (-not (Test-Path -LiteralPath $Zip -PathType Leaf)) { throw "找不到部署 ZIP：$Zip" }
scp "$Zip" "${Server}:/data/hep/panhe/"
if ($LASTEXITCODE -ne 0) { throw "ZIP 上传失败" }
```

## 3. 在 113 启动

先看现有端口。已有对应服务时直接探测。准备重建时核对分配的 GPU、实际 Python，并使用独立 tmux：

```bash
cd /data/hep/panhe
ss -ltn 'sport = :6716'
nvidia-smi
WORK=$(mktemp -d /data/hep/panhe/nero-113-deploy-XXXXXX)
unzip -q nero-piper-step18000-113.zip -d "$WORK"
cd "$WORK/nero-piper-step18000-113"
pwd
tmux new -s nero-ee-sb-18000 -c "$PWD"
```

在 tmux 中执行。下面的 `3` 是示例，使用现场已分配且可用的 GPU。默认服务端口为 6716，绑定 `127.0.0.1`。

```bash
CUDA_VISIBLE_DEVICES=3 bash experiments/piper-nero-ee-mix/deploy-step18000/run_113.sh
```

如果现场的解释器有别于默认的 `/data/hep/panhe/xr1/.venv/bin/python`，设置 `XR1_PYTHON_113`。另可用 `XR1_SOURCE_113`、`XR1_PROCESSOR_113`、`XR1_MODEL_113` 指向机器的现场路径。端口冲突时设置 `XR1_PORT_113`，同时将探测命令的端口改为同一值。新运行打印 `Run directory`，应看到其中的 `serve.log` 有 `listening`。tmux 内按 Ctrl+B、松开、按 D 可以保留服务并返回 shell。

## 4. 复查和验证

从 113 上的部署包或仓库根目录执行。解释器用该服务运行时的 Python。

```bash
ss -ltn 'sport = :6716'
(cd /data/hep/panhe/models/nero-piper-ee-sb-step18000 && sha256sum -c SHA256SUMS)
PY=/data/hep/panhe/xr1/.venv/bin/python
PROBE=experiments/piper-nero-ee-mix/deploy-step18000/probe_113.py
"$PY" "$PROBE" --port 6716
```

检查返回了 `nero_ee_sb`、`action_horizon=30`、`action_dim=8`、`model_action_dim=9`、`joint7,gripper`、`front,wrist` 和启用的 Step Flag。严谨的验收还要运行一次录制观测回放：

```bash
"$PY" "$PROBE" --port 6716 --sample /path/to/recorded-obs.npz
```

NPZ 键为 `state`、`front`、`wrist`、`prompt`。其中 `state[8]` 是关节角弧度及米制夹爪，图像是 RGB uint8，`prompt` 是 Unicode 标量。对于仓库客户端生成的正常完整记录，可用以下命令提取相同 chunk 的原有观测。输入目录需同时有 `summary.json`、`chunks.npz` 和保存的两路图像。

```bash
"$PY" - /path/to/existing-nero-run /tmp/nero-recorded-obs.npz 0 <<'PY'
import json
from pathlib import Path
import sys

import numpy as np
from PIL import Image

run, destination = map(Path, sys.argv[1:3])
chunk = int(sys.argv[3])
records = json.loads((run / "summary.json").read_text())["chunks"]
rows = [i for i, row in enumerate(records) if row["chunk"] == chunk]
if len(rows) != 1:
    raise ValueError("expected exactly one record for the requested chunk")
row = rows[0]
with np.load(run / "chunks.npz", allow_pickle=False) as archive:
    states = archive["state"]
    if states.shape != (len(records), 8) or not np.isfinite(states[row]).all():
        raise ValueError("state array does not match summary records")
    state = states[row].astype(np.float32)
images = {}
for view in ("front", "wrist"):
    with Image.open(run / "images" / f"{chunk:03d}_{view}.jpg") as frame:
        images[view] = np.asarray(frame.convert("RGB"))
np.savez_compressed(destination, state=state, prompt=np.asarray(records[row]["prompt_used"]), **images)
PY
```

离线回放应返回有限的 `[30,8]`、Step Flag、IK 和时延。记录检查点、输入标识、实际端口和返回结果。公开仓库保留摘要，原始相机帧和现场日志留在实验室。真机前仍须通过 102 客户端 Dry，特别是当前客户端可能要求 Step Flag 启用时同时配置 Step Prompt 和 step file，见 [当前交接](../../../docs/AI-HANDOFF-2026-12-03-PIPER-EE-SB.md)。

| 现象 | 处理 |
|---|---|
| Atlas SSH 到 113 超时 | 用已验证的 Windows 中转路线，先做两个独立 SSH 连接。 |
| SHA256 失败 | 按相同路径重新传出错文件，再校验。 |
| Strict load key 不匹配或处理器加载失败 | 核对 `config.py` 是否来自同一 run、113 上的 XR1 源和处理器版本。捕获错误原文。 |
| 握手可用、回放 IK 或夹爪检查失败 | 核对输入状态单位、训练统计和 IK 诊断。保留现场限制及错误结果。 |
| 探测超时或连接拒绝 | 在 113 用 `ss` 确认实际端口和绑定，查看对应的 `serve.log`。 |

## 5. 113 服务运维

以下命令在 **113** 执行。步骤只针对 step18000 的独立服务。

### 查看 GPU 和端口

```bash
nvidia-smi --query-gpu=index,name,pci.bus_id,memory.used,memory.free --format=csv
nvidia-smi
ss -ltn 'sport = :6716'
tmux list-panes -t '=nero-ee-sb-18000' -F '#{pane_id} #{pane_current_path} #{pane_current_command}'
```

看 `nvidia-smi` 底部 Processes 表。选择无计算进程、空闲显存足够且已分配给本任务的卡。利用率 0% 的卡仍可能有常驻模型。使用 `CUDA_DEVICE_ORDER=PCI_BUS_ID` 让 CUDA 的物理设备选择与这组机器按 PCI 排列的列表一致。只映射一张物理卡后，进程内使用 `cuda:0`。

### 停止和重新部署

先在测试台结束本模型的测试任务。确认 tmux pane 正在跑 step18000 的服务后：

```bash
tmux attach -t '=nero-ee-sb-18000'
```

在该 pane 里按 **Ctrl+C** 停服务，等待提示符返回，再运行 `ss -ltn 'sport = :6716'`。仅表头表示端口已释放。若只想离开终端并让服务继续，使用 **Ctrl+B** 后按 **D**。

使用原部署包根目录即可重复部署同一 checkpoint。每次启动会重查 SHA256 并创建新的独立运行目录。下面以已获分配的 GPU 3 为例：

```bash
CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=3 \
  bash experiments/piper-nero-ee-mix/deploy-step18000/run_113.sh
```

端口监听后按第 4 节重新握手和 Dry 验证。若需部署另外一份权重，先对照其 checkpoint 结构、训练布局和适配器，再使用对应的模型入口。这个脚本以原混训的 `epoch2-step18000.ckpt` 为固定文件名。其他已有模型可先用端口找到 PID，再读取 `ps -p PID -o pid,user,args` 查实际命令及所属 tmux。

## 6. 接入 102 测试网页

113 的 `127.0.0.1:6716` 通过 SSH 转发到 **102 的 `127.0.0.1:16716`**。打开 102 专用 tmux：

```bash
tmux new-session -A -s nero-ee-sb-tunnel
```

在此会话运行：

```bash
ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 \
  -L 127.0.0.1:16716:127.0.0.1:6716 hep@172.16.11.113
```

密码由 SSH 提示输入。连成功后命令会保持运行。Ctrl+B 后按 D 离开。若转发报错，先核对 102 到 113 的 SSH 连通性、102 的 16716 是否已占用，以及 113 的 6716 是否真的在监听。

### 更新 102 的两份程序

获取 GitHub 上引入测试台预设的提交补丁（提交页 URL 加 `.patch`），文件名保存为 `nero-ee-sb-102.patch`，传到 `/home/panhe/`。从同一版克隆仓库也可用 `git show <commit> > nero-ee-sb-102.patch`。用户预设从现有 JSON 读取，网页会自动补上新模型行，可以保留 102 现场其他预设。

在 102 执行。先复制、检查、编译，成功后才替换。补丁无法匹配时保留现有脚本和错误输出，核对 102 本地改动。

```bash
(
  set -euo pipefail
  cd /home/panhe
  backup=$(mktemp -d /home/panhe/nero-web-backup-XXXXXX)
  stage=$(mktemp -d /home/panhe/nero-web-stage-XXXXXX)
  cp -p nero_vla_web.py nero_vla_client.py "$backup/"
  mkdir -p "$stage/code/collector"
  cp -p "$backup/"*.py "$stage/code/collector/"
  cd "$stage"
  patch=/home/panhe/nero-ee-sb-102.patch
  git apply --check --include=code/collector/nero_vla_web.py --include=code/collector/nero_vla_client.py "$patch"
  git apply --include=code/collector/nero_vla_web.py --include=code/collector/nero_vla_client.py "$patch"
  cd code/collector
  /usr/bin/python3 -m py_compile nero_vla_web.py nero_vla_client.py
  grep -q 'PIPER_EE_SB_PRESET' nero_vla_web.py
  grep -q 'def check_step_controls' nero_vla_client.py
  mv -f nero_vla_client.py nero_vla_web.py /home/panhe/
  printf '原脚本备份：%s\n' "$backup"
)
```

### 重启测试网页与首轮测试

确认测试台当前没有进行中的任务。用以下命令找 8767 及其 pane：

```bash
ss -ltnp 'sport = :8767'
tmux list-panes -a -F '#{session_name}:#{window_index}.#{pane_index} #{pane_id} #{pane_current_command} #{pane_title}'
```

进入已确认运行 `nero_vla_web.py` 的 pane，按 Ctrl+C，然后在同一个 pane 启动：

```bash
/usr/bin/python3 -u /home/panhe/nero_vla_web.py
```

只重启 8767 网页，8766 报告服务保留。刷新网页 → **测试** → 选择 **Piper-EE-SB-18000** → **检查连接**，确认 EE-SB 布局。选已训练的原任务，例如称重或水温，执行 **空跑 dry** 1 块。空跑只读两路 RGB 和当前机械臂状态，记录模型响应且不下发动作。

预设关闭「步骤文本」，沿用训练的整句任务指令。Step Flag 依然由服务预测。受控 Live 时，客户端要求网页写入有效步骤文件，执行到步骤边界后保持并等「本步完成」，再发下一次推理。先确认 Dry 的请求、IK 返回和动作检查均通过，再安排首轮 Live。预设每块最多执行 10 步、放慢 2 倍。
