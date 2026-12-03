"""Check the isolated OpenPI metadata without sending a robot command."""
import argparse
import json

import msgpack
from websockets.sync.client import connect


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--sample", help="NPZ with recorded state, front, wrist and prompt")
    args = parser.parse_args()
    with connect(f"ws://127.0.0.1:{args.port}", open_timeout=10, compression=None) as ws:
        payload = ws.recv(timeout=10)
        response = None
        if args.sample:
            import numpy as np
            with np.load(args.sample, allow_pickle=False) as sample:
                def pack(value):
                    return {b"__ndarray__": True, b"data": value.tobytes(),
                            b"dtype": value.dtype.str, b"shape": value.shape}

                request = {
                    "state": pack(sample["state"].astype(np.float32)),
                    "images": {key: pack(sample[key]) for key in ("front", "wrist")},
                    "prompt": str(sample["prompt"].item()),
                }
            ws.send(msgpack.packb(request))
            reply = ws.recv(timeout=120)
            if isinstance(reply, str):
                raise RuntimeError(reply)
            def unpack(value):
                if b"__ndarray__" in value:
                    return np.frombuffer(value[b"data"], dtype=value[b"dtype"]).reshape(value[b"shape"])
                return value

            response = msgpack.unpackb(reply, raw=False, object_hook=unpack)
    metadata = msgpack.unpackb(payload, raw=False)
    expected = {
        "action_layout": "nero_ee_sb", "action_dim": 8, "model_action_dim": 9,
        "action_horizon": 30, "state_layout": "joint7,gripper",
        "action_semantics": "absolute_joint", "camera_keys": ["front", "wrist"],
    }
    for name, value in expected.items():
        if metadata.get(name) != value:
            raise ValueError(f"{name}: expected {value!r}, got {metadata.get(name)!r}")
    if metadata.get("step_flag", {}).get("enabled") is not True:
        raise ValueError("server did not advertise EE-SB Step Flag")
    print(json.dumps(metadata, indent=2))
    if response is not None:
        actions, flags = response["actions"], response["step_flag"]
        if actions.shape != (30, 8) or flags.shape != (30,):
            raise ValueError("unexpected replay action or Step Flag shape")
        if not np.isfinite(actions).all() or not np.isfinite(flags).all():
            raise ValueError("replay returned a non-finite action or flag")
        result = {key: response[key] for key in ("ik", "step_boundary", "server_timing")}
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
