#!/usr/bin/env bash
set -euo pipefail

here=$(cd -- "$(dirname -- "$0")" && pwd)
base=/mnt/panhe
source_dir="$base/xr1"
launcher="$base/train_nero_piper_ee_sb.sh"
arc="$base/output/nero-piper-ee-sb-retry-20261202-092550"
session=nero-piper-step-flag
if [ "$#" -ne 1 ] || [ -z "${ASCEND_RT_VISIBLE_DEVICES:-}" ]; then
  echo 'Usage: ASCEND_RT_VISIBLE_DEVICES=<allocated IDs> bash train_atlas.sh /path/to/review.tsv' >&2
  exit 2
fi
[[ "$ASCEND_RT_VISIBLE_DEVICES" =~ ^[0-9]+(,[0-9]+)*$ ]]

for existing in "$session" nero-step-prompt-formal; do
  if tmux has-session -t "=$existing" 2>/dev/null; then
    printf 'Atlas training session already running: %s\n' "$existing" >&2
    exit 1
  fi
done

weights=$(find "$arc" -type f -path '*/epoch2-step18000.ckpt/checkpoint/mp_rank_00_model_states.pt' -print -quit)
test -s "$weights"
grep -Fq '++data.params.train_datasets.step_prompt=false' "$launcher"
run=$(mktemp -d "$base/output/nero-piper-flag-300.XXXXXX")
manifest="$run/piper-step-flags.json"
python3 "$here/review_flags.py" build --table "$1" --output "$manifest"

mkdir "$run/xr1"
for directory in mibot tools scripts configs; do
  cp -a "$source_dir/$directory" "$run/xr1/"
done
stage=$(realpath "$run/xr1")
python3 "$here/patch_loader.py" "$stage"
touch "$run/startup.log"

tmux new-session -d -s "$session" -c "$stage" \
  env -u XR1_RESUME_CKPT \
  ASCEND_RT_VISIBLE_DEVICES="$ASCEND_RT_VISIBLE_DEVICES" \
  XR1_DIR="$stage" XR1_CHECK_ONLY=0 XR1_ALLOW_TRAINING=1 XR1_MASTER_PORT=29755 \
  XR1_OUTPUT_ROOT="$run/train" XR1_EXP_NAME=nero-piper-step-flag-300 \
  XR1_DISABLE_CHECKPOINTS=0 XR1_SAVE_TOP_K=1 \
  XR1_MAX_STEPS_OVERRIDE=300 XR1_SAVE_INTERVAL=100 \
  XR1_BATCH_SIZE="${XR1_BATCH_SIZE:-10}" XR1_ACCUMULATE_GRAD_BATCHES=1 \
  PIPER_FLAG_LOG="$run/startup.log" \
  bash -c 'set -o pipefail; "$@" 2>&1 | tee "$PIPER_FLAG_LOG"' bash \
  bash "$launcher" \
  "model.params.pretrained=$weights" \
  "++data.params.train_datasets.piper_step_flag_manifest=$manifest" \
  trainer.scheduler.params.num_warmup_steps=30 \
  trainer.scheduler.params.max_lr=3e-6
printf '会话 %s\n训练目录 %s\n跟踪日志 tail -n 80 -F %s\n' "$session" "$run" "$run/startup.log"
