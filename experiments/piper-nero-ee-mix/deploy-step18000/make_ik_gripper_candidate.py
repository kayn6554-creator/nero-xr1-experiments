"""Rebuild the optional 6718 candidate from a staged 6716 EE-SB server."""

import argparse
from pathlib import Path
from tempfile import NamedTemporaryFile


DECODE_ARGUMENTS = """\
                step_flag_consecutive_frames=self.step_flag_consecutive,
"""
ORIGINAL_CHECK = """\
            if np.any((output["actions"][:, 7] < 0.0) | (output["actions"][:, 7] > 0.1)):
                raise ValueError("EE-SB decoded gripper target is outside [0, 0.1] m")
"""
CANDIDATE_CHECK = """\
            gripper = output["actions"][:, 7]
            if not np.isfinite(gripper).all():
                raise ValueError("EE-SB decoded gripper target contains NaN or Inf")
            outside = (gripper < 0.0) | (gripper > 0.1)
            if outside.any():
                boundary = output["step_boundary"]
                hold_from_feedback = boundary["detected"] and boundary["boundary_index"] == 0
                bad_frames = np.flatnonzero(outside)
                if (
                    self.gripper_absolute
                    and not hold_from_feedback
                    and np.all(gripper >= -0.002)
                    and np.all(gripper <= 0.101)
                ):
                    LOGGER.info(
                        "GRIPPER_CLAMP frames=%s min_mm=%.3f max_mm=%.3f",
                        bad_frames.tolist(),
                        float(gripper.min()) * 1000.0,
                        float(gripper.max()) * 1000.0,
                    )
                    np.clip(gripper, 0.0, 0.1, out=gripper)
                else:
                    LOGGER.warning(
                        "GRIPPER_RANGE mode=%s state_g=%.9f bad_frames=%s "
                        "decoded_g=%s model_g=%s step_boundary=%s",
                        "absolute" if self.gripper_absolute else "delta",
                        float(np.asarray(state14).reshape(-1)[7]),
                        bad_frames.tolist(),
                        gripper[bad_frames].tolist(),
                        delta[bad_frames, 6].tolist(),
                        boundary,
                    )
                    raise ValueError("EE-SB decoded gripper target is outside [0, 0.1] m")
"""


def build_candidate(source: str) -> str:
    anchor = DECODE_ARGUMENTS + "            )\n" + ORIGINAL_CHECK
    if source.count(anchor) != 1:
        raise ValueError("Expected exactly one unmodified nero_ee_sb decoder call and range check")
    candidate = DECODE_ARGUMENTS + '                ik_kwargs={"null_gain": 0.0},\n'
    candidate += "            )\n" + CANDIDATE_CHECK
    return source.replace(anchor, candidate, 1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Staged scripts/serve_ee_sb.py")
    args = parser.parse_args()
    if args.source.name != "serve_ee_sb.py":
        parser.error("source must be the staged serve_ee_sb.py")

    destination = args.source.with_name("serve_ee_sb_ik_candidate.py")
    candidate = build_candidate(args.source.read_text(encoding="utf-8"))
    compile(candidate, str(destination), "exec")
    if destination.exists():
        if destination.read_text(encoding="utf-8") != candidate:
            raise SystemExit(f"Candidate already exists and differs: {destination}")
    else:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination.parent) as staged:
            staged.write(candidate)
            staged.flush()
            destination.hardlink_to(staged.name)
    print(destination)


if __name__ == "__main__":
    main()
