"""Stage the NERO EE-SB OpenPI service in a separate inference runtime."""
import argparse
import ast
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
MIX = HERE.parent
ATLAS = MIX / "atlas-export-20261126/xr1_overlay"
ADAPTER = MIX / "source-project-v0.2.0-preview/src/nero_piper_ee/deployment"


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"unexpected training/deployment source: {old.splitlines()[0]}")
    return source.replace(old, new, 1)


def serve_source():
    source = (ROOT / "code/inference-overlay/scripts/serve_openpi_policy.py").read_text()
    source = replace_once(source, 'import msgpack', '''from nero_piper_ee.deployment.nero_ee_sb_server_adapter import (
    build_nero_ee_sb_metadata,
    decode_model_action_for_client,
    pack_request_state_for_model,
)

import msgpack''')
    source = source.replace('"nero_joint_sb", "nero_ee"', '"nero_joint_sb", "nero_ee", "nero_ee_sb"')
    source = replace_once(source, 'action_layout == "nero_joint_sb"', 'action_layout in ("nero_joint_sb", "nero_ee_sb")')
    source = replace_once(source, '        self.action_layout = action_layout', '''        if action_layout != "nero_ee_sb":
            raise ValueError("this isolated service requires an original EE-SB checkpoint")
        self.action_layout = action_layout''')
    source = replace_once(source, '        if action_layout in ("nero_joint", "nero_joint_sb", "nero_ee", "nero_ee_sb"):\n            self.metadata["rtc"]', '''        self.metadata.update(build_nero_ee_sb_metadata(
            action_horizon=int(self.mean.shape[0]),
            step_prompt_enabled=bool(data_cfg.get("step_prompt", False)),
            gripper_absolute=self.gripper_absolute,
            step_flag_threshold=self.step_flag_threshold,
            step_flag_consecutive_frames=self.step_flag_consecutive,
        ))
        if self.mean.shape != (30, 60) or self.q01.shape != (1, 60):
            raise ValueError("expected 30x60 action stats and 1x60 state stats")
        if self.action_mask.shape != (30, 60) or not bool(
            torch.all(self.action_mask[:, :9] == 1) and torch.all(self.action_mask[:, 9:] == 0)
        ):
            raise ValueError("EE-SB inference mask must enable exactly slots 0..8")
        if action_layout in ("nero_joint", "nero_joint_sb", "nero_ee", "nero_ee_sb"):
            self.metadata["rtc"]''')
    source = replace_once(source, '"nero_ee": 8, "piper_left_joint": 7', '"nero_ee": 8, "nero_ee_sb": 8, "piper_left_joint": 7')
    source = replace_once(source, '            packed_state = np.zeros((1, 60), dtype=np.float32)\n            packed_state[0, :8] = state14', '''            packed_state = pack_request_state_for_model(state14)''')
    source = replace_once(source, '        if getattr(self, "action_layout", "") == "nero_ee":', '''        if self.action_layout == "nero_ee_sb":
            output = decode_model_action_for_client(
                delta, state14, data_config={"gripper_absolute": self.gripper_absolute},
                step_flag_threshold=self.step_flag_threshold,
                step_flag_consecutive_frames=self.step_flag_consecutive,
            )
            if np.any((output["actions"][:, 7] < 0.0) | (output["actions"][:, 7] > 0.1)):
                raise ValueError("EE-SB decoded gripper target is outside [0, 0.1] m")
            return dict(output, prompt_used=self.last_prompt)
        if getattr(self, "action_layout", "") == "nero_ee":''')
    return source


def write_code(path, source):
    ast.parse(source)
    if path.is_symlink():
        path.unlink()
    path.write_text(source, encoding="utf-8")


def stage(live, target, processor):
    if not (live / "mibot/models").is_dir() or not (processor / "config.json").is_file():
        raise ValueError("113 XR1 source or local Qwen processor is missing")
    server_source = serve_source()
    loader = (ATLAS / "mibot/server/deploy.py").read_text()
    loader = replace_once(loader, '    model = MIMODEL.build(cfg.model.params.model)', f'''    model_cfg = cfg.model.params.model
    if str(model_cfg.get("action_layout")) != "nero_ee_sb":
        raise ValueError("checkpoint config must declare nero_ee_sb")
    model_cfg.vlm_config_path = {str(processor)!r}
    model = MIMODEL.build(model_cfg)''')
    target.mkdir()
    shutil.copytree(live / "mibot", target / "mibot", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (target / "scripts").mkdir()
    write_code(target / "scripts/serve_ee_sb.py", server_source)
    write_code(target / "mibot/server/deploy.py", loader)
    for file in ("io.py", "ef_align.py", "nero_kin.py", "piper_kin.py"):
        write_code(target / "mibot/utils" / file, (ATLAS / "mibot/utils" / file).read_text())
    package = target / "nero_piper_ee/deployment"
    package.mkdir(parents=True)
    for file in ("ee_to_nero.py", "nero_ee_sb_server_adapter.py"):
        shutil.copy2(ADAPTER / file, package / file)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", type=Path, required=True)
    parser.add_argument("--target", type=Path, required=True)
    parser.add_argument("--processor", type=Path, required=True)
    args = parser.parse_args()
    stage(args.live.resolve(), args.target.resolve(), args.processor.resolve())
