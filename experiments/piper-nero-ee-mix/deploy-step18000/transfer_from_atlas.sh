#!/usr/bin/env bash
set -euo pipefail

id=nero-piper-ee-sb-retry-20261202-092550
source_dir=${XR1_ATLAS_MODEL_DIR:-/mnt/panhe/output/$id/project_xr1-910c-joint-full/$id}
target=${XR1_113_SSH:-hep@172.16.11.113}
dest=/data/hep/panhe/models/nero-piper-ee-sb-step18000
shard=epoch2-step18000.ckpt/checkpoint/mp_rank_00_model_states.pt
cd "$source_dir"
[[ -s config.py && -s "$shard" ]] || {
  echo "Missing exact config.py or model state under $source_dir." >&2; exit 2;
}
[[ $(stat -c %s "$shard") == 11004891453 ]] || {
  echo "The model state size differs from the reported step18000 checkpoint." >&2; exit 2;
}
ssh -o ConnectTimeout=10 "$target" "mkdir -p '$dest' && df -h '$dest'"
rsync -rtR --partial --info=progress2 -e 'ssh -o ConnectTimeout=10' \
  ./config.py "./$shard" "$target:$dest/"
sha256sum config.py "$shard" | ssh "$target" "cd '$dest' && sha256sum -c - && sha256sum config.py '$shard' > SHA256SUMS"
