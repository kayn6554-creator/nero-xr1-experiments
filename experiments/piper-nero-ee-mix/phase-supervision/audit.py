"""Check phase coverage on the actual Piper training episodes."""
import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
import yaml

from phase_supervision import PHASES, WEIGHTS, PhaseSupervision


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--manifest", type=Path)
    args = parser.parse_args()
    train = yaml.safe_load(args.config.read_text())["data"]["params"]["train_datasets"]
    if train["action_layout"] != "nero_ee_sb" or train["action_length"] != 30:
        raise ValueError("expected the original 30-step nero_ee_sb configuration")
    piper_roots = [Path(path) for path in train["paths"] if Path(path).name == "piper_v2"]
    if len(piper_roots) != 1:
        raise ValueError("expected the Piper V2 training root in the Atlas configuration")
    piper_root = piper_roots[0]
    supervision = PhaseSupervision(args.manifest)
    paths = sorted(piper_root.rglob("*.json"))
    if not paths:
        raise ValueError(f"no Piper episodes found in {piper_root}")
    names = Counter(path.name for path in paths)
    for name in supervision.corrections:
        if names[name] != 1:
            raise ValueError(f"manifest episode must match one Piper file: {name}")

    frame_counts = np.zeros(len(PHASES), dtype=np.int64)
    examples = {}
    for path in paths:
        labels = supervision.episode_phases(str(path))
        frame_counts += np.bincount(labels, minlength=len(PHASES))
        for phase in np.unique(labels):
            examples.setdefault(PHASES[phase], str(path.relative_to(piper_root)))
    report = {
        "piper_episodes": len(paths),
        "piper_raw_frames_by_phase": dict(zip(PHASES, map(int, frame_counts))),
        "piper_phase_examples": examples,
        "phase_channel_weights": WEIGHTS,
        "manual_corrections": len(supervision.corrections),
    }
    print(json.dumps(report, indent=2))
    if not frame_counts[1:].sum():
        raise ValueError("no Piper phases identified; verify gripper units or provide audited intervals")


if __name__ == "__main__":
    main()
