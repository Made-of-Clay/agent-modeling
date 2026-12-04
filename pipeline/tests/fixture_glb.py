"""Write small test GLBs with the stdlib only (no Blender needed).

Usage: from fixture_glb import write_boxes; write_boxes(path, image_size=64)
Two named box nodes (24 tris), one shared material with an embedded PNG base color texture.
"""
import json
import struct
import zlib

FACES = [  # normal, then 4 corners (counter-clockwise seen from outside)
    ((1, 0, 0), [(1, -1, -1), (1, 1, -1), (1, 1, 1), (1, -1, 1)]),
    ((-1, 0, 0), [(-1, -1, 1), (-1, 1, 1), (-1, 1, -1), (-1, -1, -1)]),
    ((0, 1, 0), [(-1, 1, -1), (-1, 1, 1), (1, 1, 1), (1, 1, -1)]),
    ((0, -1, 0), [(-1, -1, 1), (-1, -1, -1), (1, -1, -1), (1, -1, 1)]),
    ((0, 0, 1), [(-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]),
    ((0, 0, -1), [(1, -1, -1), (-1, -1, -1), (-1, 1, -1), (1, 1, -1)]),
]


def png(w, h):
    """Gradient RGB PNG (not a solid color, which `prune` would replace with a factor)."""
    raw = b"".join(b"\x00" + b"".join(bytes((x * 255 // w, y * 255 // h, 128)) for x in range(w))
                   for y in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def png_size(data):
    return struct.unpack(">II", data[16:24])


def _box(offset_x):
    pos, nrm, uv, idx = [], [], [], []
    for n, corners in FACES:
        base = len(pos)
        for (x, y, z), (u, v) in zip(corners, [(0, 1), (1, 1), (1, 0), (0, 0)]):
            pos.append((x * 0.5 + offset_x, y * 0.5 + 0.5, z * 0.5))
            nrm.append(n)
            uv.append((u, v))
        idx += [base, base + 1, base + 2, base, base + 2, base + 3]
    return pos, nrm, uv, idx


def write_boxes(path, image_size=64, translate_lid=False, bad_minmax=False, names=("Body", "Lid")):
    """Boxes centered on x (bounds x -1.5..1.5, y 0..1, z -0.5..0.5 in glTF +Y up).
    translate_lid: give the Lid node a translation (an unapplied transform).
    bad_minmax: wrong POSITION max on the first mesh (a glTF-Validator error)."""
    blob, views, accessors, meshes, nodes = bytearray(), [], [], [], []

    def add_view(data, target=None):
        while len(blob) % 4:
            blob.append(0)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data)}
                     | ({"target": target} if target else {}))
        blob.extend(data)
        return len(views) - 1

    def add_acc(values, comp, typ, target, fmt, minmax=False):
        flat = [c for v in values for c in (v if isinstance(v, tuple) else (v,))]
        view = add_view(struct.pack(f"<{len(flat)}{fmt}", *flat), target)
        acc = {"bufferView": view, "componentType": comp, "count": len(values), "type": typ}
        if minmax:
            acc["min"] = [min(v[i] for v in values) for i in range(3)]
            acc["max"] = [max(v[i] for v in values) for i in range(3)]
        accessors.append(acc)
        return len(accessors) - 1

    for name, ox in zip(names, (-1.0, 1.0)):
        pos, nrm, uv, idx = _box(ox)
        pos_acc = add_acc(pos, 5126, "VEC3", 34962, "f", True)
        if bad_minmax and not meshes:
            accessors[pos_acc]["max"] = [9.0, 9.0, 9.0]
        prim = {"attributes": {"POSITION": pos_acc,
                               "NORMAL": add_acc(nrm, 5126, "VEC3", 34962, "f"),
                               "TEXCOORD_0": add_acc(uv, 5126, "VEC2", 34962, "f")},
                "indices": add_acc(idx, 5123, "SCALAR", 34963, "H"), "material": 0}
        meshes.append({"name": name, "primitives": [prim]})
        nodes.append({"name": name, "mesh": len(meshes) - 1})
        if translate_lid and name == "Lid":
            nodes[-1]["translation"] = [0.0, 0.5, 0.0]
    image_view = add_view(png(image_size, image_size))
    doc = {"asset": {"version": "2.0", "generator": "fixture_glb"}, "scene": 0,
           "scenes": [{"nodes": list(range(len(nodes)))}], "nodes": nodes, "meshes": meshes,
           "materials": [{"name": "M_Test", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
           "textures": [{"source": 0}], "images": [{"bufferView": image_view, "mimeType": "image/png"}],
           "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(blob)}]}
    js = json.dumps(doc, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    while len(blob) % 4:
        blob.append(0)
    body = (struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(blob), 0x004E4942) + bytes(blob))
    with open(path, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body)
