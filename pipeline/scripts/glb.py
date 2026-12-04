"""Read a .glb without any dependencies (stdlib only; works in host Python and Blender's Python).

Usage:
  python glb.py model.glb            # prints the summary as JSON
  from glb import read, summary      # summary(read(path)[0])
"""
import json
import struct
import sys

TRIANGLES = 4


def read(path):
    """Return (json_doc, bin_bytes) of a GLB file. Raises ValueError if it isn't one."""
    with open(path, "rb") as f:
        data = f.read()
    magic, version, length = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF" or version != 2:
        raise ValueError("not a glTF 2.0 binary (.glb)")
    off, doc, bin_ = 12, None, b""
    while off < min(length, len(data)):
        clen, ctype = struct.unpack_from("<II", data, off)
        chunk = data[off + 8:off + 8 + clen]
        if ctype == 0x4E4F534A:  # JSON
            doc = json.loads(chunk)
        elif ctype == 0x004E4942:  # BIN
            bin_ = chunk
        off += 8 + clen
    if doc is None:
        raise ValueError("GLB has no JSON chunk")
    return doc, bin_


def _prim_tris(doc, prim):
    if prim.get("mode", TRIANGLES) != TRIANGLES:
        return 0
    if "indices" in prim:
        return doc["accessors"][prim["indices"]]["count"] // 3
    return doc["accessors"][prim["attributes"]["POSITION"]]["count"] // 3


def has_transform(node):
    return any(k in node for k in ("matrix", "translation", "rotation", "scale"))


def bounds(doc):
    """World bounds [min, max] from POSITION accessor min/max. None if any mesh node has a transform
    (nested or transformed nodes need a full scene walk, which raw exports don't need)."""
    lo, hi = [float("inf")] * 3, [float("-inf")] * 3
    for node in doc.get("nodes", []):
        if "mesh" not in node:
            continue
        if has_transform(node):
            return None
        for prim in doc["meshes"][node["mesh"]]["primitives"]:
            acc = doc["accessors"][prim["attributes"]["POSITION"]]
            if "min" not in acc or "max" not in acc:
                return None
            lo = [min(a, b) for a, b in zip(lo, acc["min"])]
            hi = [max(a, b) for a, b in zip(hi, acc["max"])]
    return None if lo[0] == float("inf") else [lo, hi]


def image_size(data, mime=None):
    """(width, height) of PNG, JPEG, KTX2 or WebP bytes; None if unknown."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", data[16:24])
    if data[:12] == b"\xabKTX 20\xbb\r\n\x1a\n":
        return struct.unpack_from("<II", data, 20)
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        kind = data[12:16]
        if kind == b"VP8 ":
            w, h = struct.unpack_from("<HH", data, 26)
            return w & 0x3FFF, h & 0x3FFF
        if kind == b"VP8L":
            b = int.from_bytes(data[21:25], "little")
            return (b & 0x3FFF) + 1, ((b >> 14) & 0x3FFF) + 1
        if kind == b"VP8X":
            return int.from_bytes(data[24:27], "little") + 1, int.from_bytes(data[27:30], "little") + 1
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker, seg = data[i + 1], struct.unpack(">H", data[i + 2:i + 4])[0]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return w, h
            i += 2 + seg
    return None


def images(doc, bin_):
    """[{name, mime, size}] for images stored in the GLB binary chunk."""
    out = []
    for img in doc.get("images", []):
        size = None
        if "bufferView" in img:
            v = doc["bufferViews"][img["bufferView"]]
            start = v.get("byteOffset", 0)
            size = image_size(bin_[start:start + v["byteLength"]])
        out.append({"name": img.get("name"), "mime": img.get("mimeType"), "size": size})
    return out


def unused_materials(doc):
    used = {p["material"] for m in doc.get("meshes", []) for p in m.get("primitives", []) if "material" in p}
    return [m.get("name") or str(i) for i, m in enumerate(doc.get("materials", [])) if i not in used]


def draw_calls(doc):
    """Estimate: one draw call per primitive per mesh node (instancing not counted)."""
    meshes = doc.get("meshes", [])
    return sum(len(meshes[n["mesh"]]["primitives"]) for n in doc.get("nodes", []) if "mesh" in n)


def summary(doc):
    meshes = doc.get("meshes", [])
    prims = [p for m in meshes for p in m.get("primitives", [])]
    return {
        "generator": doc.get("asset", {}).get("generator"),
        "version": doc.get("asset", {}).get("version"),
        "nodes": [n.get("name") for n in doc.get("nodes", [])],
        "nodes_with_transform": [n.get("name") for n in doc.get("nodes", []) if has_transform(n)],
        "empty_nodes": [n.get("name") for n in doc.get("nodes", []) if "mesh" not in n and not n.get("children")],
        "meshes": len(meshes),
        "primitives": len(prims),
        "materials": [m.get("name") for m in doc.get("materials", [])],
        "images": len(doc.get("images", [])),
        "image_types": sorted({i.get("mimeType", "uri") for i in doc.get("images", [])}),
        "tris": sum(_prim_tris(doc, p) for p in prims),
        "has_normals": all("NORMAL" in p["attributes"] for p in prims) if prims else False,
        "bounds": bounds(doc),
        "extensions_used": doc.get("extensionsUsed", []),
        "extensions_required": doc.get("extensionsRequired", []),
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    print(json.dumps(summary(read(sys.argv[1])[0])))
