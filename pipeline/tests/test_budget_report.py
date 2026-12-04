"""Tests for pipeline/scripts/budget_report.py and budgets.py.

budget_report needs Blender (skipped if run_in_blender can't find it).
Usage: python -I -m unittest discover -s pipeline/tests -v
"""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
RUNNER = ROOT / ".agents" / "skills" / "blender-core" / "scripts" / "run_in_blender.py"
CASES = ROOT / "pipeline" / "tests" / "blender_budget_cases.py"
sys.path.insert(0, str(ROOT / "pipeline" / "scripts"))
import budgets  # noqa: E402


def blender(*args):
    return subprocess.run([sys.executable, "-I", str(RUNNER), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


HAVE_BLENDER = blender("--which").returncode == 0


def codes(r, key="errors"):
    return sorted({x["code"] for x in r.get(key, [])})


@unittest.skipUnless(HAVE_BLENDER, "Blender not found")
class BudgetReport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        p = blender(CASES, "--", cls.tmp.name)
        assert p.returncode == 0, p.stdout + p.stderr
        cls.r = json.loads(p.stdout.strip().splitlines()[-1])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_within_budget(self):
        r = self.r["within_budget"]
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["warnings"], [])
        parts = {p["name"]: p for p in r["parts"]}
        self.assertEqual((parts["Body"]["tris"], parts["Body"]["left"]), (12, 0))
        self.assertEqual(parts["Handle"]["tris"], 24, "mirror modifier counts both halves")
        self.assertEqual(r["total"], {"tris": 36, "spec_max": 60, "class_max": 3000})

    def test_subdivision_is_an_error_and_over_budget(self):
        # one Subsurf level: Body 12 -> 48 tris; scene 48 + 24 = 72 > spec total 60
        self.assertEqual(codes(self.r["subdivision"]), ["over_total", "part_over_budget", "subdivision"])

    def test_bevel_segments_over_class_limit(self):
        self.assertIn("bevel_segments", codes(self.r["bevel_segments"]))

    def test_missing_part_and_extra_object(self):
        r = self.r["missing_and_extra"]
        self.assertEqual(codes(r), ["missing_part"])
        self.assertEqual(codes(r, "warnings"), ["extra_object"])

    def test_decimate_warns(self):
        r = self.r["decimate"]
        self.assertTrue(r["ok"], r)
        self.assertEqual(codes(r, "warnings"), ["decimate_used"])

    def test_scene_total_over_spec(self):
        self.assertEqual(codes(self.r["over_total"]), ["over_total"])

    def test_invalid_spec_stops_early(self):
        r = self.r["invalid_spec"]
        self.assertEqual(r["errors"][0]["code"], "spec_invalid")
        self.assertIn("over_class_budget", codes(r))


class Budgets(unittest.TestCase):
    def test_shipped_budgets_are_valid_and_ordered(self):
        data = budgets.load()
        c = data["classes"]
        for key in ("tris_max", "texture_max_size", "glb_bytes_max"):
            self.assertGreater(c["hero"][key], c["prop"][key], key)
            self.assertGreater(c["prop"][key], c["background"][key], key)

    def test_for_class_adds_compression_default(self):
        self.assertEqual(budgets.for_class("prop")["compression"], "meshopt")

    def test_unknown_class(self):
        with self.assertRaises(budgets.BudgetError):
            budgets.for_class("giant")

    def test_invalid_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "b.json"
            p.write_text('{"schema_version": 1}', "utf-8")
            with self.assertRaises(budgets.BudgetError):
                budgets.load(p)


if __name__ == "__main__":
    unittest.main()
