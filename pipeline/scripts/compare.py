"""Compare rendered silhouettes with the reference images: IoU per view plus a wrong-facing check.

Runs in Blender (uses its numpy and image loader). For each front/back/left/right/top view in the spec:
reference mask = the view's `mask` image if given, else the image's alpha (if it has transparency),
else everything that differs from the plain background color (median of the border pixels).
Both masks are cropped to their silhouette and fitted onto the same square (aspect kept), so position
and scale don't matter but proportions do. IoU = overlap / union. If the mirrored render beats the
normal one by more than flip_margin, the asset faces the wrong way. Writes <view>_diff.png next to the
renders: white = both, red = reference only (missing on the model), green = model only (extra).
Thresholds come from `render_compare` in pipeline/budgets.json.

Usage (from the project root, after render_views.py):
  python .agents/skills/blender-core/scripts/run_in_blender.py pipeline/scripts/compare.py -- \\
      --spec assets/<name>/spec.json --renders assets/<name>/renders
Result JSON: ok, score (lowest IoU), views [{view, iou, iou_flipped, wrong_facing, mask_source,
aspect_ref, aspect_model, diff}], skipped, thresholds.
"""
import json
import os
import sys

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", ".agents", "skills", "blender-core", "scripts"))
import _bpyx as bx  # noqa: E402
import budgets  # noqa: E402

ORTHO = ("front", "back", "left", "right", "top")
CANVAS = 256
BG_DIST = 0.15  # RGB distance (0..1) from the background color that counts as object


def load_rgba(path):
    img = bpy.data.images.load(path, check_existing=False)
    try:
        w, h = img.size
        if not (w and h):
            raise ValueError(f"cannot read image {path}")
        arr = np.empty(w * h * 4, dtype=np.float32)
        img.pixels.foreach_get(arr)
        return arr.reshape(h, w, 4)
    finally:
        bpy.data.images.remove(img)


def save_rgb(path, rgb):
    h, w, _ = rgb.shape
    img = bpy.data.images.new("__diff", w, h, alpha=True)
    try:
        rgba = np.concatenate([rgb, np.ones((h, w, 1), np.float32)], axis=2)
        img.pixels.foreach_set(rgba.ravel())
        img.filepath_raw = path
        img.file_format = "PNG"
        img.save()
    finally:
        bpy.data.images.remove(img)


def reference_mask(arr, explicit=False):
    """(mask, source). explicit: a mask image (white or opaque = object)."""
    alpha = arr[..., 3]
    has_alpha = (alpha < 0.5).mean() > 0.01
    if explicit:
        lum = arr[..., :3].mean(axis=2)
        return ((lum > 0.5) & (alpha > 0.5) if has_alpha else lum > 0.5), "mask"
    if has_alpha:
        return alpha > 0.5, "alpha"
    rgb = arr[..., :3]
    border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    bg = np.median(border, axis=0)
    return np.sqrt(((rgb - bg) ** 2).sum(axis=2)) > BG_DIST, "background"


def normalize(mask, n=CANVAS):
    """Crop to the silhouette and fit into an n x n canvas, centered, aspect kept. (canvas, aspect w/h)."""
    ys, xs = np.nonzero(mask)
    if len(ys) == 0:
        return None, None
    crop = mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = crop.shape
    scale = n / max(h, w)
    h2, w2 = max(1, round(h * scale)), max(1, round(w * scale))
    rows = np.minimum((np.arange(h2) / scale).astype(int), h - 1)
    cols = np.minimum((np.arange(w2) / scale).astype(int), w - 1)
    canvas = np.zeros((n, n), dtype=bool)
    y0, x0 = (n - h2) // 2, (n - w2) // 2
    canvas[y0:y0 + h2, x0:x0 + w2] = crop[rows][:, cols]
    return canvas, round(w / h, 3)


def iou(a, b):
    union = (a | b).sum()
    return float((a & b).sum() / union) if union else 0.0


def run(spec="", renders="", **_):
    spec_path = os.path.abspath(bpy.path.abspath(spec))
    with open(spec_path, encoding="utf-8") as f:
        data = json.load(f)
    rc = budgets.load()["render_compare"]
    spec_dir, render_dir = os.path.dirname(spec_path), os.path.abspath(bpy.path.abspath(renders))
    views, skipped, errs = [], [], []
    for v in data["views"]:
        if v["view"] not in ORTHO:
            skipped.append({"view": v["view"], "reason": "not an orthographic view"})
            continue
        render_png = os.path.join(render_dir, f"{v['view']}.png")
        if not os.path.isfile(render_png):
            errs.append(f"missing render {render_png}: run render_views.py with --spec")
            continue
        model, aspect_model = normalize(load_rgba(render_png)[..., 3] > 0.5)
        src = os.path.join(spec_dir, v.get("mask") or v["image"])
        ref_mask, source = reference_mask(load_rgba(src), explicit=bool(v.get("mask")))
        ref, aspect_ref = normalize(ref_mask)
        if model is None or ref is None:
            errs.append(f"{v['view']}: empty {'render' if model is None else 'reference'} silhouette")
            continue
        score, flipped = iou(ref, model), iou(ref, model[:, ::-1])
        diff = np.zeros(ref.shape + (3,), np.float32)
        diff[ref & model] = 1
        diff[ref & ~model] = (1, 0, 0)
        diff[~ref & model] = (0, 1, 0)
        diff_path = os.path.join(render_dir, f"{v['view']}_diff.png")
        save_rgb(diff_path, diff)
        views.append({"view": v["view"], "iou": round(score, 4), "iou_flipped": round(flipped, 4),
                      "wrong_facing": flipped - score > rc["flip_margin"], "mask_source": source,
                      "aspect_ref": aspect_ref, "aspect_model": aspect_model, "diff": diff_path})
    score = min((x["iou"] for x in views), default=None)
    ok = (not errs and score is not None and score >= rc["iou_min"]
          and not any(x["wrong_facing"] for x in views))
    return {"ok": ok, "score": score, "views": views, "skipped": skipped, "errors": errs,
            "thresholds": {"iou_min": rc["iou_min"], "flip_margin": rc["flip_margin"]}}


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--spec", required=True)
    p.add_argument("--renders", required=True)
    try:
        result = run(**vars(p.parse_args(bx.argv())))
    except Exception as ex:  # report, don't dump a traceback into agent context
        result = {"ok": False, "errors": [f"{type(ex).__name__}: {ex}"]}
    bx.emit(result)
    if bpy.app.background and not result["ok"]:
        sys.exit(1)
