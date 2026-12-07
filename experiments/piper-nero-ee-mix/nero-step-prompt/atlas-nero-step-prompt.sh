#!/usr/bin/env bash
set -euo pipefail

mode=${1:-check}
case "$mode" in
  check|smoke|train) ;;
  -h|--help)
    cat <<'HELP'
用法
  bash atlas-nero-step-prompt.sh check
  ASCEND_RT_VISIBLE_DEVICES=<已分配的逻辑设备ID> bash atlas-nero-step-prompt.sh smoke
  ASCEND_RT_VISIBLE_DEVICES=<同一组设备ID> bash atlas-nero-step-prompt.sh train

check 只检查路径、轨迹和配置，并显示 NPU 状态。
smoke 在新目录里准备训练清单，跑 3 个 optimizer steps 并保存 checkpoint。
train 需要同一组配置的 smoke 通过，从 step18000 重新初始化并正式微调。

可覆盖的环境变量
  XR1_DIR XR1_PYTHON XR1_CANN_SETUP XR1_BASE_VLM
  NERO_DATA NERO_INIT_SHARD NERO_SOURCE_CONFIG NERO_OUTPUT_PARENT
  NERO_BATCH_SIZE NERO_ACCUMULATION NERO_WORKERS NERO_TRAIN_STEPS NERO_SAVE_INTERVAL
HELP
    exit 0 ;;
  *) printf '未知模式 %s，请运行 --help\n' "$mode" >&2; exit 2 ;;
esac
[[ $# -le 1 ]] || { printf '只接收一个模式参数。\n' >&2; exit 2; }

root=${XR1_DIR:-/mnt/panhe/xr1}
python_bin=${XR1_PYTHON:-$root/.venv-piper-ef/bin/python}
cann_setup=${XR1_CANN_SETUP:-/usr/local/Ascend/cann-9.0.0/set_env.sh}
vlm=${XR1_BASE_VLM:-/mnt/wzh/checkpoints/Qwen3-VL-4B-Instruct}
mixed_name=nero-piper-ee-sb-retry-20261202-092550
mixed_run="/mnt/panhe/output/$mixed_name/project_xr1-910c-joint-full/$mixed_name"
shard=${NERO_INIT_SHARD:-$mixed_run/epoch2-step18000.ckpt/checkpoint/mp_rank_00_model_states.pt}
source_config=${NERO_SOURCE_CONFIG:-$mixed_run/config.py}
nero_data=${NERO_DATA:-/mnt/panhe/dataset/xr1_ee_sb_mix_20261125/nero_r1}
output_parent=${NERO_OUTPUT_PARENT:-/mnt/panhe/output}
data_name=nero3_piper_ee_sb_20261125
model_name=posttrain_nero_ee_sb_full
data_config="$root/configs/data/$data_name.yaml"
model_config="$root/configs/model/$model_name.yaml"
trainer_config="$root/configs/trainer/deepspeed_npu_bf16_zero2.yaml"

batch_size=${NERO_BATCH_SIZE:-4}
accumulation=${NERO_ACCUMULATION:-1}
workers=${NERO_WORKERS:-4}
train_steps=${NERO_TRAIN_STEPS:-1000}
save_interval=${NERO_SAVE_INTERVAL:-250}
devices=${ASCEND_RT_VISIBLE_DEVICES:-}

fail() { printf '%s\n' "$*" >&2; exit 2; }
[[ -x "$python_bin" ]] || fail "找不到 Atlas Python：$python_bin"
[[ -d "$nero_data" ]] || fail "找不到 NERO 数据：$nero_data"
for required in "$cann_setup" "$vlm/config.json" "$source_config" "$shard" \
    "$data_config" "$model_config" "$trainer_config" "$root/tools/train.py" \
    "$root/mibot/utils/nero_steps.py" "$root/mibot/data/datasets/json_dataset.py" \
    "$root/mibot/data/collate/custom_collate.py"; do
  [[ -s "$required" ]] || fail "找不到所需文件：$required"
done
if [[ -z ${NERO_INIT_SHARD:-} ]]; then
  [[ $(stat -Lc '%s' "$shard") == 11004891453 ]] || fail "step18000 文件大小与原训练记录不符。"
fi

for value in "$batch_size" "$accumulation" "$train_steps" "$save_interval"; do
  [[ "$value" =~ ^[1-9][0-9]*$ ]] || fail "训练参数必须是正整数：$value"
done
[[ "$workers" =~ ^(0|[1-9][0-9]*)$ ]] || fail "NERO_WORKERS 必须是非负整数。"
(( train_steps % save_interval == 0 )) || fail "正式步数须为保存间隔的倍数，确保最后一步有 checkpoint。"

printf '主机 %s\nXR1 %s\n权重 %s\nNERO 数据 %s\n' "$(hostname)" "$root" "$shard" "$nero_data"
run_dir=
if [[ "$mode" != check ]]; then
  [[ "$devices" =~ ^(0|[1-9][0-9]*)(,(0|[1-9][0-9]*))*$ ]] \
    || fail "请将 ASCEND_RT_VISIBLE_DEVICES 设为已分配的逻辑 NPU ID。"
  IFS=, read -r -a npu_ids <<< "$devices"
  export ASCEND_RT_VISIBLE_DEVICES="$devices"
  unique_ids=$(printf '%s\n' "${npu_ids[@]}" | sort -u | wc -l)
  [[ "$unique_ids" -eq "${#npu_ids[@]}" ]] || fail "分配列表含重复 NPU ID。"
  command -v npu-smi >/dev/null || fail "当前主机找不到 npu-smi。"
  npu-smi info
  [[ -d "$output_parent" && -w "$output_parent" ]] || fail "输出目录不可写：$output_parent"
  run_dir=$(mktemp -d "$output_parent/nero-eesb-step-$mode-$(date +%Y%m%d-%H%M%S)-XXXXXX")
  printf '运行目录 %s\n' "$run_dir"
elif command -v npu-smi >/dev/null; then
  npu-smi info
fi

# CANN's environment script reads optional variables that may be unset.
set +u
source "$cann_setup"
set -u

cd "$root"
export PYTHONPATH="$root${PYTHONPATH:+:$PYTHONPATH}"
export XR1_DEVICE_TYPE=npu
# CustomCollate reads the processor path from the environment. The Hydra override
# below sets the model config path separately.
export XR1_BASE_VLM="$vlm"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TOKENIZERS_PARALLELISM=false
export TASK_QUEUE_ENABLE=0 TORCH_CPP_LOG_LEVEL=ERROR TE_PARALLEL_COMPILER=16
export MAX_COMPILE_CORE_NUMBER=8 CPU_AFFINITY_CONF=2 MAX_LENGTH=20000

"$python_bin" - "$mode" "$run_dir" "$nero_data" "$data_config" "$model_config" \
    "$source_config" "$shard" "$devices" "$batch_size" "$accumulation" "$workers" "$vlm" <<'PY'
import hashlib
import glob
import json
import runpy
import sys
from collections import Counter, defaultdict
from pathlib import Path

import yaml

(
    mode, output, data_path, data_yaml, model_yaml, resolved_config, shard,
    devices, batch, accumulate, workers, vlm,
) = sys.argv[1:]
data_root = Path(data_path).resolve()
data = yaml.safe_load(Path(data_yaml).read_text())["data"]["params"]["train_datasets"]
model = yaml.safe_load(Path(model_yaml).read_text())["model"]["params"]["model"]
original = runpy.run_path(resolved_config)
old_data = original["data"]["params"]["train_datasets"]
old_model = original["model"]["params"]["model"]
for name in ("action_layout", "action_length", "gripper_absolute", "mean", "std", "q01", "q99"):
    if data[name] != old_data[name]:
        raise SystemExit(f"当前数据配置与 step18000 的已解析配置不一致：{name}")
if data["action_layout"] != "nero_ee_sb" or data["action_length"] != 30:
    raise SystemExit("当前配置不是 30 帧 nero_ee_sb。")
if model["action_layout"] != "nero_ee_sb" or model.get("vlm_lora") != old_model.get("vlm_lora"):
    raise SystemExit("请核对当前模型的动作布局及 LoRA 状态。")

from mibot.data.collate.custom_collate import CustomCollate

print(f"离线检查 processor 和 tokenizer：{vlm}", flush=True)
CustomCollate()
print("离线 processor 检查通过。", flush=True)

step_module = runpy.run_path("mibot/utils/nero_steps.py")
task_key = step_module["task_key"]
step_text_for_frame = step_module["step_text_for_frame"]
by_task = defaultdict(list)
skipped = Counter()
seen = set()
for filename in sorted(glob.glob(str(data_root / "**" / "*.json"), recursive=True)):
    path = Path(filename)
    physical = path.resolve()
    if physical in seen:
        continue
    seen.add(physical)
    episode = json.loads(path.read_text())
    source = episode.get("source") or {}
    name = str(source.get("dataset", "")).lower()
    if any(marker in name or marker in path.parent.name.lower()
           for marker in ("fail", "prefix")):
        skipped["failed_or_prefix_dataset"] += 1
        continue
    if source.get("success") is False or episode.get("success") is False:
        skipped["explicit_failure"] += 1
        continue
    try:
        task = task_key(name)
    except ValueError:
        skipped["unknown_task"] += 1
        continue

    stages = source.get("step_index")
    frame_count = episode.get("num_frames")
    if not isinstance(stages, list) or len(stages) != frame_count:
        skipped["missing_or_misaligned_steps"] += 1
        continue
    changes = [s for i, s in enumerate(stages) if i == 0 or s != stages[i - 1]]
    if changes != [1, 2, 3, 4] or any(type(s) is not int for s in stages):
        skipped["incomplete_or_unsorted_steps"] += 1
        continue
    prompts = (episode.get("instruction") or {}).get("general") or []
    if not prompts or any(len(p.get("conversations", [])) < 2 for p in prompts):
        skipped["missing_general_prompt"] += 1
        continue
    stage_starts = [stages.index(stage) for stage in changes]
    prompt_examples = [step_text_for_frame(episode, i, False) for i in stage_starts]
    by_task[task].append((path, frame_count, name, prompt_examples, stage_starts))

if not by_task.get("temp") or len(by_task["temp"]) < 2:
    raise SystemExit("至少需要两条有四阶段标注的温度计轨迹，才能单独保留验证轨迹。")

train, holdout = [], []
for task in sorted(by_task):
    rows = sorted(by_task[task], key=lambda row: hashlib.sha256(
        str(row[0].relative_to(data_root)).encode()
    ).hexdigest())
    validation_count = max(1, len(rows) // 10) if len(rows) > 1 else 0
    holdout.extend(rows[:validation_count])
    train.extend(rows[validation_count:])
    print(f"{task}: train={len(rows) - validation_count}, holdout={validation_count}, "
          f"frames={sum(row[1] for row in rows)}")
print(f"排除统计 {dict(skipped)}")
print(f"测水温文本示例 {by_task['temp'][0][3]}")

if mode != "check":
    run = Path(output)
    signature = {
        "data_yaml": hashlib.sha256(Path(data_yaml).read_bytes()).hexdigest(),
        "model_yaml": hashlib.sha256(Path(model_yaml).read_bytes()).hexdigest(),
        "training_code": {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in map(Path, (
                "tools/train.py",
                "mibot/data/collate/custom_collate.py",
                "mibot/data/datasets/json_dataset.py",
                "mibot/models/runner/base_runner.py",
                "mibot/utils/nero_steps.py",
                "configs/trainer/deepspeed_npu_bf16_zero2.yaml",
            ))
        },
        "model_file": str(Path(shard).resolve()),
        "model_mtime_ns": Path(shard).stat().st_mtime_ns,
        "model_bytes": Path(shard).stat().st_size,
        "devices": devices,
        "batch": batch,
        "accumulation": accumulate,
        "workers": workers,
        "vlm": vlm,
        "training_sources": [str(row[0]) for row in train],
        "holdout_sources": [str(row[0]) for row in holdout],
    }
    if mode == "train":
        smoke_dir = next(
            (p for p in sorted(run.parent.glob("nero-eesb-step-smoke-*"), reverse=True)
             if (p / "smoke.ok").is_file()
             and json.loads((p / "training-inputs.json").read_text()) == signature),
            None,
        )
        if smoke_dir is None:
            raise SystemExit("找不到同一组输入、NPU 和 batch 配置通过的 smoke。")
        print(f"已通过预跑 {smoke_dir}")

    (run / "training-inputs.json").write_text(
        json.dumps(signature, ensure_ascii=False, indent=2) + "\n"
    )
    selected = run / "train-json"
    selected.mkdir()
    for index, row in enumerate(train):
        (selected / f"{index:05d}_{row[0].name}").symlink_to(row[0])

    if mode == "smoke":
        from mibot.data.datasets.json_dataset import JsonDataset

        train_sample = next(r for r in train if task_key(r[2]) == "temp")
        data.update(paths=[str(train_sample[0])], step_prompt=True, step_merge23=False, batch_size=1)
        dataset = JsonDataset({"train_datasets": data, "finite_epoch": True})
        index_lookup = {sample["frame_index"]: i for i, sample in enumerate(dataset.samples)}
        start_of_step2 = train_sample[4][1]
        for frame in (0, max(0, start_of_step2 - 1), start_of_step2):
            if frame not in index_lookup:
                # Dwell filtering can remove anchors; use the closest retained frame.
                frame = min(index_lookup, key=lambda anchor: abs(anchor - frame))
            prompt = dataset._prompt(dataset._read_json(str(train_sample[0])), frame)
            conversation = prompt["conversations"][0]["value"]
            expected = step_text_for_frame(dataset._read_json(str(train_sample[0])), frame, False)
            if expected not in conversation:
                raise SystemExit(f"Loader 没有插入步骤文本：{expected}")
            item = dataset[index_lookup[frame]]
            if tuple(item["action"].shape) != (30, 60):
                raise SystemExit("NERO 样本动作形状与 EE-SB 契约不符。")
            steps = item["_diagnostic_sample"]["steps"]
            trajectory = dataset._read_json(str(train_sample[0]))
            labels = trajectory["source"]["step_index"]
            flags = item["action"][:steps, 8].numpy() * (dataset.std[:steps, 8] + 1e-6)
            flags += dataset.mean[:steps, 8]
            expected_flags = [int(target != labels[frame]) for target in labels[frame:frame + steps]]
            if not item["action_mask"][:steps, 8].all() or not (
                abs(flags - expected_flags) < 1e-5
            ).all():
                raise SystemExit("NERO 样本的 Step Flag 标签或 mask 与步骤标注不符。")
            print(f"NERO loader 样本帧 {frame}: {expected}")
PY

if [[ "$mode" == check ]]; then
  printf '预检通过。训练开始前请确认你已分配的逻辑 NPU ID。\n'
  exit 0
fi

export ASCEND_RT_VISIBLE_DEVICES="$devices"
unset WORLD_SIZE RANK LOCAL_RANK LOCAL_WORLD_SIZE GROUP_RANK MASTER_ADDR MASTER_PORT
unset XR1_CKPT_PATH XR1_RESUME_CKPT XR1_SAVE_EPOCHS
export XR1_NUM_WORKERS="$workers" XR1_DISABLE_CHECKPOINTS=0 XR1_SAVE_TOP_K=1
export WANDB_MODE=offline WANDB_DIR="$run_dir" XR1_WANDB_SAVE_DIR="$run_dir"

steps=$train_steps
interval=$save_interval
warmup=50
if [[ "$mode" == smoke ]]; then
  steps=3
  interval=3
  warmup=1
elif (( steps <= warmup )); then
  warmup=1
fi

if [[ "$mode" == smoke || "$steps" -ge 2 ]]; then
  printf 'NPU %s，batch/卡 %s，梯度累积 %s，训练步数 %s\n' "$devices" "$batch_size" "$accumulation" "$steps"
else
  fail "正式训练至少需要两步。"
fi

"$python_bin" -m torch.distributed.run --standalone --nnodes=1 \
  --nproc_per_node="${#npu_ids[@]}" tools/train.py \
  "data=$data_name" "model=$model_name" trainer=deepspeed_npu_bf16_zero2 \
  "model.params.pretrained=$shard" "model.params.model.vlm_config_path=$vlm" \
  "data.params.train_datasets.paths=['$run_dir/train-json']" \
  "++data.params.train_datasets.step_prompt=true" \
  "++data.params.train_datasets.step_merge23=false" \
  "++data.params.finite_epoch=false" \
  "data.params.train_datasets.batch_size=$batch_size" \
  "trainer.max_steps=$steps" "trainer.save_interval=$interval" \
  "trainer.accumulate_grad_batches=$accumulation" \
  "trainer.scheduler.params.num_warmup_steps=$warmup" \
  "trainer.scheduler.params.warmup_lr_start=2e-7" \
  "trainer.scheduler.params.max_lr=1e-6" "trainer.scheduler.params.min_lr=2e-7" \
  "trainer.ckpt_path=null" "trainer.exp_name=nero-eesb-step-$mode" \
  "trainer.default_root_dir=$run_dir/output" 2>&1 | tee "$run_dir/train.log"

weight=$(find "$run_dir/output" -type f -path "*/epoch*-step$steps.ckpt/*/mp_rank_00_model_states.pt" \
  -size +0c -print -quit)
[[ -n "$weight" ]] || fail "训练返回，但未找到第 $steps 步的模型权重，请检查 $run_dir/train.log"
grep -Eq "max_steps[[:space:]]*=[[:space:]]*$steps[^0-9].*reached" "$run_dir/train.log" \
  || fail "日志未确认已完成第 $steps 步，请检查 $run_dir/train.log"
if [[ "$mode" == smoke ]]; then
  printf '%s\n' "$weight" > "$run_dir/smoke.ok"
fi
printf '权重 %s\n日志 %s\n' "$weight" "$run_dir/train.log"
