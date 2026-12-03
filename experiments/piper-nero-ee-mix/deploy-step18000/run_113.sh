#!/usr/bin/env bash
set -euo pipefail

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
base=/data/hep/panhe
live=${XR1_SOURCE_113:-$base/xr1}
processor=${XR1_PROCESSOR_113:-$base/Qwen3-VL-4B-Instruct}
model=${XR1_MODEL_113:-$base/models/nero-piper-ee-sb-step18000}
py=${XR1_PYTHON_113:-$live/.venv/bin/python}
checkpoint=epoch2-step18000.ckpt
port=${XR1_PORT_113:-6716}
bind_host=${XR1_BIND_113:-127.0.0.1}

: "${CUDA_VISIBLE_DEVICES:?Set CUDA_VISIBLE_DEVICES to the allocated physical GPU ID}"
[[ "$CUDA_VISIBLE_DEVICES" =~ ^[0-9]+$ ]] || { echo "Expected one GPU ID." >&2; exit 2; }
[[ -x "$py" && -s "$model/config.py" && -s "$model/$checkpoint/checkpoint/mp_rank_00_model_states.pt" ]] || {
  echo "Missing Python, config.py, or checkpoint shard under $model/$checkpoint." >&2; exit 2;
}
[[ -z $(ss -H -ltn "sport = :$port") ]] || { echo "Port $port is occupied." >&2; exit 2; }
(
  cd "$model"
  sha256sum -c SHA256SUMS
)
run=$(mktemp -d "$base/nero-ee-sb-113-run-XXXXXX")
echo "Run directory: $run"
"$py" "$here/stage_113.py" --live "$live" --target "$run/xr1" --processor "$processor"
cd "$run/xr1"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 XR1_DEVICE_TYPE=cuda
export PYTHONPATH="$PWD"
"$py" scripts/serve_ee_sb.py --model "$model" --checkpoint "$checkpoint" \
  --host "$bind_host" --device cuda:0 --port "$port" --processor "$processor" 2>&1 | tee "$run/serve.log"
