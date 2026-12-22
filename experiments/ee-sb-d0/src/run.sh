#!/usr/bin/env bash
set -eo pipefail
umask 077
home=$(cd "$(dirname "$0")" && pwd)
cd "$home"
mode=${1:-help}
src=${XR1_DIR:-/mnt/panhe/xr1}
py=${XR1_PYTHON:-$src/.venv-piper-ef/bin/python}
vlm=${XR1_BASE_VLM:-/mnt/wzh/checkpoints/Qwen3-VL-4B-Instruct}
name=nero-piper-ee-sb-retry-20261202-092550
shard=${NERO_INIT_SHARD:-/mnt/panhe/output/$name/project_xr1-910c-joint-full/$name/epoch2-step18000.ckpt/checkpoint/mp_rank_00_model_states.pt}
cache="$home/cache"
stage="$home/work"
case "$mode" in
 stage) "$py" -B stage.py "$src" "$stage"; exit;;
 cache) "$py" -B cache.py reviewed.csv "$cache"; exit;;
 smoke) steps=3; interval=3; warmup=1;;
 train) steps=${D0_STEPS:-1000}; interval=${D0_INTERVAL:-250}; warmup=${D0_WARMUP:-50};;
 *) echo 'bash run.sh stage | cache | smoke | train'; exit 2;;
esac
devices=${ASCEND_RT_VISIBLE_DEVICES:?Set assigned NPU IDs}
[[ $devices =~ ^[0-9]+(,[0-9]+)*$ ]] || exit 2
IFS=, read -r -a ids <<< "$devices"
[[ $(printf '%s\n' "${ids[@]}" | sort -u | wc -l) -eq ${#ids[@]} ]] || exit 2
[[ $steps =~ ^[1-9][0-9]*$ && $interval =~ ^[1-9][0-9]*$ && $warmup =~ ^[0-9]+$ ]] || exit 2
((steps%interval==0 && warmup<steps)) || exit 2
batch=${D0_BATCH:-2}
[[ $batch =~ ^[1-9][0-9]*$ ]] || exit 2
for f in "$cache/READY" "$stage/tools/train.py" "$shard" "$vlm/config.json" "$py"; do
  [[ -s $f ]] || { echo "missing $f"; exit 2; }
done
signature=$({ echo "$devices $batch $vlm"; stat -Lc '%n %s %Y' "$shard"; sha256sum run.sh "$cache/mapping.csv"; find "$stage/mibot" "$stage/tools" "$stage/configs" -type f \( -name '*.py' -o -name '*.yaml' \) -print0 | sort -z | xargs -0 sha256sum; } | sha256sum | cut -d' ' -f1)
if [[ $mode == train ]]; then
  [[ -f smoke.ok && $(cat smoke.ok) == "$signature" ]] || { echo 'Run matching smoke first'; exit 2; }
  [[ -n $(find "$cache/val" -name '*.json' -print -quit) ]] || { echo 'No held-out episodes'; exit 2; }
fi
source "${XR1_CANN_SETUP:-/usr/local/Ascend/cann-9.0.0/set_env.sh}"
cd "$stage"
run=$(mktemp -d "$home/$mode-XXXXXXXX")
echo "Run $run"
unset XR1_CKPT_PATH XR1_RESUME_CKPT XR1_SAVE_EPOCHS
export PYTHONPATH="$stage:$src${PYTHONPATH:+:$PYTHONPATH}"
export ASCEND_RT_VISIBLE_DEVICES="$devices" XR1_DEVICE_TYPE=npu XR1_BASE_VLM="$vlm"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TOKENIZERS_PARALLELISM=false
export TASK_QUEUE_ENABLE=0 TORCH_CPP_LOG_LEVEL=ERROR TE_PARALLEL_COMPILER=16
export MAX_COMPILE_CORE_NUMBER=8 CPU_AFFINITY_CONF=2 MAX_LENGTH=20000
export XR1_NUM_WORKERS=2 XR1_DISABLE_CHECKPOINTS=0 XR1_SAVE_TOP_K=1
export WANDB_MODE=offline WANDB_DIR="$run" XR1_WANDB_SAVE_DIR="$run"
"$py" -m torch.distributed.run --standalone --nnodes=1 --nproc_per_node="${#ids[@]}" tools/train.py \
 data=nero3_piper_ee_sb_20261125 model=posttrain_nero_ee_sb_full trainer=deepspeed_npu_bf16_zero2 \
 "model.params.pretrained=$shard" "model.params.model.vlm_config_path=$vlm" \
 "data.params.train_datasets.paths=['$cache/train']" \
 ++data.params.train_datasets.step_prompt=false ++data.params.train_datasets.step_merge23=false \
 ++data.params.finite_epoch=false "data.params.train_datasets.batch_size=$batch" \
 "trainer.max_steps=$steps" "trainer.save_interval=$interval" trainer.accumulate_grad_batches=1 \
 "trainer.scheduler.params.num_warmup_steps=$warmup" trainer.scheduler.params.warmup_lr_start=2e-7 \
 trainer.scheduler.params.max_lr=1e-5 trainer.scheduler.params.min_lr=2e-7 \
 trainer.ckpt_path=null "trainer.exp_name=d0-$mode" "trainer.default_root_dir=$run/output" 2>&1 | tee "$run/train.log"
weight=$(find "$run/output" -type f -path "*/epoch*-step$steps.ckpt/*/mp_rank_00_model_states.pt" -size +0c -print -quit)
[[ -n "$weight" ]] || { echo 'No final checkpoint'; exit 1; }
grep -Eq "max_steps[[:space:]]*=[[:space:]]*$steps[^0-9].*reached" "$run/train.log"
"$py" - "$run/train.log" <<'PY'
import math,re,sys
log=open(sys.argv[1],errors='replace').read()
rows=re.findall(r'D0 gradient[ \t]+(\d+)[ \t]+([^\s]+)',log)
print("D0 gradient records",rows[:10],flush=True)
if 'D0 gradient' not in log:
    print('No gradient log. Require nonzero zero-initialized depth projection in verify.py')
    sys.exit(0)
if len(rows)!=log.count('D0 gradient'): raise SystemExit('Malformed D0 gradient record')
try: a=[float(v) for _,v in rows]
except ValueError: raise SystemExit('Malformed D0 gradient record. Inspect train.log for interleaved output')
if not all(map(math.isfinite,a)): raise SystemExit('Non-finite D0 gradient')
if min(a)<0 or max(a)<=0: raise SystemExit('No valid positive D0 gradient norm')
PY
"$py" "$home/verify.py" "$weight"
if [[ $mode == smoke ]]; then echo "$signature" > "$home/smoke.ok"; fi
echo "checkpoint $weight"
