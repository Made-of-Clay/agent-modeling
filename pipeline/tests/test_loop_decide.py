"""Tests for pipeline/scripts/loop_decide.py (stdlib only).

Usage: python -I -m unittest discover -s pipeline/tests -v
"""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "pipeline" / "scripts" / "loop_decide.py"
sys.path.insert(0, str(ROOT / "pipeline" / "scripts"))
import loop_decide  # noqa: E402



def validate(failed=(), warnings=()):
    gates = [{"gate": g, "ok": g not in failed, "msg": f"{g} failed" if g in failed else ""}
             for g in ("spec", "parts_present", "tris", "scale", "glb_size")]
    return {"ok": not failed, "gates": gates, "warnings": list(warnings)}


def compare(iou=0.9, flipped=0.1, wrong=False, iou_min=0.8):
    return {"score": iou, "views": [{"view": "front", "iou": iou, "iou_flipped": flipped, "wrong_facing": wrong,
                                     "aspect_ref": 1.0, "aspect_model": 1.0, "diff": "renders/front_diff.png"}],
            "errors": [], "thresholds": {"iou_min": iou_min}}


class LoopDecide(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def step(self, v, c=None, reset=False):
        return loop_decide.run(self.dir, v, c, reset=reset)

    def test_all_good_ships(self):
        r = self.step(validate(), compare())
        self.assertEqual((r["action"], r["verdict"]), ("ship", "SHIP"))

    def test_warnings_ship_with_notes(self):
        r = self.step(validate(warnings=["extra_nodes: ['X']"]), compare())
        self.assertEqual((r["action"], r["verdict"]), ("ship", "SHIP_WITH_NOTES"))

    def test_no_compare_is_a_note_not_a_blocker(self):
        r = self.step(validate(), None)
        self.assertEqual((r["action"], r["verdict"]), ("ship", "SHIP_WITH_NOTES"))

    def test_first_failure_is_fix_with_prioritized_gaps(self):
        r = self.step(validate(failed=["tris", "parts_present"]), compare(iou=0.5))
        self.assertEqual((r["action"], r["verdict"]), ("fix", "NO_SHIP"))
        self.assertEqual([g["what"] for g in r["gaps"]], ["silhouette:front", "parts_present", "tris"])

    def test_wrong_facing_comes_first(self):
        r = self.step(validate(failed=["scale"]), compare(iou=0.3, flipped=0.9, wrong=True))
        self.assertEqual(r["gaps"][0]["what"], "wrong_facing:front")

    def test_gaps_capped_at_five_for_fix(self):
        many = validate(failed=["parts_present", "tris", "scale", "glb_size", "spec"])
        r = self.step(many, compare(iou=0.5))
        self.assertEqual(len(r["gaps"]), 5)

    def test_no_improvement_escalates(self):
        self.assertEqual(self.step(validate(), compare(iou=0.6))["action"], "fix")
        r = self.step(validate(), compare(iou=0.605))
        self.assertEqual(r["action"], "escalate")
        self.assertIn("no improvement", r["reason"])
        self.assertEqual(r["ask_user"]["choices"], ["accept", "edit_spec", "retry"])
        self.assertIn("renders/front_diff.png", r["ask_user"]["show"])

    def test_oscillation_escalates(self):
        b = loop_decide.budgets
        data = b.load()
        data["render_compare"]["max_iterations"] = 5  # room to oscillate before the cap
        path = pathlib.Path(self.dir) / "budgets.json"
        path.write_text(json.dumps(data), "utf-8")
        old, b.BUDGETS = b.BUDGETS, path
        self.addCleanup(setattr, b, "BUDGETS", old)
        self.step(validate(), compare(iou=0.5))
        self.assertEqual(self.step(validate(), compare(iou=0.7))["action"], "fix")
        r = self.step(validate(), compare(iou=0.6))  # back down: worse than the best attempt
        self.assertEqual((r["iteration"], r["action"]), (3, "escalate"))
        self.assertIn("oscillating", r["reason"])

    def test_fewer_blockers_counts_as_progress(self):
        self.step(validate(failed=["tris", "scale"]), compare(iou=0.6))
        r = self.step(validate(failed=["tris"]), compare(iou=0.6))
        self.assertEqual(r["action"], "fix")

    def test_iteration_cap_escalates(self):
        self.step(validate(), compare(iou=0.5))
        self.step(validate(), compare(iou=0.6))
        r = self.step(validate(), compare(iou=0.7))
        self.assertEqual((r["iteration"], r["action"]), (3, "escalate"))
        self.assertIn("cap", r["reason"])

    def test_passing_on_last_iteration_still_ships(self):
        self.step(validate(), compare(iou=0.5))
        self.step(validate(), compare(iou=0.6))
        self.assertEqual(self.step(validate(), compare(iou=0.9))["action"], "ship")

    def test_reset_starts_over(self):
        self.step(validate(), compare(iou=0.5))
        self.step(validate(), compare(iou=0.505))
        r = self.step(validate(), compare(iou=0.5), reset=True)
        self.assertEqual((r["iteration"], r["action"]), (1, "fix"))

    def test_ship_ends_the_loop(self):
        self.step(validate(), compare(iou=0.9))
        r = self.step(validate(failed=["scale"]), compare(iou=0.9))
        self.assertEqual((r["iteration"], r["action"]), (1, "fix"))

    def test_cli_exit_codes(self):
        d = pathlib.Path(self.dir)
        (d / "v.json").write_text(json.dumps(validate()), "utf-8")
        (d / "c.json").write_text(json.dumps(compare(iou=0.5)), "utf-8")
        run = lambda *a: subprocess.run([sys.executable, "-I", str(SCRIPT), self.dir, *a],  # noqa: E731
                                        capture_output=True, text=True)
        self.assertEqual(run("--validate", str(d / "v.json"), "--compare", str(d / "c.json")).returncode, 1)
        self.assertEqual(run("--validate", str(d / "v.json"), "--compare", str(d / "c.json")).returncode, 3)
        self.assertEqual(run("--validate", str(d / "v.json"), "--reset").returncode, 0)
        self.assertEqual(run("--validate", str(d / "missing.json")).returncode, 2)


if __name__ == "__main__":
    unittest.main()
