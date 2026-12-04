"""Tests for pipeline/scripts/export_glb.py. Needs Blender (skipped if run_in_blender can't find it).

Usage: python -I -m unittest discover -s pipeline/tests -v
"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
RUNNER = ROOT / ".agents" / "skills" / "blender-core" / "scripts" / "run_in_blender.py"
EXPORT = ROOT / "pipeline" / "scripts" / "export_glb.py"
CASES = ROOT / "pipeline" / "tests" / "blender_export_cases.py"
sys.path.insert(0, str(ROOT / "pipeline" / "scripts"))
import glb  # noqa: E402


def blender(*args):
    return subprocess.run([sys.executable, "-I", str(RUNNER), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


HAVE_BLENDER = blender("--which").returncode == 0


@unittest.skipUnless(HAVE_BLENDER, "Blender not found")
class ExportCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        p = blender(CASES, "--", cls.tmp.name)
        assert p.returncode == 0, p.stdout + p.stderr
        cls.r = json.loads(p.stdout.strip().splitlines()[-1])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def assertNear(self, a, b, tol=1e-3):
        for x, y in zip(sum(a, []), sum(b, [])):
            self.assertAlmostEqual(x, y, delta=tol)

    def test_good_exports_clean_glb(self):
        r = self.r["good"]
        self.assertTrue(r["ok"], r)
        g = r["glb"]
        self.assertEqual(g["version"], "2.0")
        self.assertEqual(sorted(g["nodes"]), ["Body", "Lid"])
        self.assertEqual(g["nodes_with_transform"], [], "transforms must be baked into the mesh")
        self.assertEqual(g["empty_nodes"], [], "parent empty must not be exported")
        self.assertEqual(g["materials"], ["M_Wood"])
        self.assertEqual(g["image_types"], ["image/png"])
        self.assertTrue(g["has_normals"])
        self.assertEqual(g["extensions_required"], [])
        # Blender x [-0.5,0.5], y [-1,1], z [0,1.2] after base-center -> glTF +Y up: (x, z, -y)
        self.assertNear(g["bounds"], [[-0.5, 0, -1], [0.5, 1.2, 1]])
        self.assertEqual(r["tris"], g["tris"])

    def test_good_leaves_scene_untouched(self):
        r = self.r["good"]
        self.assertTrue(r["scene_unchanged"])
        self.assertEqual(r["temp_left"], [])

    def test_negative_scale_center_origin(self):
        r = self.r["negative_scale"]
        self.assertTrue(r["ok"], r)
        self.assertNear(r["glb"]["bounds"], [[-0.5, -0.5, -0.5], [0.5, 0.5, 0.5]])

    def check_refused(self, case, codes):
        r = self.r[case]
        self.assertFalse(r["ok"])
        self.assertEqual(sorted({e["code"] for e in r["errors"]}), codes)
        self.assertNotIn("out", r, "refused exports must not write a file")

    def test_procedural_refused(self):
        self.check_refused("procedural", ["procedural_node"])

    def test_npot_refused(self):
        self.check_refused("npot", ["npot_texture"])

    def test_no_material_refused(self):
        self.check_refused("no_material", ["no_material"])

    def test_not_principled_refused(self):
        self.check_refused("not_principled", ["not_principled"])

    def test_orm_packs_into_one_texture(self):
        r = self.r["orm"]
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["orm_sources"], [0, 0], "occlusion and metallicRoughness must share one image")

    def test_procedural_into_gltf_output_refused(self):
        self.check_refused("procedural_occlusion", ["procedural_node"])


@unittest.skipUnless(HAVE_BLENDER, "Blender not found")
class ExportCli(unittest.TestCase):
    def test_default_scene_exports_and_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "cube.raw.glb")
            ok = blender(EXPORT, "--", "--out", out)
            self.assertEqual(ok.returncode, 0, ok.stdout)
            self.assertTrue(json.loads(ok.stdout)["ok"])
            self.assertEqual(glb.summary(glb.read(out)[0])["nodes"], ["Cube"])
            bad = blender(EXPORT, "--", "--out", out, "--objects", "Nope")
            self.assertEqual(bad.returncode, 1)
            self.assertIn("objects not found", bad.stdout)


class GlbReader(unittest.TestCase):
    def test_rejects_non_glb(self):
        with tempfile.NamedTemporaryFile(suffix=".glb", delete=False) as f:
            f.write(b"not a glb file at all")
        try:
            with self.assertRaises(ValueError):
                glb.read(f.name)
        finally:
            os.remove(f.name)


if __name__ == "__main__":
    unittest.main()
