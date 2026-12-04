"""Measure reference images so the spec's numbers come from pixels, not guesses.

Usage (from the project root; Blender is only used for its image loader and numpy):
  python .agents/skills/blender-core/scripts/run_in_blender.py pipeline/scripts/measure_reference.py -- \\
      --image front=assets/<name>/front.png --image left=assets/<name>/side.png --known z=0.095 [--bands 10]

--image VIEW=PATH  orthographic views only: front, back, left, right, top (left = the side on your left when you
                   face the front).
--mask VIEW=PATH   optional black/white silhouette for a busy background (same as the spec's `mask`).
--known AXIS=M     one real size you know, in meters (x = width, y = depth, z = height).
--known-within OTHER=A-B   the known size covers only part of the object: measure AXIS only where OTHER is between
                   fractions A and B (bottom/left = 0). Radio 30 cm wide without its antenna: --known x=0.30
                   --known-within z=0-0.6 (the body's height range), so the antenna doesn't count.

Prints one JSON line:
  dimensions_m  every axis the images show, scaled from the known size (copy into the spec)
  views[].colors   main colors of the object in that image, biggest share first (for materials base_color)
  views[].profile  the silhouette cut into horizontal bands, bottom to top. Each band lists the filled spans along
                   the image's horizontal axis, already in spec coordinates (-0.5 .. 0.5 of that axis), so they map to
                   part `position`/`size`: a span [a, b] is centered at (a+b)/2 and is (b-a) wide.
"""
import os
import sys

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".agents", "skills",
                                "blender-core", "scripts"))
import _bpyx as bx  # noqa: E402
import compare  # noqa: E402

# view -> (axis to the image's right, sign, axis up the image)
AXES = {"front": ("x", 1, "z"), "back": ("x", -1, "z"), "left": ("y", -1, "z"), "right": ("y", 1, "z"),
        "top": ("x", 1, "y")}


def spans(row):
    """Filled runs in a boolean row as (start, end) index pairs, end exclusive."""
    d = np.diff(np.concatenate([[0], row.astype(np.int8), [0]]))
    return list(zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]))


def _hsv(c):
    mx, mn = c.max(), c.min()
    s = 0.0 if mx <= 0 else (mx - mn) / mx
    if mx == mn:
        h = 0.0
    elif mx == c[0]:
        h = (60 * (c[1] - c[2]) / (mx - mn)) % 360
    elif mx == c[1]:
        h = 60 * (c[2] - c[0]) / (mx - mn) + 120
    else:
        h = 60 * (c[0] - c[1]) / (mx - mn) + 240
    return h, s, mx


def _same_paint(a, b):
    """Two cluster centers that differ only by shading (same hue and saturation, or both grey of similar value)."""
    (ha, sa, va), (hb, sb, vb) = _hsv(a), _hsv(b)
    grey_a, grey_b = a.max() - a.min() < 0.06, b.max() - b.min() < 0.06  # chroma, robust for dark colors
    if grey_a and grey_b:
        return abs(va - vb) < 0.12
    if grey_a or grey_b:
        return False
    return min(abs(ha - hb), 360 - abs(ha - hb)) < 20 and abs(sa - sb) < 0.3


def colors(rgb, k=6, min_share=0.03):
    """Main paint colors of the object pixels, biggest share first, as #RRGGBB (sRGB).

    k-means, then clusters that differ only by shading are merged; each color is the median of the merged
    pixels in the 60-90 % brightness range (lit, not highlight).
    """
    if len(rgb) > 20000:
        rgb = rgb[np.linspace(0, len(rgb) - 1, 20000).astype(int)]
    lum = rgb.mean(axis=1)
    order = np.argsort(lum)
    centers = np.array([rgb[order[int(q * (len(rgb) - 1))]] for q in np.linspace(0.05, 0.95, k)])
    for _ in range(15):
        label = ((rgb[:, None, :] - centers[None]) ** 2).sum(axis=2).argmin(axis=1)
        centers = np.array([rgb[label == i].mean(axis=0) if (label == i).any() else centers[i] for i in range(k)])
    groups = []
    for i in np.argsort([-(label == i).sum() for i in range(k)]):
        if not (label == i).any():
            continue
        g = next((g for g in groups if _same_paint(centers[g[0]], centers[i])), None)
        (g.append(i) if g else groups.append([i]))
    out = []
    for g in groups:
        px = rgb[np.isin(label, g)]
        share = len(px) / len(rgb)
        if share < min_share:
            continue
        v = px.max(axis=1)
        lit = px[(v >= np.percentile(v, 60)) & (v <= np.percentile(v, 90))]
        med = np.clip(np.median(lit if len(lit) else px, axis=0), 0, 1)
        out.append({"hex": "#" + "".join(f"{round(c * 255):02X}" for c in med), "share": round(share, 2)})
    return sorted(out, key=lambda c: -c["share"])


def measure(view, path, mask_path=None, bands=10):
    photo = compare.load_rgba(os.path.abspath(bpy.path.abspath(path)))
    arr = compare.load_rgba(os.path.abspath(bpy.path.abspath(mask_path))) if mask_path else photo
    mask, source = compare.reference_mask(arr, explicit=bool(mask_path))
    found = colors(photo[..., :3][mask]) if mask.any() else []
    mask = mask[::-1]  # Blender pixel rows run bottom-up; flip so row 0 is the image top
    ys, xs = np.nonzero(mask)
    if len(ys) == 0:
        raise ValueError(f"{view}: no object found in {path}")
    crop = mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = crop.shape
    right, sign, up = AXES[view]
    profile = []
    for i in range(bands):  # bottom band first
        lo, hi = h - round((i + 1) * h / bands), h - round(i * h / bands)
        row = crop[lo:hi].any(axis=0)
        segs = []
        for a, b in spans(row):
            fa, fb = a / w - 0.5, b / w - 0.5
            if sign < 0:
                fa, fb = -fb, -fa
            segs.append([round(float(fa), 3), round(float(fb), 3)])
        profile.append({f"{up}": [round(i / bands, 2), round((i + 1) / bands, 2)], right: sorted(segs)})
    return {"view": view, "mask_source": source, "px": {right: int(w), up: int(h)}, "colors": found,
            "profile": profile}, crop


def known_px(view, crop, axis, within):
    """Pixel length of `axis` in this view, optionally only inside a band of the other axis ("z=0-0.5")."""
    right, _, up = AXES[view]
    h, w = crop.shape
    if not within:
        return w if axis == right else h
    other, _, rng = within.partition("=")
    lo, hi = (float(x) for x in rng.split("-"))
    if other == up:  # rows from the bottom: fraction lo..hi of the height
        sel = crop[h - round(hi * h):h - round(lo * h)]
        idx = np.nonzero(sel.any(axis=0))[0]
    elif other == right:
        sel = crop[:, round(lo * w):round(hi * w)]
        idx = np.nonzero(sel.any(axis=1))[0]
    else:
        raise ValueError(f"--known-within {within!r}: {view} shows {right} and {up}")
    if len(idx) == 0:
        raise ValueError(f"--known-within {within!r}: nothing there in the {view} image")
    return int(idx.max() - idx.min() + 1)


def run(image=(), mask=(), known="", known_within="", bands=10, **_):
    if not image or not known:
        raise ValueError("need at least one --image VIEW=PATH and --known AXIS=METERS")
    views, crops = [], []
    for item in image:
        view, _, rest = item.partition("=")
        if view not in AXES:
            raise ValueError(f"unknown view {view!r}; use one of {sorted(AXES)} (three_quarter can't be measured)")
        masks = dict(m.split("=", 1) for m in mask)
        v, crop = measure(view, rest, masks.get(view), bands)
        views.append(v)
        crops.append(crop)
    axis, _, meters = known.partition("=")
    i = next((i for i, v in enumerate(views) if axis in v["px"]), None)
    if i is None:
        raise ValueError(f"no image shows axis {axis!r}")
    m_per_px = float(meters) / known_px(views[i]["view"], crops[i], axis, known_within)
    dims = {a: px * m_per_px for a, px in views[i]["px"].items()}
    for _ in range(3):  # propagate the scale through views that share an axis
        for v in views:
            (a, pa), (b, pb) = v["px"].items()
            if a in dims and b not in dims:
                dims[b] = dims[a] * pb / pa
            elif b in dims and a not in dims:
                dims[a] = dims[b] * pa / pb
    missing = [k for k in "xyz" if k not in dims]
    return {"ok": True, "dimensions_m": {k: round(v, 4) for k, v in sorted(dims.items())}, "missing": missing,
            "views": views,
            "note": "Use dimensions_m in the spec. If an axis is missing, no image shows it: estimate it, mark "
                    "it uncertain. colors: main object colors (lit, so slightly lighter/darker than the paint); "
                    "use them as base_color with color_source sampled."}


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--image", action="append", default=[])
    p.add_argument("--mask", action="append", default=[])
    p.add_argument("--known", default="")
    p.add_argument("--known-within", default="")
    p.add_argument("--bands", type=int, default=10)
    bx.cli(run, p)
