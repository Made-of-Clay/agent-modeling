"""End-to-end test of the asset-from-reference flow: blockout -> export -> optimize -> check_asset.

Needs Blender and `pnpm install` in the project root (skipped otherwise). Slow (several Blender launches).
The reference image is a render of the blockout itself, so the first check must ship; then the spec is changed so
the scale gate fails, which must give `fix`, and the same failure again must escalate.

Usage: python -I -m unittest discover -s pipeline/tests -p test_asset_flow.py -v
"""
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
RUNNER = ROOT / ".agents" / "skills" / "blender-core" / "scripts" / "run_in_blender.py"
SCRIPTS = ROOT / "pipeline" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import node_tools  # noqa: E402
EXAMPLE = ROOT / ".agents" / "skills" / "reference-spec" / "references" / "example.spec.json"


def run(*args):
    return subprocess.run([sys.executable, "-I", *map(str, args)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def last_json(p):
    return json.loads(p.stdout.strip().splitlines()[-1])


HAVE_BLENDER = run(RUNNER, "--which").returncode == 0
HAVE_NODE_TOOLS = node_tools.package_dir("@gltf-transform", "cli") is not None


@unittest.skipUnless(HAVE_BLENDER and HAVE_NODE_TOOLS, "needs Blender and the Node tools")
class AssetFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = cls.dir = pathlib.Path(cls.tmp.name) / "fire_extinguisher"
        d.mkdir()
        spec = json.loads(EXAMPLE.read_text("utf-8"))
        spec["parts"].append({"name": "Foot", "tier": 2, "primitive": "cube", "position": [0.3, 0, 0.05],
                              "size": [0.2, 0.3, 0.1], "tri_budget": 24, "material": "M_Metal", "mirror_x": True})
        # thin rod 0.2 m long, 0.01 m thick, tilted 30 degrees about Y; size = its bounding box after rotation
        spec["parts"].append({"name": "Rod", "tier": 3, "primitive": "cylinder", "position": [0.2, 0, 0.5],
                              "size": [0.6037, 0.0556, 0.324], "rotation_deg": [0, 30, 0], "segments": 8,
                              "tri_budget": 32, "material": "M_Metal"})
        cls.spec = d / "spec.json"
        cls.spec.write_text(json.dumps(spec), "utf-8")
        cls.blend, cls.raw, cls.glb = d / "fire_extinguisher.blend", d / "fire_extinguisher.raw.glb", d / "fire_extinguisher.glb"

        cls.blockout = run(RUNNER, SCRIPTS / "blockout.py", "--", "--spec", cls.spec)
        cls.again = run(RUNNER, SCRIPTS / "blockout.py", "--", "--spec", cls.spec)
        cls.rod = run(RUNNER, "--blend", cls.blend, "--expr",
                      "import bmesh, bpy; bm = bmesh.new(); bm.from_mesh(bpy.data.objects['Rod'].data); "
                      "print('ROD', bm.calc_volume())")
        cls.export = run(RUNNER, "--blend", cls.blend, SCRIPTS / "export_glb.py", "--", "--out", cls.raw)
        cls.optimize = run(SCRIPTS / "optimize.py", cls.raw, cls.glb, "--spec", cls.spec)
        refs = d / "refsrc"
        run(RUNNER, SCRIPTS / "render_views.py", "--", "--glb", cls.raw, "--out", refs, "--views", "front")
        shutil.copy(refs / "front.png", d / "ref_front.png")
        shutil.copy(refs / "front.png", d / "ref_3q.png")
        cls.first = run(SCRIPTS / "check_asset.py", cls.spec)
        cls.first_report = (d / "reports" / "report.md").read_text("utf-8")

        spec["dimensions_m"]["z"] = 0.8  # model is 0.55 m tall -> scale gate fails
        cls.spec.write_text(json.dumps(spec), "utf-8")
        cls.second = run(SCRIPTS / "check_asset.py", cls.spec)
        cls.third = run(SCRIPTS / "check_asset.py", cls.spec)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_blockout_builds_named_parts_within_budget(self):
        self.assertEqual(self.blockout.returncode, 0, self.blockout.stdout + self.blockout.stderr)
        r = last_json(self.blockout)
        self.assertEqual([p["name"] for p in r["parts"]], ["Body", "Dome", "Valve", "Handle", "Hose", "Foot", "Rod"])
        self.assertEqual(r["over_budget"], [])
        self.assertEqual({p["name"]: p["tris"] for p in r["parts"]}["Foot"], 24)  # mirrored cube: 2 x 12

    def test_blockout_keeps_tilted_rod_thin(self):
        line = next(ln for ln in self.rod.stdout.splitlines() if ln.startswith("ROD"))
        volume = float(line.split()[1])  # true rod ~1.4e-5 m3; stretched after rotation it was a ~2e-4 slab
        self.assertLess(volume, 2.5e-5, self.rod.stdout)
        self.assertGreater(volume, 0.8e-5)

    def test_blockout_refuses_to_overwrite(self):
        self.assertEqual(self.again.returncode, 1)
        self.assertIn("--force", last_json(self.again)["errors"][0])

    def test_export_and_optimize(self):
        self.assertTrue(last_json(self.export)["ok"], self.export.stdout)
        self.assertTrue(last_json(self.optimize)["ok"], self.optimize.stdout)

    def test_first_check_ships(self):
        self.assertEqual(self.first.returncode, 0, self.first.stdout + self.first.stderr)
        r = last_json(self.first)
        self.assertEqual((r["action"], r["iteration"], r["score"]), ("ship", 1, 1.0))
        self.assertIn("| scale | pass |", self.first_report)
        self.assertIn("## Versions", self.first_report)
        self.assertIn("0 ± 0.0055", self.first_report)  # written as UTF-8, not \u escapes
        for f in ("validate.json", "compare.json", "report.json", "history.json"):
            self.assertTrue((self.dir / "reports" / f).is_file(), f)

    def test_failed_gate_gives_fix_then_escalates(self):
        self.assertEqual(self.second.returncode, 1, self.second.stdout)
        r = last_json(self.second)
        self.assertEqual((r["action"], r["verdict"]), ("fix", "NO_SHIP"))
        self.assertIn("scale", [g["what"] for g in r["gaps"]])
        self.assertEqual(self.third.returncode, 3, self.third.stdout)
        r = last_json(self.third)
        self.assertEqual(r["action"], "escalate")
        self.assertEqual(r["ask_user"]["choices"], ["accept", "edit_spec", "retry"])


if __name__ == "__main__":
    unittest.main()
