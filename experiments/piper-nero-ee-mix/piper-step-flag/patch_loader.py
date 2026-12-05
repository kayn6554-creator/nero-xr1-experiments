"""Apply the optional Piper Flag hook to an isolated Atlas XR-1 checkout."""

import argparse
import ast
from pathlib import Path
import shutil


def patch(source):
    anchors = (
        ("class JsonDataset(Dataset):",
         "from .piper_step_flag import PiperStepFlags\n\n\nclass JsonDataset(Dataset):"),
        ('        self.step_prompt = bool(data.get("step_prompt", params.get("step_prompt", False)))',
         '        flag_manifest = data.get("piper_step_flag_manifest")\n'
         '        self.piper_step_flags = PiperStepFlags(flag_manifest) if flag_manifest else None\n'
         '        self.step_prompt = bool(data.get("step_prompt", params.get("step_prompt", False)))'),
        ('            idx = (traj.get("source") or {}).get("step_index")\n'
         "            has_step_flag = idx is not None",
         '            idx = (traj.get("source") or {}).get("step_index")\n'
         "            if self.piper_step_flags is not None and not has_elbow:\n"
         '                idx = self.piper_step_flags.for_episode(sample["file"])\n'
         "            has_step_flag = idx is not None"),
        ("        self.samples = self._samples()",
         "        self.samples = self._samples()\n"
         "        if self.piper_step_flags is not None:\n"
         "            positives = self.piper_step_flags.count_positive_anchors(self.samples, self.action_length)\n"
         "            if not positives:\n"
         '                raise ValueError("No selected Piper anchors have a two-frame positive Step Flag")\n'
         '            logger.info(f"Piper Step Flag: {positives} selected anchors with a two-frame boundary")'),
    )
    for before, after in anchors:
        if source.count(before) != 1:
            raise ValueError(f"Unexpected JsonDataset source near: {before}")
        source = source.replace(before, after, 1)
    ast.parse(source)
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("xr1_checkout", type=Path)
    args = parser.parse_args()
    datasets = args.xr1_checkout / "mibot/data/datasets"
    loader = datasets / "json_dataset.py"
    module = datasets / "piper_step_flag.py"
    if loader.is_symlink() or datasets.resolve() != datasets.absolute() or module.exists():
        raise SystemExit("Use a separate real XR-1 checkout with an unmodified loader")
    updated = patch(loader.read_text(encoding="utf-8"))
    shutil.copyfile(Path(__file__).with_name(module.name), module)
    loader.write_text(updated, encoding="utf-8")
    print(f"Patched {loader}")


if __name__ == "__main__":
    main()
