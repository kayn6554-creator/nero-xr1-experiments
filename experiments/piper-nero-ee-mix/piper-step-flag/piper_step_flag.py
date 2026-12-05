"""Audit Atlas Piper labels and supply verified step indices to EE-SB training."""

import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sys


def read(path):
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def trajectory_hash(row):
    data = [row["num_frames"], row["actions"], row["proprios"]]
    blob = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(blob).hexdigest()


def episode_key(row):
    source = row.get("source") or {}
    return source.get("raw_episode_path")


def boundaries_for(steps, count):
    if not isinstance(steps, list) or len(steps) != count:
        return None
    if not all(type(step) is int and step >= 0 for step in steps):
        return None
    if any(after < before for before, after in zip(steps, steps[1:])):
        return None
    return [i for i in range(1, len(steps)) if steps[i] != steps[i - 1]]


def candidate_fields(row):
    for prefix, values in (("", row), ("source.", row.get("source")),
                           ("actions.", row.get("actions")), ("instruction.", row.get("instruction"))):
        if isinstance(values, dict):
            for key in values:
                if key != "fallback_phase_seconds" and any(
                    word in key.lower() for word in ("step", "flag", "phase", "stage", "subtask")
                ):
                    yield prefix + key


def audit(v2_manifest, piper_root):
    origins = read(v2_manifest)["episodes"]
    counts = defaultdict(Counter)
    labelled = defaultdict(set)
    for entry in origins:
        count = counts[entry["group"]]
        count["episodes"] += 1
        path = Path(entry["source"])
        if "data_val" in path.parts or entry.get("split") in ("val", "test", "validation"):
            count["held_out"] += 1
            continue
        if not path.is_file():
            count["missing_file"] += 1
            continue
        row = read(path)
        count.update(f"field:{field}" for field in candidate_fields(row))
        source = row.get("source") or {}
        if source.get("split") in ("val", "test", "validation"):
            count["held_out"] += 1
            continue
        steps = source.get("step_index")
        if steps is None:
            count["missing_step_index"] += 1
            continue
        size = int(row["num_frames"])
        boundaries = boundaries_for(steps, size)
        if boundaries is None:
            count["invalid_step_index"] += 1
            continue
        if not boundaries:
            count["constant_step_index"] += 1
            continue
        if boundaries[0] >= size - 1:
            count["no_two_frame_positive"] += 1
            continue
        count["positive_step_index"] += 1
        labelled[trajectory_hash(row)].add((episode_key(row), tuple(boundaries), str(path)))

    output = {}
    matches = Counter()
    if labelled:
        for path in sorted(piper_root.rglob("*.json")):
            row = read(path)
            fingerprint = trajectory_hash(row)
            candidates = labelled.get(fingerprint)
            if not candidates:
                continue
            owner = episode_key(row)
            matching = [(bounds, origin) for identity, bounds, origin in candidates
                        if identity == owner]
            if not matching or len({bounds for bounds, _ in matching}) != 1:
                matches["ambiguous"] += 1
                continue
            bounds, origin = sorted(matching)[0]
            output[path.relative_to(piper_root).as_posix()] = {
                "num_frames": int(row["num_frames"]),
                "trajectory_sha256": fingerprint,
                "boundaries": list(bounds),
                "source": origin,
            }
            matches["verified"] += 1
    return {"groups": {key: dict(value) for key, value in sorted(counts.items())},
            "matches": dict(matches)}, output


class PiperStepFlags:
    """Keep Piper labels out of the original JSON and the Dwell Filter."""

    def __init__(self, manifest):
        doc = read(Path(manifest))
        if doc.get("version") != 1:
            raise ValueError("Piper Step Flag manifest version must be 1")
        root = Path(doc["piper_root"]).resolve(strict=True)
        self.steps = {}
        self.boundaries = {}
        for relative, label in doc.get("episodes", {}).items():
            path = (root / relative).resolve(strict=True)
            if not path.is_relative_to(root) or path in self.steps:
                raise ValueError(f"Invalid or duplicate Piper episode: {relative}")
            row = read(path)
            count = int(row["num_frames"])
            if label["num_frames"] != count or label["trajectory_sha256"] != trajectory_hash(row):
                raise ValueError(f"Piper label does not match training trajectory: {path}")
            boundaries = label["boundaries"]
            if (not isinstance(boundaries, list) or not boundaries
                    or not all(type(frame) is int and 0 < frame < count for frame in boundaries)
                    or sorted(set(boundaries)) != boundaries or boundaries[0] >= count - 1):
                raise ValueError(f"No valid two-frame Piper boundary in {path}")
            cuts = [0, *boundaries, count]
            steps = tuple(step for step, (start, end) in enumerate(zip(cuts, cuts[1:]))
                          for _ in range(end - start))
            self.steps[path] = steps
            self.boundaries[path] = boundaries
        if not self.steps:
            raise ValueError("No verified Piper Step Flag episodes")

    def for_episode(self, path):
        return self.steps.get(Path(path).resolve())

    def count_positive_anchors(self, samples, horizon):
        paths = {}
        positives = 0
        for sample in samples:
            name = sample["file"]
            if name not in paths:
                paths[name] = Path(name).resolve()
            path = paths[name]
            boundaries = self.boundaries.get(path)
            if boundaries is None:
                continue
            frame = sample["frame_index"]
            next_cut = bisect_right(boundaries, frame)
            if next_cut == len(boundaries):
                continue
            window = min(horizon, len(self.steps[path]) - frame)
            positives += boundaries[next_cut] - frame + 1 < window
        return positives


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--v2-manifest", type=Path, required=True)
    parser.add_argument("--piper-root", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    root = args.piper_root.resolve(strict=True)
    report, episodes = audit(args.v2_manifest, root)
    print(json.dumps(report, indent=2))
    if args.output is not None:
        if not episodes:
            print("No verified Piper boundary labels; manifest was not written.", file=sys.stderr)
            return 2
        doc = {"version": 1, "piper_root": str(root), "episodes": episodes}
        with args.output.open("x", encoding="utf-8") as handle:
            json.dump(doc, handle, indent=2)
            handle.write("\n")
        print(f"Wrote {len(episodes)} Piper episodes to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
