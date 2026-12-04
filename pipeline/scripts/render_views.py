"""Render orthographic silhouette masks of a GLB from fixed views (headless Blender only).

Imports the GLB into an empty scene and renders with Workbench: flat white, transparent background,
no anti-aliasing, so each PNG's alpha channel is the silhouette. Use the raw GLB (same geometry as
the optimized one, and no Meshopt decoding needed). Views follow Blender's numpad views
(front looks along +Y at the -Y face, left looks along +X at the -X side, top looks down -Z).
Image up is world +Z (for top: world +Y, so the front is at the bottom), matching an upright photo.

Usage (from the project root):
  python .agents/skills/blender-core/scripts/run_in_blender.py pipeline/scripts/render_views.py -- \\
      --glb assets/<name>/<name>.raw.glb --out assets/<name>/renders [--spec assets/<name>/spec.json]
      [--views front left top] [--size 512]
With --spec, renders the orthographic views the spec's images show; else --views (default front left top).
Result JSON: ok, views {view: png path}, size, bbox_m.
"""
import json
import os
import sys

import bpy
from mathutils import Euler, Vector

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".agents", "skills",
                                "blender-core", "scripts"))
import _bpyx as bx  # noqa: E402

# view -> camera viewing direction. Side views: image up = world +Z. Top: image up = world +Y (front at the bottom).
VIEWS = {
    "front": Vector((0, 1, 0)),
    "back": Vector((0, -1, 0)),
    "left": Vector((1, 0, 0)),
    "right": Vector((-1, 0, 0)),
    "top": Vector((0, 0, -1)),
}


def camera_rotation(direction):
    """Camera looks along direction; local Y (image up) points to world +Z, or +Y when looking straight down."""
    if direction.z < -0.99:
        return Euler((0, 0, 0))
    return direction.to_track_quat("-Z", "Y").to_euler()
MARGIN = 1.1


def _setup_render(scene, size):
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.resolution_x = scene.render.resolution_y = size
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    bx.set_enum(scene.display, "render_aa", "OFF")
    scene.display.shading.light = "FLAT"
    scene.display.shading.color_type = "SINGLE"
    scene.display.shading.single_color = (1, 1, 1)
    bx.set_enum(scene.view_settings, "view_transform", "Standard")


def run(glb="", out="", spec=None, views=None, size=512, **_):
    if not bpy.app.background:
        raise RuntimeError("render_views.py resets the scene; run it headless, not in a live session")
    if spec:
        with open(os.path.abspath(bpy.path.abspath(spec)), encoding="utf-8") as f:
            views = [v["view"] for v in json.load(f)["views"] if v["view"] in VIEWS]
    views = list(dict.fromkeys(views or ["front", "left", "top"]))
    if not views:
        return {"ok": True, "views": {}, "note": "no orthographic views in the spec; nothing to render"}
    bpy.ops.wm.read_factory_settings(use_empty=True)
    res = bpy.ops.import_scene.gltf(filepath=os.path.abspath(bpy.path.abspath(glb)))
    if res != {"FINISHED"}:
        raise RuntimeError(f"glTF import failed: {res}")
    scene = bpy.context.scene
    bpy.context.view_layer.update()
    meshes = [o for o in scene.objects if o.type == "MESH"]
    if not meshes:
        raise ValueError("GLB has no meshes")
    pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
    lo = Vector([min(p[i] for p in pts) for i in range(3)])
    hi = Vector([max(p[i] for p in pts) for i in range(3)])
    center, extent = (lo + hi) / 2, hi - lo
    _setup_render(scene, size)
    cam_data = bpy.data.cameras.new("__cam")
    cam_data.type = "ORTHO"
    cam = bpy.data.objects.new("__cam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    os.makedirs(os.path.abspath(bpy.path.abspath(out)), exist_ok=True)
    written = {}
    for view in views:
        direction = VIEWS[view]
        cam.rotation_euler = camera_rotation(direction)
        cam.location = center - direction * (extent.length + 1)
        visible = [extent[i] for i in range(3) if abs(direction[i]) < 0.5]
        cam_data.ortho_scale = max(max(visible), 1e-4) * MARGIN
        cam_data.clip_end = extent.length * 2 + 10
        path = os.path.join(os.path.abspath(bpy.path.abspath(out)), f"{view}.png")
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        written[view] = path
    return {"ok": all(os.path.isfile(p) for p in written.values()), "views": written, "size": size,
            "bbox_m": [bx.r(lo), bx.r(hi)], "blender": bpy.app.version_string}


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--glb", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--spec", default=None)
    p.add_argument("--views", nargs="*", default=None, choices=list(VIEWS))
    p.add_argument("--size", type=int, default=512)
    bx.cli(run, p)
