# Piper EE-SB 6719 加速候选与 102 接入

记录日期为 2026-12-05（UTC+8）。6719 使用原混训 `epoch2-step18000.ckpt` 和 6718 的 IK、夹爪修复。加速只替换 Qwen3-VL 视觉 patch embedding 的 `Conv3d` 前向。项目负责人确认 6719 健康检查通过，102 网页经 SSH 转发可以连通。6719 的完整实机结果和收益仍待记录。

## 实测瓶颈与数值差异

113 上在同一进程、同一 GPU、同一份称重观测（`20261205_104815` 的第 0 块）下加载同一份模型权重。每种实现先暖机一次，再对三个相同随机种子计时。GPU 同步用于区分视觉 patch 与总推理时间。输入包含 front/wrist 各 `480×640` 的画面、当时的机器人状态和整句称重指令。

| 指标 | 6718 路径 | 视觉加速路径 |
|---|---:|---:|
| 单块推理中位 (s) | 9.122 | 0.340 |
| 视觉 patch 中位 (s) | 8.7652 | 约 0.0001 |
| IK (ms) | 26.8–27.7 | 26.7–27.7 |

在该输入上，视觉 patch 占原推理中位时长约 96%，加速后单块推理约快 26.8 倍。M5 的既有加速函数检查卷积核与步长等约束并比较中间结果，该轮算子自检的相对误差为 `5.32e-03`，6719 启动自检为 `5.24e-03`。动作输出仍有舍入差异：

| 随机种子 | 最大单关节目标差 (°) | 最大夹爪目标差 (mm) | Step Flag 边界 |
|---:|---:|---:|---|
| 2027 | 0.2142 | 0.1953 | 两边均未触发 |
| 2028 | 0.2495 | 0.3906 | 两边均未触发 |
| 2029 | 0.2443 | 0.1953 | 两边均未触发 |

此对照验证了单块推理速度。下一次离线复测可用同一轮的第 3 块，它曾在索引 12 触发边界。比较 Step Flag、合爪时机和关键帧 TCP 误差。随后以相同起始姿态、摆位、30 步每块和 1 倍速在 6718/6719 上对照称重。若离线输出接近而真机对位表现不同，再单独检查捕获观测、执行和步间确认的时序。整轮时间仍包括实际运动和人工确认。

## 重建 113 的 6719 服务

使用 [6718 交接](AI-HANDOFF-2026-12-05-PIPER-EE-SB-6718.md#重建候选与核对证据) 已核对的 staging。`XR1_RUN` 为含 `scripts/serve_ee_sb_ik_candidate.py` 的运行根目录，`REPO` 为此仓库检出目录。选定获分配的空闲卡，设置 `GPU_UUID`，先确认 6719 无监听。可在专用 tmux 会话执行：

~~~bash
(
  set -euo pipefail
  test -n "$GPU_UUID"
  test -z "$(ss -H -ltn 'sport = :6719')"
  cd "$XR1_RUN"
  export PYTHONPATH="$XR1_RUN:$XR1_RUN/scripts"
  export CUDA_VISIBLE_DEVICES="$GPU_UUID"
  export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 XR1_DEVICE_TYPE=cuda
  /data/hep/panhe/xr1/.venv/bin/python -u \
    "$REPO/experiments/piper-nero-ee-mix/deploy-step18000/serve_ee_sb_fast.py" \
    --model /data/hep/panhe/models/nero-piper-ee-sb-step18000 \
    --checkpoint epoch2-step18000.ckpt \
    --processor /data/hep/panhe/Qwen3-VL-4B-Instruct \
    --host 127.0.0.1 --device cuda:0 --port 6719 \
    2>&1 | tee serve_6719.log
)
~~~

启动器从仓库的 M5 辅助文件加载视觉补丁，复用该函数的数值检查。需要使用 113 上核对过的版本时，通过 `NERO_M5_FAST_SOURCE` 指向其 `serve_fast.py`。健康检查后，按 [原部署手册](../experiments/piper-nero-ee-mix/deploy-step18000/README.md#4-复查和验证) 的探针分别验证 6718 和 6719 握手及录制观测回放。

## 更新 102 网页预设

| 预设名 | 102 端访问 | 113 转发目标 | 配置 |
|---|---|---|---|
| `Piper-EE-SB-18000-IK0` | `127.0.0.1:6718` | `127.0.0.1:6718` | 每块 30 步、1 倍速、步骤文本关、绝对夹爪 |
| `Piper-EE-SB-18000-FAST` | `127.0.0.1:6719` | `127.0.0.1:6719` | 每块 30 步、1 倍速、步骤文本关、绝对夹爪 |

102 的预设是本机转发地址。若 6719 转发缺失，在 102 运行：

~~~bash
ssh -fNT -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 \
  -L 127.0.0.1:6719:127.0.0.1:6719 hep@172.16.11.113
curl --noproxy '*' -fsS --max-time 5 http://127.0.0.1:6719/healthz
~~~

在 102 使用仓库 [预设安装脚本](../code/collector/install_piper_ee_sb_presets.py)，将仓库的 [网页源码](../code/collector/nero_vla_web.py) 作为预设定义输入。现有 8767 进程每次读取 `/api/plan` 时都会重新读预设 JSON，所以这两个按钮可以热更新。脚本只写 `~/nero_vla_presets.json`，备份旧文件、更新两条同名候选并保留其他预设，最后从 8767 验证。请先保存页面里尚未提交的预设编辑。

~~~bash
/usr/bin/python3 "$REPO/code/collector/install_piper_ee_sb_presets.py" \
  --web-source "$REPO/code/collector/nero_vla_web.py"
~~~

脚本打印两条预设后，刷新测试台，选择 FAST 并点「检查连接」。先做一块 Dry，再安排授权的 Live 对照。边界人工确认与 6718 一致。
