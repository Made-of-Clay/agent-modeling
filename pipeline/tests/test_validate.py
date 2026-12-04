"""Tests for pipeline/scripts/validate.py. Needs Node + `pnpm install` in the project root (skipped otherwise).

Usage: python -I -m unittest discover -s pipeline/tests -v
"""
import copy
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "pipeline" / "scripts" / "validate.py"
sys.path.insert(0, str(ROOT / "pipeline" / "scripts"))
sys.path.insert(0, str(ROOT / "pipeline" / "tests"))
import budgets  # noqa: E402
import optimize  # noqa: E402
import validate  # noqa: E402
from fixture_glb import write_boxes  # noqa: E402

HAVE_TOOLS = optimize.cli_cmd() is not None and shutil.which("node") is not None
THIRD = round(1 / 3, 4)
SPEC = {
    "schema_version": 1, "name": "box", "asset_class": "prop",
    "dimensions_m": {"x": 3, "y": 1, "z": 1}, "origin": "base_center",
    "views": [{"image": "front.png", "view": "front"}],
    "parts": [
        {"name": "Body", "tier": 1, "primitive": "cube", "position": [-THIRD, 0, 0.5], "size": [THIRD, 1, 1],
         "tri_budget": 12, "material": "M_Test"},
        {"name": "Lid", "tier": 2, "primitive": "cube", "position": [THIRD, 0, 0.5], "size": [THIRD, 1, 1],
         "tri_budget": 12, "material": "M_Test"},
    ],
    "materials": [{"name": "M_Test", "base_color": "#808080", "color_source": "sampled",
                   "roughness": 0.5, "metallic": 0, "needs_texture": True}],
    "details": [{"name": "lid seam", "method": "model", "part": "Lid", "required": True}],
    "tri_budget_total": 100, "texture_budget": {"max_size": 128, "count": 1},
}


@unittest.skipUnless(HAVE_TOOLS, "Node or gltf-transform not installed")
class Validate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = pathlib.Path(cls.tmp.name)
        cls.good_raw = cls.dir / "good.raw.glb"
        cls.good_final = cls.dir / "good.glb"
        write_boxes(cls.good_raw)
        r, code = optimize.run(str(cls.good_raw), str(cls.good_final), max_size=128, no_ktx2=True)
        assert code == 0, r

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.case = pathlib.Path(tempfile.mkdtemp(dir=self.dir))
        shutil.copy(self.good_raw, self.case / "box.raw.glb")
        shutil.copy(self.good_final, self.case / "box.glb")

    def run_spec(self, mutate=None, raw_kw=None, optimize_raw=False):
        spec = copy.deepcopy(SPEC)
        if mutate:
            mutate(spec)
        (self.case / "spec.json").write_text(json.dumps(spec), "utf-8")
        if raw_kw is not None:
            write_boxes(self.case / "box.raw.glb", **raw_kw)
            if optimize_raw:
                optimize.run(str(self.case / "box.raw.glb"), str(self.case / "box.glb"), max_size=128, no_ktx2=True)
        return validate.run(self.case / "spec.json")

    def failed(self, *args, **kw):
        report, code = self.run_spec(*args, **kw)
        return report["failed"], code, report

    def test_good_asset_passes_every_gate(self):
        report, code = self.run_spec()
        self.assertEqual((report["failed"], code), ([], 0), report)
        names = [g["gate"] for g in report["gates"]]
        for gate in ("gltf_validator_raw", "gltf_validator_final", "parts_present", "tris", "textures",
                     "glb_size", "scale", "origin"):
            self.assertIn(gate, names)
        self.assertEqual(report["summary"]["draw_calls"], 1)
        self.assertTrue(any("EXT_meshopt_compression" in w for w in report["warnings"]),
                        "unsupported extensions must be reported, not hidden")

    def test_missing_part(self):
        failed, code, report = self.failed(lambda s: [s["parts"][1].update(name="Hinge"),
                                                      s["details"][0].update(part="Hinge")])
        self.assertEqual((failed, code), (["parts_present"], 1))
        self.assertIn("required features", report["gates"][3]["msg"])
        self.assertTrue(any(w.startswith("extra_nodes") for w in report["warnings"]))

    def test_scale_off(self):
        failed, _, _ = self.failed(lambda s: s["dimensions_m"].update(x=4))
        self.assertEqual(failed, ["scale"])

    def test_origin_mode_mismatch(self):
        failed, _, _ = self.failed(lambda s: s.update(origin="center"))
        self.assertEqual(failed, ["origin"])

    def test_tris_over_spec_total(self):
        def tight(s):
            s["tri_budget_total"] = 20
            for p in s["parts"]:
                p["tri_budget"] = 10
        failed, _, _ = self.failed(tight)
        self.assertEqual(failed, ["tris"])

    def test_npot_texture(self):
        failed, _, _ = self.failed(raw_kw={"image_size": 48}, optimize_raw=True)
        self.assertEqual(failed, ["textures"])

    def test_texture_over_spec_max_size(self):
        write_boxes(self.case / "box.glb", image_size=256)  # final GLB skipped the resize step
        failed, _, _ = self.failed()
        self.assertEqual(failed, ["textures"])

    def test_unapplied_transform(self):
        failed, _, _ = self.failed(raw_kw={"translate_lid": True})
        self.assertEqual(failed, ["transforms_applied", "scale", "origin"])

    def test_validator_error_in_raw(self):
        failed, _, report = self.failed(raw_kw={"bad_minmax": True})
        self.assertIn("gltf_validator_raw", failed)
        self.assertNotIn("gltf_validator_final", failed)

    def test_glb_over_class_size(self):
        data = budgets.load()
        data["classes"]["prop"]["glb_bytes_max"] = 1000
        path = self.case / "budgets.json"
        path.write_text(json.dumps(data), "utf-8")
        old, budgets.BUDGETS = budgets.BUDGETS, path
        self.addCleanup(setattr, budgets, "BUDGETS", old)
        failed, _, _ = self.failed()
        self.assertEqual(failed, ["glb_size"])

    def test_cli_exit_codes(self):
        (self.case / "spec.json").write_text(json.dumps(SPEC), "utf-8")
        ok = subprocess.run([sys.executable, "-I", str(SCRIPT), str(self.case / "spec.json")],
                            capture_output=True, text=True)
        self.assertEqual(ok.returncode, 0, ok.stdout)
        (self.case / "box.glb").unlink()
        missing = subprocess.run([sys.executable, "-I", str(SCRIPT), str(self.case / "spec.json")],
                                 capture_output=True, text=True)
        self.assertEqual(missing.returncode, 2)
        self.assertIn("optimize.py", missing.stdout)


if __name__ == "__main__":
    unittest.main()
