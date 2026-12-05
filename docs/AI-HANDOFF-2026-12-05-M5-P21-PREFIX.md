# M5-P21-Prefix 与 NERO 采集测试台交接

M5-P21-Prefix 是 NERO 七关节单臂的 M5 后训练模型。它从 Phase 1 合并权重继续训练，保留原来的人类示范和模型 rollout，新增 1,768 个真实遥操作成功前缀。比如水温任务到第 3 步入水时失败，允许取失败前已完成的抓取、移到容器上方等动作窗口，窗口在失败阶段开始前结束。训练已在 113 跑完 1,000 步。模型结构、数据证据和 113 部署命令见 [后训练模型说明](https://github.com/kayn6554-creator/nero-xr1-feedback-posttraining/blob/main/handoff/PHASE2_1_PREFIX_20261203.md) 与 [113 部署手册](https://github.com/kayn6554-creator/nero-xr1-feedback-posttraining/blob/main/docs/OPERATIONS.md#phase-21-prefix-部署到-6717)。

## 先分清三个端口

| 机器 | 端口 | 作用 |
| --- | --- | --- |
| 102 | 8767 | 主测试台，切换采集或测试，选择模型并查看空跑结果 |
| 102 | 8766 | 报告和底层采集控制，8767 的采集页面会调用它 |
| 113 | 6717 | M5-P21-Prefix 的目标模型服务端口，是否在线由现场握手确认 |

6713、6714、6715 分别是原 M5、旧 Phase 1、旧 Phase 2 的历史服务端口。Piper 混训 step18000 在 113 用 6716；在 102 的 Piper 预设使用本机隧道端口 16716。旧端口状态各自查看。M5-P21-Prefix 仍使用 M5 的关节空间契约，步骤文本保持开启。Piper EE-SB 使用整句任务指令。

## 仓库和现场网页怎么核对

GitHub 的工作版已包含 `M5-P21-Prefix`。新版网页会读取 `~/nero_vla_presets.json`，当现场文件缺少该名称时补入内置预设。已经存在的同名预设保留其本机设置。在 102 先执行只读检查：

```bash
ss -ltnp '( sport = :8767 or sport = :8766 )'
pgrep -af '[n]ero_vla_web\.py|[n]ero_report_server\.py' || true

curl --noproxy '*' -fsS http://127.0.0.1:8767/api/plan | python3 -c '
import json, sys
s = json.load(sys.stdin)
print("running_web_sha256:", s.get("web_source_sha256", "当前进程未提供源码哈希"))
print("effective_preset:", next((p for p in s["presets"]
    if p["name"] == "M5-P21-Prefix"), "缺少 M5-P21-Prefix"))
'

sha256sum "$HOME"/nero_vla_{web,client}.py
```

在有仓库 clone 的终端取得 GitHub 当前 `main` 的指纹，用来和前面的结果比对：

```bash
(
  set -euo pipefail
  read -r -p 'nero-xr1-experiments clone path: ' REPO
  git -C "$REPO" fetch origin main
  for file in nero_vla_web.py nero_vla_client.py; do
    printf '%s: ' "$file"
    git -C "$REPO" show "FETCH_HEAD:code/collector/$file" | sha256sum
  done
)
```

- `running_web_sha256` 与 GitHub web 指纹一致，且 `effective_preset` 参数正确，才确认网页进程和预设都匹配本版。磁盘上文件一致但进程指纹不同，表示运行进程还没加载该文件。缺少指纹时，优先核对进程和磁盘文件，状态记作待确认。
- 如需同步，先备份和比较 102 当前的 `nero_vla_web.py`、`nero_vla_client.py` 与仓库文件，合入现场独有改动后按 [操作手册](operations-handbook.md) 在空闲时重启 8767 的所属进程。保留现有预设文件、8766 和采集记录。部署后复查同一组命令。现场是否已运行本版目前缺少输出。
- 仅需先做一次空跑时，可以在现有网页手工填写下表。先核对连接和已经加载的权重。

## 如何选择和验证新模型

| 网页设置 | 值 |
| --- | --- |
| 变体名 | `M5-P21-Prefix` |
| 服务器/端口 | 113 的采集网段地址，`6717` |
| 指令带步骤文本 | 开 |
| 每块执行 | 10 步 |
| 放慢 | 2 倍 |
| 夹爪模式 | absolute |
| 首次空跑 | 水温测量，3 个推理块 |

点“检查连接”。预期服务返回 `action_layout=nero_joint_sb`、`action_dim=8`、`action_horizon=30`、`gripper_mode=absolute` 和已启用的 Step Flag / 人工步骤确认。新版网页与客户端检查这个契约。M5 同族 checkpoint 有相同接口，确认 step1000 还要看 113 监听进程的 `--model-dir` 指向 `m5-phase21-prefix-step1000`，以及合并加载日志。

进入“空跑 dry”，确认 3 个动作块返回，核对动作形状、超时及拒绝原因。网页空跑使用 Step 1 的指令和当前观测。它验证接口和数据流，实际对准和入水表现需要另做同场景的分阶段真机对照。

## 新 AI 的查阅顺序

1. 先看本页和后训练模型说明，确认当前任务是部署或评估 M5-P21-Prefix。
2. 113 核对正式权重和 6717 实际服务，102 核对有效预设与运行指纹。
3. 按问题读 [测试台](../code/collector/nero_vla_web.py)、[预设](../code/collector/nero_vla_presets.json) 或 [客户端](../code/collector/nero_vla_client.py)。历史快照留在 `code/snapshots/`。
