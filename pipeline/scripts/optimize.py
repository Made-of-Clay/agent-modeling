#!/usr/bin/env python3
"""Optimize a raw GLB for Three.js with gltf-transform: dedup, prune, weld, join, resize, KTX2, Meshopt.

Host Python 3.9+, no bpy. Runs the gltf-transform CLI through `node` (no shell, so paths with spaces or symbols are safe).
The package finds the CLI whether this is a repo checkout or installed as a dependency.
Steps, in order:
  dedup -> prune -> weld -> join (merge primitives that share a material = fewer draw calls)
  -> resize (to texture_budget.max_size) -> etc1s (base color, emissive) + uastc (normal, ORM)
  -> meshopt or draco: `compression` from pipeline/budgets.json (class override allowed); --draco forces Draco
KTX2 needs KTX-Software (`ktx`) on PATH; without it the KTX2 steps are skipped with a warning.
By default part names survive only in the raw GLB (join merges nodes), so name checks use the raw file.
--keep-names keeps one named node per part in the final GLB (for Three.js code that finds parts by name;
costs one draw call per part).

Usage:
  python pipeline/scripts/optimize.py assets/<name>/<name>.raw.glb assets/<name>/<name>.glb \\
      [--spec assets/<name>/spec.json | --max-size 1024] [--draco] [--no-ktx2] [--keep-names]
With --spec, also warns when the GLB is over the class `glb_bytes_max` (validate.py makes that a hard gate).
Prints one JSON report: ok, out, bytes_in, bytes_out, steps [{step, ok, ms}], ktx2, compression, glb, warnings.
Exit code: 0 ok, 1 a step failed, 2 bad arguments / missing tools.
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import budgets  # noqa: E402
import glb  # noqa: E402
import node_tools  # noqa: E402

PIPELINE = pathlib.Path(__file__).resolve().parents[1]
COLOR_SLOTS = "{baseColorTexture,emissiveTexture}"
DATA_SLOTS = "{normalTexture,occlusionTexture,metallicRoughnessTexture}"


def cli_cmd():
    """Command prefix for gltf-transform: package install via node, else a global install."""
    node = shutil.which("node")
    local_cli = node_tools.package_dir("@gltf-transform", "cli", "bin", "cli.js")
    if local_cli and node:
        return [node, str(local_cli)]
    global_cli = shutil.which("gltf-transform")
    return [global_cli] if global_cli else None


def plan(max_size, has_images, ktx2, draco, keep_names=False):
    steps = [("dedup", []), ("prune", []), ("weld", []), ("join", ["--keepNamed", "true"] if keep_names else [])]
    if has_images and max_size:
        steps.append(("resize", ["--width", str(max_size), "--height", str(max_size)]))
    if has_images and ktx2:
        steps += [("etc1s", ["--slots", COLOR_SLOTS]), ("uastc", ["--slots", DATA_SLOTS])]
    steps.append(("draco", []) if draco else ("meshopt", []))
    return steps


def run(src, out, max_size=None, spec=None, draco=False, no_ktx2=False, keep_names=False):
    warns, limits = [], None
    if spec:
        data = json.loads(pathlib.Path(spec).read_text("utf-8"))
        max_size = data["texture_budget"]["max_size"]
        limits = budgets.for_class(data["asset_class"])
    compression = limits["compression"] if limits else budgets.load()["compression"]
    draco = draco or compression == "draco"
    cmd = cli_cmd()
    if not cmd:
        return {"ok": False, "error": "gltf-transform not found: run `pnpm install` in the project (needs Node.js)"}, 2
    doc = glb.read(src)[0]
    has_images = bool(doc.get("images"))
    ktx2 = "not needed (no textures)"
    use_ktx = False
    if has_images and no_ktx2:
        ktx2 = "skipped: --no-ktx2"
    elif has_images and not shutil.which("ktx"):
        ktx2 = "skipped: KTX-Software 4.4.0+ (`ktx`) not on PATH"
        warns.append("textures stay PNG/JPEG; install KTX-Software for KTX2")
    elif has_images:
        use_ktx, ktx2 = True, "done"
    report_steps = []
    with tempfile.TemporaryDirectory() as tmp:
        cur = src
        for i, (name, args) in enumerate(plan(max_size, has_images, use_ktx, draco, keep_names)):
            nxt = os.path.join(tmp, f"{i}_{name}.glb")
            t0 = time.perf_counter()
            p = subprocess.run([*cmd, name, str(cur), nxt, *args], capture_output=True, text=True,
                               encoding="utf-8", errors="replace")
            ok = p.returncode == 0 and os.path.isfile(nxt)
            report_steps.append({"step": name, "ok": ok, "ms": round((time.perf_counter() - t0) * 1000)})
            if not ok:
                tail = (p.stderr or p.stdout).strip().splitlines()[-8:]
                return {"ok": False, "failed_step": name, "log_tail": tail, "steps": report_steps}, 1
            cur = nxt
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        shutil.copyfile(cur, out)
    if limits and os.path.getsize(out) > limits["glb_bytes_max"]:
        warns.append(f"over_glb_budget: {os.path.getsize(out)} bytes > {limits['glb_bytes_max']} "
                     f"for '{data['asset_class']}'")
    return {"ok": True, "out": str(out), "bytes_in": os.path.getsize(src), "bytes_out": os.path.getsize(out),
            "steps": report_steps, "ktx2": ktx2, "compression": "draco" if draco else "meshopt",
            "max_size": max_size, "glb": glb.summary(glb.read(out)[0]), "warnings": warns}, 0


def main(argv):
    pos = [a for i, a in enumerate(argv) if not a.startswith("--")
           and (i == 0 or argv[i - 1] not in ("--spec", "--max-size"))]
    if len(pos) != 2:
        print(__doc__)
        return 2
    opt = lambda k: argv[argv.index(k) + 1] if k in argv else None  # noqa: E731
    if not os.path.isfile(pos[0]):
        print(json.dumps({"ok": False, "error": f"input not found: {pos[0]}"}))
        return 2
    max_size = int(opt("--max-size")) if opt("--max-size") else None
    try:
        report, code = run(pos[0], pos[1], max_size=max_size, spec=opt("--spec"),
                           draco="--draco" in argv, no_ktx2="--no-ktx2" in argv,
                           keep_names="--keep-names" in argv)
    except (ValueError, KeyError, OSError) as ex:  # includes budgets.BudgetError
        report, code = {"ok": False, "error": f"{type(ex).__name__}: {ex}"}, 2
    print(json.dumps(report))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
