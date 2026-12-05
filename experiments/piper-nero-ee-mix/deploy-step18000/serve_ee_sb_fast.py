"""Serve an existing EE-SB candidate with the validated Qwen3-VL patch acceleration."""

import ast
import logging
import math
import os
from pathlib import Path

import torch
import torch.nn.functional as F


DEFAULT_FAST_SOURCE = (
    Path(__file__).resolve().parents[3] / "code/inference-overlay/scripts/panhe/serve_fast.py"
)


def load_fast_patch(source):
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    functions = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "fast_patch_embed"
    ]
    if len(functions) != 1:
        raise RuntimeError("Expected exactly one fast_patch_embed function in the M5 helper")
    scope = {"torch": torch, "F": F, "math": math}
    code = compile(ast.Module(body=functions, type_ignores=[]), str(source), "exec")
    exec(code, scope)
    return scope["fast_patch_embed"]


def main():
    import serve_ee_sb_ik_candidate as server

    source = Path(os.environ.get("NERO_M5_FAST_SOURCE") or DEFAULT_FAST_SOURCE)
    fast_patch_embed = load_fast_patch(source)
    original_init = server.XR1OpenPIPolicy.__init__

    def init_with_fast_patch(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        if fast_patch_embed(self.model) != 1:
            raise RuntimeError("Expected one validated Qwen3-VL patch replacement")

    server.XR1OpenPIPolicy.__init__ = init_with_fast_patch
    logging.basicConfig(level=logging.INFO, force=True)
    server.main()


if __name__ == "__main__":
    main()
