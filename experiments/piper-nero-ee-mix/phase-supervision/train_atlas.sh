#!/usr/bin/env bash
set -euo pipefail

mode=${1:-check}
case "$mode" in
  check|smoke|train) ;;
  *) echo "Usage: bash train_atlas.sh [check|smoke|train]" >&2; exit 2 ;;
esac

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source_dir=${XR1_ATLAS_SOURCE:-/mnt/panhe/xr1}
output_parent=${XR1_PHASE_OUTPUT_PARENT:-/mnt/panhe/output}
launcher=${XR1_ATLAS_LAUNCHER:-/mnt/panhe/train_nero_piper_ee_sb.sh}
data_name=${XR1_DATA_CONFIG:-nero3_piper_ee_sb_20261125}
model_name=${XR1_MODEL_CONFIG:-posttrain_nero_ee_sb_full}
python_bin="/mnt/panhe/xr1/.venv-piper-ef/bin/python"
config="$source_dir/configs/data/$data_name.yaml"
manifest=${XR1_PHASE_MANIFEST:-}

[[ -x "$python_bin" && -r "$launcher" && -r "$config" ]] || {
  echo "Required Atlas Python, launcher or data config is missing." >&2; exit 2;
}
grep -Fq '"$@"' "$launcher" || {
  echo "The Atlas launcher must forward Hydra overrides." >&2; exit 2;
}
grep -Fq 'export XR1_PYTHON=/mnt/panhe/xr1/.venv-piper-ef/bin/python' "$launcher" || {
  echo "Verify the Atlas launcher Python contract before running this experiment." >&2; exit 2;
}
if [[ -n "$manifest" ]]; then
  manifest=$(realpath -e -- "$manifest")
fi

# This is a matched eight-device experiment. Request only the devices assigned to this job.
if [[ "$mode" != check ]]; then
  : "${ASCEND_RT_VISIBLE_DEVICES:?Set this to the eight logical NPU IDs assigned to your job}"
  if ! [[ "$ASCEND_RT_VISIBLE_DEVICES" =~ ^[0-9]+(,[0-9]+){7}$ ]]; then
    echo "Expected eight comma-separated logical NPU IDs." >&2; exit 2
  fi
  unique_devices=$(tr ',' '\n' <<< "$ASCEND_RT_VISIBLE_DEVICES" | sort -un | wc -l)
  [[ "$unique_devices" == 8 ]] || { echo "NPU list has duplicate IDs." >&2; exit 2; }
  npu-smi info
fi

run_root=$(mktemp -d "$output_parent/piper-phase-$(date +%Y%m%d-%H%M%S)-XXXXXX")
echo "Run directory: $run_root"
runtime="$run_root/xr1-runtime"
"$python_bin" "$here/prepare.py" --source "$source_dir" --destination "$runtime"
cp -- "$launcher" "$run_root/atlas-launcher.sh"
cp -- "$here/"{phase_supervision.py,audit.py,prepare.py,train_atlas.sh} "$run_root/"
sha256sum "$runtime/configs/data/$data_name.yaml" \
    "$runtime/configs/model/$model_name.yaml" "$run_root/atlas-launcher.sh" \
    "$run_root/phase_supervision.py" > "$run_root/inputs.sha256"

manifest_arg=()
overrides=(++data.params.train_datasets.piper_phase_supervision=true)
if [[ -n "$manifest" ]]; then
  cp -- "$manifest" "$run_root/manual-phases.json"
  manifest_arg=(--manifest "$run_root/manual-phases.json")
  overrides+=("++data.params.train_datasets.piper_phase_manifest=$run_root/manual-phases.json")
  sha256sum "$run_root/manual-phases.json" >> "$run_root/inputs.sha256"
fi
"$python_bin" "$here/audit.py" --config "$runtime/configs/data/$data_name.yaml" \
    "${manifest_arg[@]}" | tee "$run_root/phase-audit.json"
if [[ "$mode" == check ]]; then
  exit 0
fi

# Use env in each child so old resume or checkpoint controls cannot leak in.
run_training() {
  env -u XR1_RESUME_CKPT -u XR1_SAVE_EPOCHS -u XR1_SAVE_TOP_K -u XR1_MAX_STEPS_OVERRIDE -u XR1_CKPT_PATH \
    XR1_DIR="$runtime" XR1_DATA_CONFIG="$data_name" XR1_MODEL_CONFIG="$model_name" \
    XR1_CHECK_ONLY=0 XR1_ALLOW_TRAINING=1 XR1_DISABLE_CHECKPOINTS=0 \
    XR1_BATCH_SIZE=10 XR1_ACCUMULATE_GRAD_BATCHES=1 XR1_MASTER_PORT="${XR1_PHASE_PORT:-29743}" \
    "$@"
}

# JsonDataset indexing does not require model initialization.
(
  cd "$runtime"
  export PYTHONPATH="$runtime${PYTHONPATH:+:$PYTHONPATH}"
  if [[ "$mode" == train ]]; then
    XR1_ROOT="$runtime" "$python_bin" "$here/../validation/validate_runtime_dataset.py" \
        --config "$config" --mode epoch | tee "$run_root/epoch-plan.log"
  fi
  XR1_ROOT="$runtime" "$python_bin" "$here/../validation/validate_runtime_dataset.py" \
      --config "$config" --mode smoke | tee "$run_root/smoke-plan.log"
)

run_training XR1_EXP_NAME=piper-phase-smoke XR1_OUTPUT_ROOT="$run_root/smoke" \
    XR1_MAX_STEPS_OVERRIDE=3 XR1_SAVE_INTERVAL=3 bash "$run_root/atlas-launcher.sh" "${overrides[@]}"
grep -Eq 'max_steps[[:space:]]*=[[:space:]]*3[^0-9].*reached' "$run_root/smoke.log" || {
  echo "The smoke log did not confirm max_steps=3 was reached: $run_root/smoke.log" >&2; exit 1;
}
find "$run_root/smoke" -type f -name '*model_states.pt' -size +0c -print -quit \
  | grep -q . || { echo "Smoke produced no DeepSpeed model state file." >&2; exit 1; }
if [[ "$mode" == smoke ]]; then
  exit 0
fi

run_training XR1_EXP_NAME=piper-phase-supervision XR1_OUTPUT_ROOT="$run_root/formal" \
    XR1_EPOCHS=3 XR1_MAX_STEPS=18246 XR1_SAVE_EPOCHS=3 XR1_SAVE_INTERVAL=1000 \
    bash "$run_root/atlas-launcher.sh" "${overrides[@]}"

find "$run_root/formal" -type f -name '*model_states.pt' -size +0c -print -quit \
  | grep -q . || { echo "Formal training returned without a DeepSpeed model state file." >&2; exit 1; }
echo "Formal checkpoint files are under $run_root/formal"
