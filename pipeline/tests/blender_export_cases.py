"""Build test scenes in Blender and run export_glb.run() on each. One Blender launch for all cases.

Usage: blender -b --factory-startup -P blender_export_cases.py -- <out_dir>
Emits one @@JSON@@ line: {case_name: result_dict}.
"""
import math
import os
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import export_glb  # noqa: E402
import _bpyx as bx  # noqa: E402  (export_glb put blender-core/scripts on sys.path)


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def image(name, w, h):
    img = bpy.data.images.new(name, w, h)
    img.pixels[:] = [0.5] * (w * h * 4)
    img.pack()
    return img


def material(name, tex=None, shader="BSDF_PRINCIPLED", extra=None):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    out = bx.node(nt, "OUTPUT_MATERIAL")
    bsdf = bx.node(nt, "BSDF_PRINCIPLED")
    if shader != "BSDF_PRINCIPLED":
        em = nt.nodes.new("ShaderNodeEmission")
        nt.links.new(em.outputs[0], out.inputs["Surface"])
    if tex:
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = tex
        nt.links.new(t.outputs["Color"], bsdf.inputs["Base Color"])
    if extra:
        n = nt.nodes.new(extra)
        nt.links.new(n.outputs[0], bsdf.inputs["Base Color"])
    return m


def cube(name, mat=None, loc=(0, 0, 0), scale=(1, 1, 1), rot_z=0.0, parent=None):
    me = bpy.data.meshes.new(name)
    s = 0.5
    verts = [(x, y, z) for x in (-s, s) for y in (-s, s) for z in (-s, s)]
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    me.from_pydata(verts, [], faces)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    ob.location, ob.scale, ob.rotation_euler = loc, scale, (0, 0, rot_z)
    if parent:
        ob.parent = parent
    if mat:
        me.materials.append(mat)
    return ob


def snapshot():
    bpy.context.view_layer.update()
    return sorted((o.name, tuple(round(v, 4) for v in o.matrix_world.translation),
                   tuple(round(v, 4) for v in o.scale)) for o in bpy.data.objects)


def case_good(out):
    m = material("M_Wood", tex=image("T_Wood", 64, 32))
    root = bpy.data.objects.new("Root", None)
    bpy.context.scene.collection.objects.link(root)
    root.location = (3, 4, 5)
    cube("Body", m, loc=(0, 0, 0.5), scale=(2, 1, 1), rot_z=math.pi / 2, parent=root)
    lid = cube("Lid", m, loc=(0, 0, 1.1), scale=(1, 2, 0.2), parent=root)
    lid.modifiers.new("Bevel", "BEVEL").width = 0.02
    before = snapshot()
    res = export_glb.run(out=os.path.join(out, "good.raw.glb"))
    res["scene_unchanged"] = snapshot() == before
    res["temp_left"] = [o.name for o in bpy.data.objects if "__" in o.name]
    return res


def case_negative_scale(out):
    cube("Mirrored", material("M_A"), scale=(-1, 1, 1))
    return export_glb.run(out=os.path.join(out, "neg.raw.glb"), origin="center")


def case_procedural(out):
    cube("Body", material("M_Noise", extra="ShaderNodeTexNoise"))
    return export_glb.run(out=os.path.join(out, "proc.raw.glb"))


def case_npot(out):
    cube("Body", material("M_Npot", tex=image("T_Npot", 100, 64)))
    return export_glb.run(out=os.path.join(out, "npot.raw.glb"))


def case_no_material(out):
    cube("Body")
    return export_glb.run(out=os.path.join(out, "nomat.raw.glb"))


def case_not_principled(out):
    cube("Body", material("M_Emit", shader="EMISSION"))
    return export_glb.run(out=os.path.join(out, "emit.raw.glb"))


def orm_material(occlusion_from_noise=False):
    w = h = 32
    img = bpy.data.images.new("T_ORM", w, h)
    img.pixels[:] = [c for y in range(h) for x in range(w) for c in (x / w, y / h, 0.5, 1)]
    img.pack()
    m = bpy.data.materials.new("M_ORM")
    m.use_nodes = True
    nt = m.node_tree
    bsdf = bx.node(nt, "BSDF_PRINCIPLED")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(tex.outputs["Color"], sep.inputs[0])
    nt.links.new(sep.outputs[1], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs[2], bsdf.inputs["Metallic"])
    grp = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
    grp.interface.new_socket("Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
    gnode = nt.nodes.new("ShaderNodeGroup")
    gnode.node_tree = grp
    src = nt.nodes.new("ShaderNodeTexNoise").outputs[0] if occlusion_from_noise else sep.outputs[0]
    nt.links.new(src, gnode.inputs["Occlusion"])
    return m


def case_orm(out):
    cube("Body", orm_material())
    res = export_glb.run(out=os.path.join(out, "orm.raw.glb"))
    if res["ok"]:
        mat = export_glb.glb.read(res["out"])[0]
        doc_mat = mat["materials"][0]
        source = lambda t: mat["textures"][t["index"]]["source"]  # noqa: E731
        res["orm_sources"] = [source(doc_mat["occlusionTexture"]),
                              source(doc_mat["pbrMetallicRoughness"]["metallicRoughnessTexture"])]
    return res


def case_procedural_occlusion(out):
    cube("Body", orm_material(occlusion_from_noise=True))
    return export_glb.run(out=os.path.join(out, "prococc.raw.glb"))


def main():
    out = bx.argv()[0]
    results = {}
    for name, fn in [(k, v) for k, v in globals().items() if k.startswith("case_")]:
        reset()
        try:
            results[name[5:]] = fn(out)
        except Exception as ex:
            results[name[5:]] = {"ok": False, "crash": f"{type(ex).__name__}: {ex}"}
    bx.emit(results)


if __name__ == "__main__":
    main()
