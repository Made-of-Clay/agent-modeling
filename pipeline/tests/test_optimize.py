"""Tests for pipeline/scripts/optimize.py. Needs Node + `pnpm install` in the project root (skipped otherwise).

Usage: python -I -m unittest discover -s pipeline/tests -v
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "pipeline" / "scripts" / "optimize.py"
sys.path.insert(0, str(ROOT / "pipeline" / "scripts"))
sys.path.insert(0, str(ROOT / "pipeline" / "tests"))
import budgets  # noqa: E402
import glb  # noqa: E402
import optimize  # noqa: E402
from fixture_glb import png_size, write_boxes  # noqa: E402

HAVE_CLI = optimize.cli_cmd() is not None
HAVE_KTX = shutil.which("ktx") is not None


def image_sizes(path):
    doc, bin_ = glb.read(path)
    out = []
    for img in doc.get("images", []):
        v = doc["bufferViews"][img["bufferView"]]
        data = bin_[v.get("byteOffset", 0):v.get("byteOffset", 0) + v["byteLength"]]
        out.append(png_size(data) if img.get("mimeType") == "image/png" else img.get("mimeType"))
    return out


@unittest.skipUnless(HAVE_CLI, "gltf-transform not installed (pnpm install in the project)")
class Optimize(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.src = os.path.join(self.tmp.name, "a.raw.glb")
        self.out = os.path.join(self.tmp.name, "a.glb")
        write_boxes(self.src, image_size=64)

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *args):
        p = subprocess.run([sys.executable, "-I", str(SCRIPT), *args], capture_output=True, text=True)
        return p.returncode, json.loads(p.stdout.strip().splitlines()[-1])

    def test_fixture_is_valid_input(self):
        s = glb.summary(glb.read(self.src)[0])
        self.assertEqual((s["tris"], s["primitives"], s["nodes"]), (24, 2, ["Body", "Lid"]))

    def test_default_pipeline(self):
        code, r = self.cli(self.src, self.out, "--max-size", "32")
        self.assertEqual(code, 0, r)
        steps = [s["step"] for s in r["steps"]]
        self.assertEqual(steps[:4], ["dedup", "prune", "weld", "join"])
        self.assertEqual(steps[-1], "meshopt")
        g = r["glb"]
        self.assertEqual(g["tris"], 24, "optimizing must not change the triangle count")
        self.assertEqual(g["primitives"], 1, "join should merge primitives sharing a material")
        self.assertIn("EXT_meshopt_compression", g["extensions_used"])
        if HAVE_KTX:
            self.assertEqual(r["ktx2"], "done")
            self.assertEqual(g["image_types"], ["image/ktx2"])
        else:
            self.assertTrue(r["ktx2"].startswith("skipped"))
            self.assertEqual(image_sizes(self.out), [(32, 32)], "resize to --max-size")

    def test_spec_sets_max_size(self):
        spec = os.path.join(self.tmp.name, "spec.json")
        pathlib.Path(spec).write_text(json.dumps({"asset_class": "prop",
                                                  "texture_budget": {"max_size": 16, "count": 1}}), "utf-8")
        code, r = self.cli(self.src, self.out, "--spec", spec, "--no-ktx2")
        self.assertEqual(code, 0, r)
        self.assertEqual(r["max_size"], 16)
        self.assertEqual(image_sizes(self.out), [(16, 16)])

    def test_keep_names_option(self):
        code, r = self.cli(self.src, self.out, "--keep-names", "--no-ktx2")
        self.assertEqual(code, 0, r)
        self.assertEqual(r["glb"]["nodes"], ["Body", "Lid"])
        self.assertEqual(r["glb"]["primitives"], 2)

    def test_draco_option(self):
        code, r = self.cli(self.src, self.out, "--draco", "--no-ktx2")
        self.assertEqual(code, 0, r)
        self.assertEqual(r["steps"][-1]["step"], "draco")
        self.assertIn("KHR_draco_mesh_compression", r["glb"]["extensions_used"])

    def with_budgets(self, compression="meshopt", glb_bytes_max=300000, class_compression=None):
        """Point budgets.py at a temporary budgets.json for one test."""
        data = budgets.load()
        data["compression"] = compression
        data["classes"]["prop"]["glb_bytes_max"] = glb_bytes_max
        if class_compression:
            data["classes"]["prop"]["compression"] = class_compression
        path = pathlib.Path(self.tmp.name) / "budgets.json"
        path.write_text(json.dumps(data), "utf-8")
        old, budgets.BUDGETS = budgets.BUDGETS, path
        self.addCleanup(setattr, budgets, "BUDGETS", old)
        spec = pathlib.Path(self.tmp.name) / "spec.json"
        spec.write_text(json.dumps({"asset_class": "prop", "texture_budget": {"max_size": 32, "count": 1}}), "utf-8")
        return str(spec)

    def test_budget_compression_default(self):
        self.with_budgets(compression="draco")
        r, code = optimize.run(self.src, self.out, no_ktx2=True)
        self.assertEqual((code, r["compression"]), (0, "draco"))

    def test_class_compression_override(self):
        spec = self.with_budgets(compression="meshopt", class_compression="draco")
        r, code = optimize.run(self.src, self.out, spec=spec, no_ktx2=True)
        self.assertEqual((code, r["compression"]), (0, "draco"))

    def test_over_glb_budget_warns(self):
        spec = self.with_budgets(glb_bytes_max=1000)
        r, code = optimize.run(self.src, self.out, spec=spec, no_ktx2=True)
        self.assertEqual(code, 0)
        self.assertTrue(any(w.startswith("over_glb_budget") for w in r["warnings"]), r["warnings"])

    def test_missing_input(self):
        code, r = self.cli(os.path.join(self.tmp.name, "nope.glb"), self.out)
        self.assertEqual(code, 2)
        self.assertFalse(r["ok"])


class Plan(unittest.TestCase):
    def test_no_images_skips_texture_steps(self):
        steps = [s for s, _ in optimize.plan(1024, has_images=False, ktx2=True, draco=False)]
        self.assertEqual(steps, ["dedup", "prune", "weld", "join", "meshopt"])

    def test_ktx_slots_split_color_and_data(self):
        steps = dict(optimize.plan(512, has_images=True, ktx2=True, draco=False))
        self.assertIn("baseColorTexture", steps["etc1s"][1])
        self.assertIn("normalTexture", steps["uastc"][1])


if __name__ == "__main__":
    unittest.main()
