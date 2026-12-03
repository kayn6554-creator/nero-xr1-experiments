"""Stage a private XR1 runtime and instrument both XR1 action losses."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import shutil
from pathlib import Path


HERE = Path(__file__).resolve().parent
DATASET = Path("mibot/data/datasets/json_dataset.py")
MODELS = (Path("mibot/models/VLA/xr1.py"), Path("mibot/models/VLA/XR1.py"))


def replace_once(text, old, new):
    found = text.count(old)
    if found != 1:
        raise ValueError(f"expected one source match, found {found}: {old.strip().splitlines()[0]}")
    return text.replace(old, new, 1)


def patch_dataset(text):
    replacements = [
        ("class JsonDataset(Dataset):",
         "from mibot.utils.phase_supervision import PhaseSupervision\n\n\nclass JsonDataset(Dataset):"),
        ('        data = params["train_datasets"]',
         '        data = params["train_datasets"]\n'
         '        self.phase_supervision = (\n'
         '            PhaseSupervision(data.get("piper_phase_manifest"))\n'
         '            if data.get("piper_phase_supervision", False) else None\n'
         '        )'),
        ('        return {\n            "_diagnostic_sample":',
         '        phase_fields = {}\n'
         '        if self.phase_supervision is not None:\n'
         '            if self.action_layout != "nero_ee_sb":\n'
         '                raise ValueError("phase supervision requires nero_ee_sb")\n'
         '            supervision = self.phase_supervision.sample_weights(\n'
         '                action_mask, sample["file"], frame, steps, is_piper_traj(traj)\n'
         '            )\n'
         '            phase_fields["action_supervision_weight"] = torch.from_numpy(supervision)\n'
         '        return {\n'
         '            **phase_fields,\n'
         '            "_diagnostic_sample":'),
    ]
    for old, new in replacements:
        text = replace_once(text, old, new)
    ast.parse(text)
    return text


def patch_model(text):
    replacements = [
        ('        action_mask = batch.pop("action_mask")',
         '        action_mask = batch.pop("action_mask")\n'
         '        supervision = batch.pop("action_supervision_weight", None)\n'
         '        if self.training and supervision is None:\n'
         '            raise ValueError("phase supervision was dropped before XR1 forward")\n'
         '        if supervision is not None and supervision.shape != action_mask.shape:\n'
         '            raise ValueError("phase supervision and action mask must have the same shape")'),
        ('            choice_mask = batch.pop("vlm_action_mask")',
         '            choice_mask = batch.pop("vlm_action_mask")\n'
         '            choice_weight = None if supervision is None else supervision['
         'torch.arange(supervision.shape[1], device=supervision.device)[None, :]'
         ' < actual_lengths.reshape(-1, 1)]'),
        ('            action_mask = action_mask[:, prefix_length:]',
         '            action_mask = action_mask[:, prefix_length:]\n'
         '            if supervision is not None:\n'
         '                supervision = self._repeat(supervision)[:, prefix_length:]'),
        ('self.compute_flow_loss(pred, target, action_mask, weight)',
         'self.compute_flow_loss(pred, target, action_mask, weight, supervision)'),
        ('action_choice, score_choice, choice_target, choice_mask, actual_lengths',
         'action_choice, score_choice, choice_target, choice_mask, actual_lengths, choice_weight'),
        ('def compute_flow_loss(self, pred, target, action_mask, weight):',
         'def compute_flow_loss(self, pred, target, action_mask, weight, supervision=None):'),
        ('        loss_mse = (F.mse_loss(pred, target, reduction="none") * weight)[action_mask].mean()',
         '        mse = F.mse_loss(pred, target, reduction="none") * weight\n'
         '        if supervision is not None:\n'
         '            supervision = supervision.float()\n'
         '            mse = mse * supervision\n'
         '        loss_mse = mse[action_mask].mean()\n'
         '        if supervision is not None:\n'
         '            # Weight the temporal residual before the spectrum on CUDA and NPU.\n'
         '            # Only attenuate valid channels; preserve baseline padding behavior.\n'
         '            spectral_scale = torch.where(action_mask, supervision, 1.0)\n'
         '            pred, target = pred * spectral_scale, target * spectral_scale'),
        ('def compute_choice_loss(self, action_pred, score_pred, target, mask, actual_lengths):',
         'def compute_choice_loss(self, action_pred, score_pred, target, mask, actual_lengths, supervision=None):'),
        ('            choice_error = absolute_error[sample_mask].reshape(self.n_choices, -1).mean(dim=-1)\n'
         '            choice_index = choice_error.argmin()\n'
         '            action_losses.append(choice_error[choice_index])\n'
         '            score_losses.append(((score_pred[sample_index] - choice_error.detach()) ** 2).mean())',
         '            valid_errors = absolute_error[sample_mask].reshape(self.n_choices, -1)\n'
         '            if supervision is None:\n'
         '                choice_error = valid_errors.mean(dim=-1)\n'
         '                strength = 1.0\n'
         '            else:\n'
         '                sample_weight = supervision[start:end][mask[start:end].bool()].float()\n'
         '                strength = sample_weight.mean()\n'
         '                choice_error = (valid_errors.float() * sample_weight).mean(dim=-1)\n'
         '                choice_error = choice_error / strength.clamp_min(1e-8)\n'
         '            choice_index = choice_error.argmin()\n'
         '            action_losses.append(choice_error[choice_index] * strength)\n'
         '            score_error = (score_pred[sample_index] - choice_error.detach()).square()\n'
         '            score_losses.append(score_error.mean() * strength)'),
    ]
    for old, new in replacements:
        text = replace_once(text, old, new)
    ast.parse(text)
    return text


def stage(source, destination):
    dataset_path = source / DATASET
    model_paths = [path for path in MODELS if (source / path).is_file()]
    if len(model_paths) != 1:
        raise ValueError(f"expected one live XR1 source file, found {model_paths}")
    model_path = model_paths[0]
    imports = (source / "mibot/models/__init__.py").read_text()
    if f"mibot.models.VLA.{model_path.stem}" not in imports:
        raise ValueError(f"cannot establish that {model_path} is the registered XR1 module")
    relative_files = (DATASET, model_path)
    originals = {path: (source / path).read_bytes() for path in relative_files}
    updates = {
        DATASET: patch_dataset(originals[DATASET].decode()),
        model_path: patch_model(originals[model_path].decode()),
    }

    for directory in ("mibot", "tools", "scripts", "configs"):
        if not (source / directory).is_dir():
            raise ValueError(f"missing Atlas tree: {source / directory}")
    destination.mkdir()
    for directory in ("mibot", "tools", "scripts", "configs"):
        shutil.copytree(source / directory, destination / directory, symlinks=True,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for path, content in updates.items():
        target = destination / path
        if target.is_symlink():
            target.unlink()
        target.write_text(content, encoding="utf-8")
    shutil.copy2(HERE / "phase_supervision.py", destination / "mibot/utils/phase_supervision.py")
    hashes = {}
    for path in relative_files:
        hashes[str(path)] = {
            "source_sha256": hashlib.sha256(originals[path]).hexdigest(),
            "staged_sha256": hashlib.sha256((destination / path).read_bytes()).hexdigest(),
        }
    (destination / "phase-source.json").write_text(json.dumps(hashes, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    stage(args.source.resolve(), args.destination.resolve())
