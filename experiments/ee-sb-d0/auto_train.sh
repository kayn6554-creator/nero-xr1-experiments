#!/usr/bin/env bash
# Reconstructed wrapper for a NEW prepared workspace only.
set -euo pipefail
umask 077
cd "${D0_WORK:?Set D0_WORK to the new PREPARED directory}"
: "${ASCEND_RT_VISIBLE_DEVICES:?Set the assigned logical device IDs}"
[[ -f cache/READY && -f work/mibot/d0_input.py && -f run.sh ]] || { echo 'Incomplete workspace'; exit 2; }
if compgen -G 'auto_train_*.log' >/dev/null || compgen -G 'train-*/train.log' >/dev/null || compgen -G 'smoke-*/train.log' >/dev/null; then
    echo 'Existing run detected. Inspect logs first. Use a fresh workspace for a new run.'
    exit 2
fi
mkdir .d0-launch || { echo 'Already claimed'; exit 2; }
export D0_BATCH=${D0_BATCH:-8}
export D0_STEPS=${D0_STEPS:-4200}
export D0_INTERVAL=${D0_INTERVAL:-700}
export D0_WARMUP=${D0_WARMUP:-200}
log=auto_train_$(date +%Y%m%d_%H%M%S).log
exec > >(tee -a "$log") 2>&1
trap 'echo "[FAILED] line $LINENO $(date)"' ERR
echo "Devices: $ASCEND_RT_VISIBLE_DEVICES"
echo "Batch: $D0_BATCH"
echo "Steps: $D0_STEPS"
echo "Save interval: $D0_INTERVAL"
echo "Warmup: $D0_WARMUP"
echo "[1/3] Starting Smoke Training"
bash run.sh smoke
echo "[2/3] Smoke Training PASSED"
echo "[3/3] Starting Formal Training"
bash run.sh train
echo "TRAINING COMPLETED"
