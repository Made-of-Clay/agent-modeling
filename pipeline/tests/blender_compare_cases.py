"""Export an asymmetric asset, render its silhouettes, then compare against generated references.

Usage: blender -b --factory-startup -P blender_compare_cases.py -- <out_dir>
Emits one @@JSON@@ line: {"render": render_result, "<case>": compare_result, ...}.
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import compare  # noqa: E402
import export_glb  # noqa: E402
import measure_reference  # noqa: E402
import render_views  # noqa: E402
import _bpyx as bx  # noqa: E402
from blender_export_cases import cube, material, reset  # noqa: E402


def write_spec(out, name, views):
    path = os.path.join(out, f"{name}.spec.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"views": views}, f)
    return path


def rgb_from_mask(mask, fg=0.2, bg=0.95, noise=0.0, seed=0):
    rgb = np.where(mask[..., None], fg, bg).astype(np.float32) * np.ones(3, np.float32)
    if noise:
        rgb += np.random.default_rng(seed).normal(0, noise, rgb.shape).astype(np.float32)
    return np.clip(rgb, 0, 1)


def main():
    out = bx.argv()[0]
    reset()
    m = material("M_A")
    cube("Body", m, loc=(0, 0, 0.5))
    cube("Arm", m, loc=(1.0, 0, 1.25), scale=(1.0, 0.5, 0.5))  # +X side only: asymmetric from the front
    raw = os.path.join(out, "l.raw.glb")
    results = {"export": export_glb.run(out=raw)}
    renders = os.path.join(out, "renders")
    results["render"] = render_views.run(glb=raw, out=renders, views=["front", "left", "top"], size=256)

    front = compare.load_rgba(os.path.join(renders, "front.png"))[..., 3] > 0.5
    h, w = front.shape
    small = np.zeros_like(front)  # half size, off-center: normalization should undo it
    sub = front[::2, ::2]
    small[10:10 + sub.shape[0], 30:30 + sub.shape[1]] = sub
    square = np.zeros_like(front)
    square[h // 4:3 * h // 4, w // 4:3 * w // 4] = True
    refs = {
        "same_alpha": None,
        "mirrored": rgb_from_mask(front[:, ::-1]),
        "photo": rgb_from_mask(front, noise=0.03),
        "scaled": rgb_from_mask(small),
        "square": rgb_from_mask(square),
        "explicit_mask": rgb_from_mask(front, fg=1.0, bg=0.0),
    }
    for name, rgb in refs.items():
        img = f"{name}.png"
        if rgb is None:
            import shutil
            shutil.copy(os.path.join(renders, "front.png"), os.path.join(out, img))
        else:
            compare.save_rgb(os.path.join(out, img), rgb)
        view = {"image": img, "view": "front"}
        if name == "explicit_mask":
            view = {"image": "photo.png", "view": "front", "mask": img}
        spec = write_spec(out, name, [view, {"image": img, "view": "three_quarter"}])
        results[name] = compare.run(spec=spec, renders=renders)
    results["missing_render"] = compare.run(
        spec=write_spec(out, "missing", [{"image": "photo.png", "view": "back"}]), renders=renders)
    results["measure"] = measure_reference.run(
        image=[f"front={os.path.join(renders, 'front.png')}", f"left={os.path.join(renders, 'left.png')}",
               f"top={os.path.join(renders, 'top.png')}"], known="z=1.5", bands=3)
    results["measure_within"] = measure_reference.run(  # body alone is 1.0 wide; the arm sticks out above it
        image=[f"front={os.path.join(out, 'photo.png')}"], known="x=1.0", known_within="z=0-0.6")
    bx.emit(results)


if __name__ == "__main__":
    main()
