"""Install the Piper EE-SB candidate presets on a running 102 test bench."""

import argparse
import ast
import json
from pathlib import Path
import shutil
import stat
from tempfile import mkdtemp, NamedTemporaryFile
import urllib.request


def candidate_presets(source):
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    targets = [
        node.value for node in tree.body if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "PIPER_EE_SB_CANDIDATE_PRESETS"
                for target in node.targets)
    ]
    if len(targets) != 1:
        raise ValueError("Expected one Piper candidate preset definition")
    rows = ast.literal_eval(targets[0])
    if not isinstance(rows, tuple) or {
        (row["name"], row["port"]) for row in rows
    } != {("Piper-EE-SB-18000-IK0", 6718), ("Piper-EE-SB-18000-FAST", 6719)}:
        raise ValueError("Unexpected Piper candidate names or ports")
    return rows


def validate_rows(rows):
    if not isinstance(rows, list) or not rows or not all(
        isinstance(row, dict) and isinstance(row.get("name"), str) for row in rows
    ):
        raise ValueError("Invalid existing preset list")
    if len({row["name"] for row in rows}) != len(rows):
        raise ValueError("Existing preset names are duplicated")
    return rows


def merge_presets(existing, candidates):
    pending = {row["name"]: row for row in candidates}
    merged = [pending.pop(row["name"], row) for row in validate_rows(existing)]
    merged.extend(pending.values())
    if len(merged) > 20:
        raise ValueError("The test bench supports 20 presets. Existing entries were kept.")
    return merged


def read_plan(web_url):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(web_url.rstrip("/") + "/api/plan", timeout=5) as response:
        return validate_rows(json.load(response)["presets"])


def install(path, existing_content, rows):
    if path.is_symlink():
        raise ValueError(f"Preset file is a symlink: {path}")
    backup = None
    if existing_content is not None:
        if path.read_bytes() != existing_content:
            raise ValueError("Preset file changed during install. Retry after saving edits.")
        backup = Path(mkdtemp(prefix="nero-vla-presets-backup-", dir=path.parent)) / path.name
        shutil.copy2(path, backup)
    elif path.exists():
        raise ValueError("Preset file appeared during install. Retry after saving edits.")

    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as staged:
        temp_path = Path(staged.name)
        try:
            json.dump(rows, staged, ensure_ascii=False, indent=2)
            staged.write("\n")
            staged.flush()
            if backup is not None:
                temp_path.chmod(stat.S_IMODE(backup.stat().st_mode))
            temp_path.replace(path)
        finally:
            temp_path.unlink(missing_ok=True)
    return backup


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web-source", type=Path, default=Path(__file__).with_name("nero_vla_web.py"))
    parser.add_argument("--web-url", default="http://127.0.0.1:8767")
    parser.add_argument("--preset-file", type=Path, default=Path.home() / "nero_vla_presets.json")
    args = parser.parse_args()
    candidates = candidate_presets(args.web_source)
    live_rows = read_plan(args.web_url)
    try:
        current_content = args.preset_file.read_bytes()
    except FileNotFoundError:
        current_content = None
    existing = json.loads(current_content) if current_content is not None else live_rows
    updated = merge_presets(existing, candidates)
    if current_content is not None and updated == existing:
        print("Piper 预设已是目标配置")
    else:
        backup = install(args.preset_file, current_content, updated)
        if backup is not None:
            print(f"原预设备份 {backup}")

    current = {row["name"]: row for row in read_plan(args.web_url)}
    for row in candidates:
        if current.get(row["name"]) != row:
            raise SystemExit(f"网页未读到 {row['name']}。请核对网页使用的预设路径 {args.preset_file}")
        print(f"{row['name']}  {row['host']}:{row['port']}  每块 {row['exec_steps']} 步  "
              f"{row['slow']:g} 倍速  步骤文本关  绝对夹爪")


if __name__ == "__main__":
    main()
