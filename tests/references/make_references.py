"""Build the three Phase 8 test objects in Blender and render reference images of them.

Synthetic stand-ins for user photos: plain light-grey background, colored materials, studio light.
Per case writes tests/references/<case>/{front.png, side.png, three_quarter.png} and tests/truth/<case>.json
(true dimensions; agents under test must not read tests/truth/).

Usage (from the project root):
  python .agents/skills/blender-core/scripts/run_in_blender.py tests/references/make_references.py -- --root tests

Conventions match the pipeline: meters, Z up, front faces -Y, base at Z = 0.
front = camera on -Y looking +Y; side = camera on -X looking +X (the object's left side seen from the front).
"""
import json
import math
import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".agents", "skills",
                                "blender-core", "scripts"))
import _bpyx as bx  # noqa: E402


def mat(name, hex_color, rough=0.5, metal=0.0):
    m = bpy.data.materials.new(name)
    h = hex_color.lstrip("#")
    srgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb]
    bsdf = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = lin + [1]
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    m.diffuse_color = lin + [1]
    return m


def finish(ob, material, smooth=False, bevel=0.0):
    ob.data.materials.append(material)
    if smooth:
        for poly in ob.data.polygons:
            poly.use_smooth = True
    if bevel:
        mod = ob.modifiers.new("Bevel", "BEVEL")
        mod.width = bevel
        mod.segments = 2
    return ob


def add(kind, loc, scale=(1, 1, 1), rot=(0, 0, 0), **kw):
    getattr(bpy.ops.mesh, f"primitive_{kind}_add")(location=loc, rotation=[math.radians(a) for a in rot], **kw)
    ob = bpy.context.active_object
    ob.scale = scale
    return ob


def mug():
    blue, coffee = mat("Glaze", "#2E5FA8", 0.2), mat("Coffee", "#3B2416", 0.1)
    finish(add("cylinder", (0, 0, 0.0475), vertices=48, radius=0.04, depth=0.095), blue, smooth=True)
    finish(add("cylinder", (0, 0, 0.0952), vertices=48, radius=0.035, depth=0.001), coffee, smooth=True)
    finish(add("torus", (0.045, 0, 0.05), rot=(90, 0, 0), major_radius=0.022, minor_radius=0.007,
               major_segments=32, minor_segments=12), blue, smooth=True)
    return "A coffee mug. Make it a game prop. It's about 9.5 cm tall."


def radio():
    cream, grille, dark = mat("Cream", "#E8DCC0", 0.6), mat("Grille", "#4A4A48", 0.8), mat("Dark", "#202020", 0.4)
    chrome = mat("Chrome", "#D0D0D0", 0.2, 1.0)
    finish(add("cube", (0, 0, 0.09), scale=(0.15, 0.06, 0.09)), cream, bevel=0.012)
    finish(add("cube", (-0.06, -0.061, 0.085), scale=(0.075, 0.003, 0.06)), grille, bevel=0.004)
    finish(add("cube", (0.085, -0.061, 0.135), scale=(0.045, 0.003, 0.018)), dark, bevel=0.002)
    for x in (0.065, 0.11):
        finish(add("cylinder", (x, -0.068, 0.055), rot=(90, 0, 0), vertices=24, radius=0.014, depth=0.016),
               dark, smooth=True)
    for x in (-0.09, 0.09):  # handle posts
        finish(add("cylinder", (x, 0, 0.195), vertices=12, radius=0.008, depth=0.03), chrome, smooth=True)
    finish(add("cylinder", (0, 0, 0.21), rot=(0, 90, 0), vertices=12, radius=0.008, depth=0.196), chrome, smooth=True)
    finish(add("cylinder", (0.13, 0.04, 0.27), rot=(0, 25, 0), vertices=8, radius=0.003, depth=0.2), chrome)
    return "A retro portable radio. Game prop for a kitchen scene. It's about 30 cm wide (without the antenna)."


def cactus():
    pot, soil, green = mat("Terracotta", "#C0643C", 0.8), mat("Soil", "#3A2A1E", 0.9), mat("Cactus", "#4E8A3E", 0.6)
    finish(add("cone", (0, 0, 0.05), vertices=32, radius1=0.055, radius2=0.07, depth=0.1), pot, smooth=True)
    finish(add("cylinder", (0, 0, 0.1), vertices=32, radius=0.066, depth=0.004), soil, smooth=True)

    def capsule(a, b, r):
        a, b = Vector(a), Vector(b)
        d = b - a
        ob = add("cylinder", (a + b) / 2, vertices=20, radius=r, depth=d.length)
        ob.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
        finish(ob, green, smooth=True)
        for p in (a, b):
            finish(add("uv_sphere", p, segments=20, ring_count=10, radius=r), green, smooth=True)

    capsule((0, 0, 0.1), (0, 0, 0.32), 0.035)          # trunk
    capsule((-0.03, 0, 0.17), (-0.085, 0, 0.17), 0.02)  # left arm out
    capsule((-0.085, 0, 0.17), (-0.085, 0, 0.25), 0.02)  # left arm up
    capsule((0.03, 0, 0.22), (0.07, 0, 0.22), 0.017)    # right arm out
    capsule((0.07, 0, 0.22), (0.07, 0, 0.27), 0.017)    # right arm up
    return "A potted cactus. Desk decoration for a game scene. It's about 35 cm tall."


CASES = {"mug": mug, "radio": radio, "cactus": cactus}
VIEWS = {"front": Vector((0, 1, 0)), "side": Vector((1, 0, 0))}


def render(scene, path, direction=None):
    cam = scene.camera
    bpy.context.view_layer.update()
    pts = [o.matrix_world @ Vector(c) for o in scene.objects if o.type == "MESH" for c in o.bound_box]
    lo = Vector([min(p[i] for p in pts) for i in range(3)])
    hi = Vector([max(p[i] for p in pts) for i in range(3)])
    center, extent = (lo + hi) / 2, hi - lo
    if direction is not None:  # orthographic
        cam.data.type = "ORTHO"
        cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        cam.location = center - direction * (extent.length + 1)
        cam.data.ortho_scale = max(extent[i] for i in range(3) if abs(direction[i]) < 0.5) * 1.25
    else:  # three-quarter perspective, from front-right and above
        cam.data.type = "PERSP"
        cam.data.lens = 50
        d = Vector((-0.6, 1.0, -0.45)).normalized()
        cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        cam.location = center - d * extent.length * 1.7
    cam.data.clip_end = 100
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    return [round(x, 4) for x in extent]


def run(root="tests", **_):
    root = os.path.abspath(bpy.path.abspath(root))
    out = {}
    for case, build in CASES.items():
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        brief = build()
        for ob in list(scene.objects):
            for m in ob.modifiers:
                bpy.context.view_layer.objects.active = ob
                bpy.ops.object.modifier_apply(modifier=m.name)
        scene.render.engine = "BLENDER_WORKBENCH"
        scene.render.resolution_x = scene.render.resolution_y = 768
        scene.render.film_transparent = False
        scene.display.shading.light = "STUDIO"
        scene.display.shading.color_type = "MATERIAL"
        scene.display.shading.show_shadows = True
        scene.display.shading.show_cavity = True
        bx.set_enum(scene.view_settings, "view_transform", "Standard")
        world = bpy.data.worlds.new("W")
        world.color = (0.8, 0.8, 0.8)
        scene.world = world
        cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
        scene.collection.objects.link(cam)
        scene.camera = cam
        d = os.path.join(root, "references", case)
        os.makedirs(d, exist_ok=True)
        dims = None
        for view, direction in VIEWS.items():
            dims = render(scene, os.path.join(d, f"{view}.png"), direction)
        render(scene, os.path.join(d, "three_quarter.png"))
        with open(os.path.join(d, "brief.md"), "w", encoding="utf-8") as f:
            f.write(f"# {case}\n\n{brief}\n\nImages: `front.png` (straight-on front view), `side.png` (straight-on "
                    f"side view: the side on your left when you face the front), `three_quarter.png` (from the front right, above).\n")
        tris = sum(len(o.data.loop_triangles) or (o.data.calc_loop_triangles() or len(o.data.loop_triangles))
                   for o in scene.objects if o.type == "MESH")
        truth = {"case": case, "dimensions_m": {"x": dims[0], "y": dims[1], "z": dims[2]}, "source_tris": tris,
                 "materials": [m.name for m in bpy.data.materials]}
        os.makedirs(os.path.join(root, "truth"), exist_ok=True)
        with open(os.path.join(root, "truth", f"{case}.json"), "w", encoding="utf-8") as f:
            json.dump(truth, f, indent=1)
        out[case] = truth
    return {"ok": True, "cases": out}


if __name__ == "__main__":
    p = bx.parser(__doc__)
    p.add_argument("--root", default="tests")
    bx.cli(run, p)
