"""Tests for pipeline/scripts/validate_spec.py (stdlib only).

Usage: python -I -m unittest discover -s pipeline/tests -v
"""
import copy
import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "pipeline" / "scripts" / "validate_spec.py"
EXAMPLE = ROOT / ".agents" / "skills" / "reference-spec" / "references" / "example.spec.json"
_spec = importlib.util.spec_from_file_location("validate_spec", SCRIPT)
vs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vs)

BASE = {
    "schema_version": 1,
    "name": "crate",
    "asset_class": "prop",
    "dimensions_m": {"x": 0.6, "y": 0.4, "z": 0.4},
    "origin": "base_center",
    "views": [{"image": "ref_front.png", "view": "front"}],
    "parts": [
        {"name": "Body", "tier": 1, "primitive": "cube", "position": [0, 0, 0.45],
         "size": [1, 1, 0.9], "tri_budget": 12, "material": "M_Wood"},
        {"name": "Lid", "tier": 2, "primitive": "cube", "position": [0, 0, 0.95],
         "size": [1, 1, 0.1], "tri_budget": 12, "material": "M_Wood"},
        {"name": "Handle", "tier": 2, "primitive": "cube", "position": [0.48, 0, 0.6],
         "size": [0.04, 0.3, 0.1], "tri_budget": 24, "material": "M_Wood", "mirror_x": True},
    ],
    "materials": [
        {"name": "M_Wood", "base_color": "#8B5A2B", "color_source": "sampled",
         "roughness": 0.7, "metallic": 0, "needs_texture": True},
    ],
    "details": [{"name": "plank grooves", "method": "bake", "part": "Body", "required": False}],
    "tri_budget_total": 300,
    "texture_budget": {"max_size": 512, "count": 1},
}


def run(spec, spec_dir=None):
    return vs.validate(spec, spec_dir=spec_dir, check_files=spec_dir is not None)


def codes(report, key="errors"):
    return sorted({e["code"] for e in report[key]})


class ValidSpec(unittest.TestCase):
    def test_base_is_valid(self):
        r = run(copy.deepcopy(BASE))
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(r["summary"]["tris_planned"], 48)

    def test_example_file_is_valid(self):
        r = run(json.loads(EXAMPLE.read_text("utf-8")))
        self.assertTrue(r["ok"], r["errors"])


class SchemaErrors(unittest.TestCase):
    def check(self, mutate, code="schema"):
        s = copy.deepcopy(BASE)
        mutate(s)
        r = run(s)
        self.assertFalse(r["ok"])
        self.assertIn(code, codes(r))
        return r

    def test_missing_required(self):
        r = self.check(lambda s: s.pop("tri_budget_total"))
        self.assertTrue(any("tri_budget_total" in e["msg"] for e in r["errors"]))

    def test_unknown_field(self):
        self.check(lambda s: s.update(colour="red"))

    def test_bad_hex(self):
        r = self.check(lambda s: s["materials"][0].update(base_color="brown"))
        self.assertTrue(any(e["path"] == "$.materials[0].base_color" for e in r["errors"]))

    def test_bad_enum(self):
        self.check(lambda s: s["parts"][0].update(primitive="blob"))

    def test_material_name_prefix(self):
        self.check(lambda s: s["materials"][0].update(name="Wood"))

    def test_wrong_type(self):
        self.check(lambda s: s.update(tri_budget_total="300"))

    def test_bool_is_not_integer(self):
        self.check(lambda s: s.update(tri_budget_total=True))

    def test_non_power_of_two_texture(self):
        self.check(lambda s: s["texture_budget"].update(max_size=1000))

    def test_vec3_length(self):
        self.check(lambda s: s["parts"][0].update(size=[1, 1]))


class RuleErrors(unittest.TestCase):
    def check(self, mutate, code):
        s = copy.deepcopy(BASE)
        mutate(s)
        r = run(s)
        self.assertFalse(r["ok"], f"expected {code}")
        self.assertIn(code, codes(r))

    def test_tri_sum_over_total(self):
        self.check(lambda s: s.update(tri_budget_total=40), "tri_budget_exceeded")

    def test_unknown_material(self):
        self.check(lambda s: s["parts"][1].update(material="M_Steel"), "unknown_material")

    def test_unknown_detail_part(self):
        self.check(lambda s: s["details"][0].update(part="Lidd"), "unknown_part")

    def test_duplicate_part_name(self):
        self.check(lambda s: s["parts"][1].update(name="Body"), "duplicate_name")

    def test_no_tier1(self):
        self.check(lambda s: s["parts"][0].update(tier=2), "no_tier1_part")

    def test_part_outside_bounds(self):
        self.check(lambda s: s["parts"][2].update(position=[0.6, 0, 0.6]), "part_out_of_bounds")

    def test_size_zero(self):
        self.check(lambda s: s["parts"][2].update(size=[0, 0.3, 0.1]), "part_out_of_bounds")

    def test_estimated_color_needs_uncertain(self):
        self.check(lambda s: s["materials"][0].update(color_source="estimated"), "estimated_not_uncertain")

    def test_bake_needs_texture_material(self):
        self.check(lambda s: s["materials"][0].update(needs_texture=False), "bake_without_texture")

    def test_texture_needs_budget(self):
        self.check(lambda s: s.update(texture_budget={"max_size": 0, "count": 0}), "texture_without_budget")

    def test_budget_count_size_mismatch(self):
        self.check(lambda s: s["texture_budget"].update(count=0), "texture_budget_inconsistent")

    def test_unused_material(self):
        def add(s):
            s["materials"].append({"name": "M_Unused", "base_color": "#FFFFFF", "color_source": "sampled",
                                   "roughness": 0.5, "metallic": 0, "needs_texture": False})
        self.check(add, "unused_material")


class Warnings(unittest.TestCase):
    def test_estimated_and_uncertain_is_ok_but_listed(self):
        s = copy.deepcopy(BASE)
        s["materials"][0].update(color_source="estimated", uncertain=True)
        r = run(s)
        self.assertTrue(r["ok"], r["errors"])
        self.assertIn("$.materials[0]", r["uncertain"])

    def test_only_three_quarter_view_warns(self):
        s = copy.deepcopy(BASE)
        s["views"] = [{"image": "a.png", "view": "three_quarter"}]
        r = run(s)
        self.assertTrue(r["ok"])
        self.assertIn("no_silhouette_view", codes(r, "warnings"))

    def test_centered_mirror_warns(self):
        s = copy.deepcopy(BASE)
        s["parts"][2]["position"][0] = 0
        self.assertIn("mirror_on_center", codes(run(s), "warnings"))

    def test_many_materials_warns(self):
        s = copy.deepcopy(BASE)
        for i in range(3):
            name = f"M_Extra{i}"
            s["materials"].append({"name": name, "base_color": "#000000", "color_source": "sampled",
                                   "roughness": 0.5, "metallic": 0, "needs_texture": False})
            s["parts"][1 if i < 2 else 2]["material"] = name
        s["parts"][0]["material"] = "M_Wood"
        r = run(s)
        self.assertIn("many_materials", codes(r, "warnings"))


class ClassBudgets(unittest.TestCase):
    def check(self, mutate, code="over_class_budget"):
        s = copy.deepcopy(BASE)
        mutate(s)
        r = run(s)
        self.assertFalse(r["ok"])
        self.assertIn(code, codes(r))
        return r

    def test_total_tris_over_class_limit(self):
        r = self.check(lambda s: s.update(tri_budget_total=3001))
        self.assertTrue(any("3000" in e["msg"] for e in r["errors"]))

    def test_vertex_colors_only_where_class_allows(self):
        self.check(lambda s: s["texture_budget"].update(vertex_colors=True), "vertex_colors_not_allowed")
        s = copy.deepcopy(BASE)
        s.update(asset_class="background")
        s["texture_budget"]["vertex_colors"] = True
        self.assertNotIn("vertex_colors_not_allowed", codes(run(s)))

    def test_texture_size_over_class_limit(self):
        self.check(lambda s: s["texture_budget"].update(max_size=2048))

    def test_texture_sets_over_class_limit(self):
        self.check(lambda s: s["texture_budget"].update(count=2))

    def test_same_values_fine_for_hero(self):
        s = copy.deepcopy(BASE)
        s.update(asset_class="hero", tri_budget_total=3001)
        s["texture_budget"].update(max_size=2048, count=2)
        self.assertTrue(run(s)["ok"])

    def test_materials_over_class_limit_warns(self):
        def three(s):
            for i in range(2):
                s["materials"].append({"name": f"M_Extra{i}", "base_color": "#000000", "color_source": "sampled",
                                       "roughness": 0.5, "metallic": 0, "needs_texture": False})
                s["parts"][i + 1]["material"] = f"M_Extra{i}"
        s = copy.deepcopy(BASE)
        three(s)
        r = run(s)
        self.assertTrue(r["ok"], r["errors"])
        self.assertIn("many_materials", codes(r, "warnings"))

    def test_summary_shows_class_limits(self):
        r = run(copy.deepcopy(BASE))
        self.assertEqual(r["summary"]["class_limits"]["tris_max"], 3000)

    def test_invalid_budgets_file_is_reported(self):
        with tempfile.TemporaryDirectory() as d:
            bad = pathlib.Path(d) / "budgets.json"
            bad.write_text(json.dumps({"schema_version": 1, "compression": "zip", "classes": {}}), "utf-8")
            r = vs.validate(copy.deepcopy(BASE), check_files=False, budgets_path=bad)
            self.assertFalse(r["ok"])
            self.assertIn("budgets_invalid", codes(r))


class Naming(unittest.TestCase):
    def warn_codes(self, mutate):
        s = copy.deepcopy(BASE)
        mutate(s)
        r = run(s)
        self.assertTrue(r["ok"], r["errors"])
        return codes(r, "warnings")

    def rename_part(self, i, name, **extra):
        def f(s):
            s["parts"][i]["name"] = name
            s["parts"][i].update(extra)
        return f

    def test_base_names_are_clean(self):
        self.assertEqual(run(copy.deepcopy(BASE))["warnings"], [])

    def test_generic_names_warn(self):
        for name in ("Cube", "Part1", "Cylinder_02", "Object", "Mesh3", "plane"):
            self.assertIn("generic_name", self.warn_codes(self.rename_part(2, name)), name)

    def test_descriptive_names_do_not_warn_generic(self):
        for name in ("CubeHolder", "Planet", "PartitionWall", "Handle2"):
            self.assertNotIn("generic_name", self.warn_codes(self.rename_part(2, name)), name)

    def test_style_warns_for_non_pascal_case(self):
        for name in ("lid_hinge", "Lid_Hinge", "handle"):
            self.assertIn("name_style", self.warn_codes(self.rename_part(2, name)), name)

    def test_side_words_warn_and_suffix_is_ok(self):
        for name in ("HandleLeft", "HandleL", "Handle_Left", "HandleRight"):
            self.assertIn("side_naming", self.warn_codes(self.rename_part(2, name)), name)
        c = self.warn_codes(self.rename_part(2, "Handle_L"))
        self.assertNotIn("side_naming", c)
        self.assertNotIn("name_style", c)

    def test_unpaired_side_warns_until_pair_exists(self):
        self.assertIn("unpaired_side", self.warn_codes(self.rename_part(2, "Handle_L", mirror_x=False)))

        def pair(s):
            s["parts"][2].update(name="Handle_L", mirror_x=False)
            s["parts"].append(dict(s["parts"][2], name="Handle_R", position=[-0.48, 0, 0.6]))
            s["tri_budget_total"] = 400
        self.assertNotIn("unpaired_side", self.warn_codes(pair))

    def test_mirror_x_with_side_name_warns(self):
        self.assertIn("mirror_with_side_name", self.warn_codes(self.rename_part(2, "Handle_L")))

    def test_material_name_style(self):
        def f(s):
            s["materials"][0]["name"] = "M_wood"
            for p in s["parts"]:
                p["material"] = "M_wood"
        self.assertIn("material_style", self.warn_codes(f))

    def test_names_dont_block(self):
        s = copy.deepcopy(BASE)
        s["parts"][2]["name"] = "Cube"
        self.assertTrue(run(s)["ok"])


class Files(unittest.TestCase):
    def test_missing_image_is_error_and_present_is_ok(self):
        with tempfile.TemporaryDirectory() as d:
            r = run(copy.deepcopy(BASE), spec_dir=pathlib.Path(d))
            self.assertIn("missing_image", codes(r))
            (pathlib.Path(d) / "ref_front.png").write_bytes(b"x")
            self.assertTrue(run(copy.deepcopy(BASE), spec_dir=pathlib.Path(d))["ok"])


class Cli(unittest.TestCase):
    def cli(self, *args):
        return subprocess.run([sys.executable, "-I", str(SCRIPT), *args], capture_output=True, text=True)

    def test_cli_ok_and_fail_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "spec.json"
            (pathlib.Path(d) / "ref_front.png").write_bytes(b"x")
            p.write_text(json.dumps(BASE), "utf-8")
            ok = self.cli(str(p))
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            self.assertTrue(json.loads(ok.stdout)["ok"])
            bad = dict(BASE, tri_budget_total=10)
            p.write_text(json.dumps(bad), "utf-8")
            fail = self.cli(str(p))
            self.assertEqual(fail.returncode, 1)
            self.assertFalse(json.loads(fail.stdout)["ok"])

    def test_cli_unreadable_json(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "spec.json"
            p.write_text("{not json", "utf-8")
            r = self.cli(str(p))
            self.assertEqual(r.returncode, 2)
            self.assertIn("invalid_json", r.stdout)


if __name__ == "__main__":
    unittest.main()
