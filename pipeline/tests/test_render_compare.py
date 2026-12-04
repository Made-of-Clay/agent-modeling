"""Tests for render_views.py and compare.py. Needs Blender (skipped if run_in_blender can't find it).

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
CASES = ROOT / "pipeline" / "tests" / "blender_compare_cases.py"


def blender(*args):
    return subprocess.run([sys.executable, "-I", str(RUNNER), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


HAVE_BLENDER = blender("--which").returncode == 0


@unittest.skipUnless(HAVE_BLENDER, "Blender not found")
class RenderCompare(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        p = blender(CASES, "--", cls.tmp.name)
        assert p.returncode == 0, p.stdout + p.stderr
        cls.r = json.loads(p.stdout.strip().splitlines()[-1])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def view(self, case):
        r = self.r[case]
        self.assertEqual(len(r["views"]), 1, r)
        return r, r["views"][0]

    def test_renders_written(self):
        r = self.r["render"]
        self.assertTrue(r["ok"], r)
        self.assertEqual(sorted(r["views"]), ["front", "left", "top"])
        self.assertTrue(all(os.path.isfile(p) for p in r["views"].values()))
        self.assertEqual(r["bbox_m"], [[-1.0, -0.5, 0.0], [1.0, 0.5, 1.5]])

    def test_measure_dimensions_from_known_height(self):
        m = self.r["measure"]
        self.assertTrue(m["ok"], m)
        for axis, want in {"x": 2.0, "y": 1.0, "z": 1.5}.items():  # y from the side view: needs it upright
            self.assertAlmostEqual(m["dimensions_m"][axis], want, delta=want * 0.03, msg=axis)
        self.assertEqual(m["missing"], [])

    def test_measure_known_size_of_part_of_the_object(self):
        m = self.r["measure_within"]
        self.assertAlmostEqual(m["dimensions_m"]["x"], 2.0, delta=0.06)
        self.assertAlmostEqual(m["dimensions_m"]["z"], 1.5, delta=0.05)

    def test_measure_colors(self):
        c = self.r["measure_within"]["views"][0]["colors"]  # photo.png: object drawn at 0.2 grey with noise
        self.assertEqual(len(c), 1, c)
        self.assertLess(abs(int(c[0]["hex"][1:3], 16) - 51), 20, c)

    def test_measure_profile_in_spec_coordinates(self):
        front = self.r["measure"]["views"][0]
        bottom, top = front["profile"][0]["x"], front["profile"][-1]["x"]
        self.assertEqual(len(bottom), 1)
        self.assertAlmostEqual(bottom[0][0], -0.5, delta=0.03)  # body: left half
        self.assertAlmostEqual(bottom[0][1], 0.0, delta=0.03)
        self.assertAlmostEqual(top[0][0], 0.0, delta=0.03)      # arm: +X half, at the top
        self.assertAlmostEqual(top[0][1], 0.5, delta=0.03)
        topview = self.r["measure"]["views"][2]
        self.assertEqual(set(topview["px"]), {"x", "y"})

    def test_identical_silhouette(self):
        r, v = self.view("same_alpha")
        self.assertTrue(r["ok"])
        self.assertEqual((v["iou"], v["mask_source"], v["wrong_facing"]), (1.0, "alpha", False))
        self.assertTrue(os.path.isfile(v["diff"]))

    def test_three_quarter_view_is_skipped(self):
        self.assertEqual(self.r["same_alpha"]["skipped"][0]["view"], "three_quarter")

    def test_mirrored_reference_is_wrong_facing(self):
        r, v = self.view("mirrored")
        self.assertFalse(r["ok"])
        self.assertTrue(v["wrong_facing"])
        self.assertGreater(v["iou_flipped"], v["iou"])

    def test_photo_on_plain_background(self):
        r, v = self.view("photo")
        self.assertTrue(r["ok"])
        self.assertEqual(v["mask_source"], "background")
        self.assertGreaterEqual(v["iou"], 0.95)

    def test_position_and_scale_dont_matter(self):
        _, v = self.view("scaled")
        self.assertGreaterEqual(v["iou"], 0.9)
        self.assertAlmostEqual(v["aspect_ref"], v["aspect_model"], delta=0.05)

    def test_explicit_mask_is_used(self):
        _, v = self.view("explicit_mask")
        self.assertEqual((v["mask_source"], v["iou"]), ("mask", 1.0))

    def test_wrong_shape_fails(self):
        r, v = self.view("square")
        self.assertFalse(r["ok"])
        self.assertLess(v["iou"], r["thresholds"]["iou_min"])

    def test_missing_render_is_an_error(self):
        r = self.r["missing_render"]
        self.assertFalse(r["ok"])
        self.assertIn("render_views.py", r["errors"][0])


if __name__ == "__main__":
    unittest.main()
