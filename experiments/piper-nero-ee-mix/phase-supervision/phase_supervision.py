"""Train-time Piper labels and EE-SB loss weights. Requires only NumPy."""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path

import numpy as np


# Translation, axis-angle, gripper. These values specify the first pilot.
WEIGHTS = {
    "unknown": (0.60, 0.40, 0.25),
    "pre_grasp": (1.00, 0.65, 0.25),
    "gripper_transition": (0.35, 0.20, 0.0),
    "holding": (0.70, 0.35, 0.25),
    "after_release": (1.00, 0.65, 0.25),
    "alignment": (0.35, 0.20, 0.0),
}
GROUPS = (slice(0, 3), slice(3, 6), slice(6, 7))
PHASES = tuple(WEIGHTS)
PHASE_IDS = {name: index for index, name in enumerate(PHASES)}
GROUP_WEIGHTS = np.array(tuple(WEIGHTS.values()), dtype=np.float32)


def infer_phases(gripper, fps):
    """Mark gripper phases from feedback; holding can include precision work."""
    grip = np.asarray(gripper, dtype=np.float64).reshape(-1)
    labels = np.full(grip.size, PHASE_IDS["unknown"], dtype=np.uint8)
    if not np.isfinite(fps) or fps <= 0:
        raise ValueError(f"invalid episode fps: {fps}")
    stable = max(2, int(np.ceil(0.15 * fps)))
    if grip.size < 2 * stable or not np.isfinite(grip).all():
        return labels

    low, high = np.quantile(grip, [0.05, 0.95])
    span = high - low
    if span < 0.25:  # Piper feedback is normalized to [0, 1].
        return labels

    # A new state must persist. Intermediate values retain the previous state.
    states = np.zeros(grip.size, dtype=np.int8)
    states[grip <= low + 0.25 * span] = -1
    states[grip >= high - 0.25 * span] = 1
    boundaries = np.r_[0, np.flatnonzero(np.diff(states)) + 1, grip.size]
    transitions = []
    current = 0
    for start, end in zip(boundaries[:-1], boundaries[1:]):
        state = states[start]
        if state == 0 or end - start < stable:
            continue
        if current and state != current:
            transitions.append((int(start), int(state)))
        current = state
    if not transitions:
        return labels

    phase = "pre_grasp" if transitions[0][1] == -1 else "holding"
    start = 0
    for frame, state in transitions:
        labels[start:frame] = PHASE_IDS[phase]
        phase = "holding" if state == -1 else "after_release"
        start = frame
    labels[start:] = PHASE_IDS[phase]
    before, after = int(np.ceil(0.35 * fps)), int(np.ceil(0.25 * fps))
    for frame, _ in transitions:
        labels[max(0, frame - before): frame + after + 1] = PHASE_IDS["gripper_transition"]
    return labels


def load_phase_manifest(path):
    """Optional corrections keyed by episode filename, using [start, stop) frames."""
    if not path:
        return {}
    manifest = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("phase manifest must be an object keyed by Piper episode filename")
    for episode, segments in manifest.items():
        if Path(episode).name != episode or not episode.endswith(".json") or not isinstance(segments, list):
            raise ValueError(f"invalid Piper episode in phase manifest: {episode}")
        previous_stop = 0
        for segment in segments:
            if not isinstance(segment, list) or len(segment) != 3:
                raise ValueError(f"expected [start, stop, phase] in {episode}")
            start, stop, phase = segment
            if type(start) is not int or type(stop) is not int or start < previous_stop or stop <= start:
                raise ValueError(f"invalid or overlapping phase intervals in {episode}")
            if not isinstance(phase, str) or phase not in PHASE_IDS:
                raise ValueError(f"unknown phase in {episode}: {phase}")
            previous_stop = stop
    return manifest


class PhaseSupervision:
    def __init__(self, manifest_path=None):
        self.corrections = load_phase_manifest(manifest_path)

    @lru_cache(maxsize=256)
    def episode_phases(self, path):
        traj = json.loads(Path(path).read_text(encoding="utf-8"))
        count = int(traj["num_frames"])
        grip = np.asarray(traj["proprios"]["left_gripper_pos"], dtype=np.float64)
        if grip.size != count:
            raise ValueError(f"Piper gripper/frame mismatch: {path}")
        labels = infer_phases(grip, float(traj.get("fps", 10)))
        for first, last, phase in self.corrections.get(Path(path).name, []):
            if last > count:
                raise ValueError(f"phase interval runs past the end of {path}")
            labels[first:last] = PHASE_IDS[phase]
        labels.setflags(write=False)
        return labels

    def sample_weights(self, mask, path, frame, steps, is_piper):
        weights = mask.astype(np.float32, copy=True)
        if not is_piper:
            return weights
        labels = self.episode_phases(path)[frame:frame + steps]
        if len(labels) != steps:
            raise ValueError(f"phase labels do not cover the action chunk in {path}")
        group_weights = GROUP_WEIGHTS[labels]
        for group_index, channels in enumerate(GROUPS):
            weights[:steps, channels] *= group_weights[:, group_index, None]
        return weights
