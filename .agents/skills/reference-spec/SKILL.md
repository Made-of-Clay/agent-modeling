---
name: reference-spec
description: Turn reference images of an object into a validated assets/<name>/spec.json (dimensions, parts, materials, detail plan, budgets) BEFORE any modeling. Use whenever a user gives a reference image or photo and wants a 3D model, GLB or Blender asset made from it.
license: MIT
metadata:
  author: agent-modeling
  version: "1.0.0"
  credits: "Analysis-first and coarse-to-fine ideas adapted from arjun988/blender-skills (MIT), references/reference-image-match.md"
---

# Reference Spec

Write a spec from the images, validate it, get it approved. **No modeling in this skill.** The modeling step reads only `spec.json` + the images.

## Steps
1. Create `assets/<name>/` (`name`: lowercase, `a-z0-9_`). Copy the reference images into it.
2. Copy [references/example.spec.json](references/example.spec.json) to `assets/<name>/spec.json` and replace every value.
3. Measure the orthographic images (front/back/left/right/top) with the one real size you know (from the user, or a
   known object in the image). It gives `dimensions_m`, a `profile` per view for part `position`/`size`, and `colors`:
   ```
   python .agents/skills/blender-core/scripts/run_in_blender.py pipeline/scripts/measure_reference.py -- --image front=assets/<name>/front.png --image left=assets/<name>/side.png --known z=0.095
   ```
   Known size covers only part of the object ("30 cm wide without the antenna")? Add `--known-within z=0-0.6`: measure x only where z is in that range (fractions, 0 = bottom).
4. Fill the fields in the order below.
5. Validate. Fix every error and run again until `"ok": true`:
   ```
   python pipeline/scripts/validate_spec.py assets/<name>/spec.json
   ```
6. Report to the user: the `summary`, every path in `uncertain`, and every warning. Ask them to approve or correct it. Do not start modeling until they approve.

## Fields, in order
| Field | How to fill it |
|---|---|
| `asset_class` | `hero` (close-up), `prop` (handheld / mid-distance), `background` (far away). Then print its limits: `python pipeline/scripts/budgets.py prop`. |
| `dimensions_m` | Real-world size in meters. x = width, y = depth, z = height. Copy from `measure_reference.py`. An axis no image shows (`missing`): estimate it and add a note. |
| `origin` | `base_center` unless the user says otherwise. |
| `views` | One entry per image. `view`: `front`, `back`, `left`, `right`, `top` (checked against the model) or `three_quarter` (not checked). Busy background? Add `mask`: a black/white silhouette image of the object. |
| `parts` | Use the measured `profile`: each band lists filled spans in spec coordinates; a span [a, b] is a part centered at (a+b)/2, (b-a) wide. A part partly hidden behind another (a mug handle's inner half): estimate its full extent and mark it `uncertain`. Tier 1 first: the 1–5 big masses that make the silhouette. Then tier 2 (secondary forms). Tier 3 only if it changes the silhouette. |
| `materials` | `base_color` from the measured `colors` (`color_source: sampled`); small low-share entries are usually highlights. Names start with `M_`. At most class `materials_max`; more colors than that → small parts take the nearest material's color (or one texture atlas), and say so in `notes`. |
| `details` | `[]` if nothing is smaller than a part. Everything smaller than a part: `model` only if it changes the silhouette, else `bake` or `texture`. Mark hero features `required: true`. |
| `tri_budget_total` | At most the class `tris_max`. Then split it over parts, tier 1 first. Leave ~10% of `tri_budget_total` unassigned for fixes. Rough cost: cube 12 tris, cylinder 4×segments, cone 2×segments, uv_sphere 2×segments×(rings−1), torus 2×segments×rings. |
| `texture_budget` | `max_size` ≤ class `texture_max_size`; `count` ≤ `texture_sets_max`. No textures (plain material colors): `0`/`0`. `vertex_colors: true` only where the class has `vertex_colors_ok`. |

## Coordinates (Blender: Z up, front faces -Y)
- `position`: the part's center as a fraction of the overall dimensions. x and y go from -0.5 to 0.5 (0 = the center of the whole object's bounding box, not of its main part). z goes from 0 (floor) to 1 (top).
- `size`: the part's extent as a fraction of the overall dimensions, each in (0, 1]: its bounding box **after** rotation, as seen in the images. The blockout works out the unrotated shape.
- Primitives start upright: cylinder and cone axis along z, torus lying flat (hole along z), plane flat. Turn them with `rotation_deg` [x, y, z] in degrees (a torus standing up like a mug handle: `[90, 0, 0]`; a rod leaning right: `[0, 25, 0]`).
- `cone` + `taper` (top radius ÷ bottom radius) makes a cut-off cone: `0.7` = flower pot narrowing upward, `1.3` = wider at the top.
- A part filling the whole object: `position [0, 0, 0.5]`, `size [1, 1, 1]`.
- Image axes: front/back image: width = x, height = z. Side (left/right): width = y (depth), height = z. Top: width = x, height = y.
- Left and right are as seen by someone facing the front: `left` = the side on your left (Blender -X), `right` = +X. Same for `views`.
- Symmetric left/right pair: describe the +x one and set `mirror_x: true`. Its `tri_budget` covers both. It mirrors across x = 0 (the bounding-box center), so use it only for pairs centered there; otherwise make two parts.

## Naming
Part names become the node names in the raw GLB (and in the final GLB with `optimize.py --keep-names`), so a person or Three.js code can find each piece.
- Name what the part **is**: `Body`, `Lid`, `LegFront`, `HandleGrip`. Never `Cube`, `Part1`, `Cylinder_02`.
- PascalCase, letters and digits only, plus an optional `_L`/`_R` side suffix. No spaces, dots or prefixes like `SM_`.
- Left/right pairs: one part with `mirror_x: true` and **no** side in the name. If the two sides differ, use `Handle_L` and `Handle_R`.
- Several of a kind that aren't a left/right pair: say what each one does (`KnobVolume`, `KnobTuning`), else number them (`Post1`, `Post2`).
- Materials: `M_` + capitalized name (`M_Wood`, `M_PaintRed`).
- Same name = same thing everywhere: details, parts and the modeling step use these exact names.

## Rules
- **If unsure of a value, set `"uncertain": true` on that object and continue. Do not invent detail.** Guessed colors use `color_source: estimated` + `uncertain: true`.
- Only describe what the images show. For hidden sides, write the assumption in `notes` and mark `uncertain`. Keep `notes` short: at most 300 characters (200 on a part).
- Prefer a few large parts over many small ones; small detail goes to `bake`/`texture`.
- Primitives: `cube`, `cylinder`, `cone`, `uv_sphere`, `ico_sphere`, `torus`, `plane`. Pick the closest one; modeling refines it.
- Budgets are hard limits. Never go over "just a little".

## Fixing validator errors
| code | fix |
|---|---|
| `schema` | Field missing, misspelled, or wrong type/value. `msg` says which. Compare with the example. |
| `tri_budget_exceeded` | Lower part `tri_budget`s, or raise `tri_budget_total` within the class limit. |
| `over_class_budget` | The value is over the class limit in `pipeline/budgets.json` (`msg` names it). Lower it, or ask the user whether the class is right. Don't edit `budgets.json` yourself. |
| `part_out_of_bounds` | Fix `position`/`size` so the part fits inside 0–1 (z) and ±0.5 (x, y), or enlarge `dimensions_m`. |
| `no_tier1_part` | Mark the biggest silhouette mass `tier: 1`. |
| `unknown_material` / `unknown_part` / `duplicate_name` | Names must match exactly and be unique. |
| `unused_material` | Delete it or assign it to a part. |
| `estimated_not_uncertain` | Add `"uncertain": true` to that material. |
| `bake_without_texture` / `texture_without_budget` | Set the part's material `needs_texture: true` and `texture_budget.count` ≥ 1, or change the detail to `model`. |
| `texture_budget_inconsistent` | `count` and `max_size` are both 0 or both > 0. |
| `missing_image` | Put the image next to `spec.json` or fix the path. |

Warnings don't block, but tell the user about each one. Name warnings (`generic_name`, `name_style`, `side_naming`, `unpaired_side`, `mirror_with_side_name`, `material_style`): rename per the Naming section, then rerun.
