"""Template for one modeling step. Copy to assets/<name>/model_01.py (02, 03, ... for later steps) and edit.

Run from the project root:
  python .agents/skills/blender-core/scripts/run_in_blender.py --blend assets/<name>/<name>.blend assets/<name>/model_01.py

Rules: change only the parts named below; never rename or delete a part object; no Subdivision Surface modifier.
Mesh coordinates are local: (0, 0, 0) is the part's center (for mirror_x parts: the asset center line).
Units are meters. Z is up. The front of the asset faces -Y.
"""
import bmesh
import bpy


def part(name):
    ob = bpy.data.objects.get(name)
    if ob is None or ob.type != "MESH":
        raise SystemExit(f"no mesh object named {name!r}; names must match the spec exactly")
    return ob


def edit(name, fn):
    """Run fn(bm) on the part's mesh and write it back."""
    ob = part(name)
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    fn(bm)
    bm.normal_update()
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()


# ---- edits: one block per part, tier 1 parts first ----

def taper_top(bm):  # example: shrink the top ring of vertices to 80 %
    top = max(v.co.z for v in bm.verts)
    for v in bm.verts:
        if abs(v.co.z - top) < 1e-5:
            v.co.x *= 0.8
            v.co.y *= 0.8


edit("Body", taper_top)

# ---- always last ----
bpy.ops.wm.save_mainfile()
print("@@JSON@@" + '{"ok": true}')
