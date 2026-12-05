"""Prepare matched Piper completion clips and import reviewed frame boundaries."""

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
import subprocess

from piper_step_flag import read, trajectory_hash


FIELDS = (
    "training_json", "source_json", "subtask", "num_frames", "trajectory_sha256",
    "video", "video_start", "clip_first_episode_frame", "review_clip", "completion_frame",
)


def camera(row, json_path):
    views = row.get("observations") or {}
    for view in ("ego", "front", "head", "wrist_left", "left_wrist", "wrist"):
        value = views.get(view)
        if isinstance(value, list):
            value = value[0] if value else None
        if isinstance(value, dict) and value.get("path"):
            path = json_path.parent / value["path"]
            if path.is_file():
                return path.resolve(), int(value.get("start", 0))
    return None


def prepare(root, manifest, output, clips, tail_frames):
    output.mkdir(parents=True, exist_ok=False)
    indexed = defaultdict(list)
    for path in sorted(root.rglob("*.json")):
        row = read(path)
        if {"actions", "proprios", "num_frames"} <= row.keys():
            indexed[trajectory_hash(row)].append(path)

    selected = defaultdict(list)
    used = set()
    held_out = {"val", "test", "validation"}
    for entry in read(manifest)["episodes"]:
        origin = Path(entry["source"])
        if (entry.get("group") != "evo_master" or "data_val" in origin.parts
                or entry.get("split") in held_out or not origin.is_file()):
            continue
        row = read(origin)
        source = row.get("source") or {}
        stage = str(source.get("subtask_index"))
        if (source.get("parent_task") != "measure_airflow_speed"
                or source.get("episode_success") != "success" or stage not in {"1", "2", "3"}
                or source.get("split") in held_out or len(selected[stage]) >= 4):
            continue
        digest = trajectory_hash(row)
        paths = indexed.get(digest, [])
        if len(paths) != 1 or paths[0] in used or int(row["num_frames"]) < 10:
            continue
        path = paths[0]
        media = camera(read(path), path) or camera(row, origin)
        if media is None:
            continue
        video, offset = media
        length = int(row["num_frames"])
        first = max(0, length - tail_frames) if clips else 0
        clip = ""
        if clips:
            clip = f"stage{stage}-{path.stem}.mp4"
            subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-n",
                "-i", str(video), "-map", "0:v:0", "-an",
                "-vf", f"trim=start_frame={offset + first}:end_frame={offset + length},setpts=PTS-STARTPTS",
                "-vsync", "0", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(output / clip),
            ], check=True)
        selected[stage].append(dict(
            training_json=path.relative_to(root).as_posix(), source_json=str(origin),
            subtask=stage, num_frames=length, trajectory_sha256=digest,
            video=str(video), video_start=offset, clip_first_episode_frame=first,
            review_clip=clip, completion_frame="",
        ))
        used.add(path)
        if all(len(selected[s]) >= 4 for s in ("1", "2", "3")):
            break
    rows = [row for stage in ("1", "2", "3") for row in selected[stage]]
    if not rows:
        raise SystemExit("No uniquely matched Piper trials with readable video; no review table written.")
    with (output / "review.tsv").open("x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)
    print({stage: len(selected[stage]) for stage in ("1", "2", "3")})
    print(output / "review.tsv")


def build(root, table, output):
    episodes = {}
    with table.open(encoding="utf-8-sig", newline="") as handle:
        for record in csv.DictReader(handle, delimiter="\t"):
            if not record["completion_frame"].strip():
                continue
            relative = record["training_json"]
            path = (root / relative).resolve(strict=True)
            if not path.is_relative_to(root) or path.relative_to(root).as_posix() != relative or relative in episodes:
                raise ValueError(f"Invalid or duplicate training path: {relative}")
            row = read(path)
            count = int(row["num_frames"])
            digest = trajectory_hash(row)
            if int(record["num_frames"]) != count or record["trajectory_sha256"] != digest:
                raise ValueError(f"Review no longer matches Piper training episode: {relative}")
            frame = int(record["completion_frame"])
            if not 0 < frame < count - 1:
                raise ValueError(f"{relative}: completion_frame must be in [1, {count - 2}]")
            episodes[relative] = dict(num_frames=count, trajectory_sha256=digest,
                                      boundaries=[frame], source=record["source_json"],
                                      label_kind="reviewed_subtask_completion")
    if not episodes:
        raise SystemExit("No human-reviewed completion frames. Training manifest was not written.")
    with output.open("x", encoding="utf-8") as handle:
        json.dump(dict(version=1, piper_root=str(root), episodes=episodes), handle, indent=2)
        handle.write("\n")
    print(f"Wrote {len(episodes)} reviewed Piper boundaries: {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--piper-root", type=Path, default=Path("/mnt/panhe/dataset/xr1_ee_sb_mix_20261125/piper_v2"))
    commands = parser.add_subparsers(dest="command", required=True)
    prep = commands.add_parser("prepare")
    prep.add_argument("--manifest", type=Path, default=Path("/mnt/wzh/dataset/xr1_piper_left_v2_20261110/v2_manifest.json"))
    prep.add_argument("--output", type=Path, required=True)
    prep.add_argument("--tail-frames", type=int, default=65)
    prep.add_argument("--clips", action="store_true")
    builder = commands.add_parser("build")
    builder.add_argument("--table", type=Path, required=True)
    builder.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = args.piper_root.resolve(strict=True)
    if args.command == "prepare":
        if args.tail_frames < 3:
            parser.error("a review clip must contain at least three frames")
        prepare(root, args.manifest, args.output, args.clips, args.tail_frames)
    else:
        build(root, args.table, args.output)


if __name__ == "__main__":
    main()
