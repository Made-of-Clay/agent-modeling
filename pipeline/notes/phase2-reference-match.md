# Phase 2: what we take from arjun988/blender-skills

Source: https://github.com/arjun988/blender-skills @ `904f095d8f36a6e72adaebb08d07f884a074743d` (2026-11-06), MIT,
"Copyright (c) 2026 blender-skills contributors". Local reference checkout at `vendor/arjun988-blender-skills/` (not distributed).

Files read (`.claude/skills/`; the `.cursor/skills/` copy is identical):
`references/reference-image-match.md`, `references/reference-analysis-template.md`,
`references/visual-match-checklist.md`, `references/validation-checklist.md`, `lowpoly-style/SKILL.md`,
`lowpoly-style/references/ps1-aesthetic.md`, `qa-review/SKILL.md`, `references/polycount-budgets.md`.

These are **design inputs for Phases 3, 5, 6 and 7**. Nothing is copied verbatim. Our skills adapt the ideas and
credit the source.

## Overall assessment

Good ideas, but the wrong form for small models:
- Written for a live Blender MCP session (`get_viewport_screenshot`), not headless scripts.
- Visual checks are self-graded (Match / Close / Miss, "≥ 8/10 categories"). A weak model grading its own screenshot is
  the failure mode we're designing out.
- Much of it covers cinematic scenes (camera rigs, lighting, AgX grading, emission animation, spaceship hulls). Three.js
  supplies lighting and camera at runtime, so none of that belongs in a GLB asset spec.

What survives is the **structure**: analyze before modeling, build coarse to fine, fix gaps in priority order, cap the
iterations, give an explicit verdict. We keep that structure and replace every judgment call with a field or a measurement.

## Adopt → Phase 3 (`reference-spec`)

| Their idea | Our adaptation (spec.json field / rule) |
|---|---|
| Reference Analysis is mandatory before any Blender work, even when the user says "just fix it quickly" | Modeling consumes only `spec.json` + images. No spec, or spec fails validation → modeling does not start. |
| Subject: type, forward axis, scale estimate L×W×H in m | `asset_class`, `dimensions_m {x,y,z}`. Forward axis is a fixed convention, not a field: front faces Blender `-Y` (Three.js `+Z` after export). One less thing for a small model to get wrong. |
| Primary masses: list 3–5 major forms | `parts[]`: 1–N, each with `tier: 1` for primary masses. Validator: at least 1 tier-1 part; warn above ~12 parts for prop/background. |
| Geometry tiers: silhouette → panel breaks → greebles/hero features | Each part gets `tier` 1/2/3. Modeling order = tier order. Tri budget is allocated tier 1 first. Tier 3 defaults to `bake` (normal/texture), not geometry. |
| Proportions as % of total length | Part `size` as ratios of overall bounds (already in plan). Validator: each ratio in (0, 1]. |
| Palette: 5–8 hex values with roles; "do not use generic grey without sampling the reference" | `materials[]`: `base_color` must be `#RRGGBB`. A material with no sampled color must set `"uncertain": true`. Pure greys (`#808080` etc.) are allowed only with a `source` note. |
| Material type + roughness range (matte / satin / gloss) | `roughness` and `metallic` as numbers 0–1. Keep their bands as guidance: matte ≥ 0.6, satin 0.3–0.6, gloss < 0.3. |
| Hero features "must include" checklist | `required_features[]`: `{name, part_or_bake, view}`. Validated later by checking part names exist in the GLB, not by eye. |
| Camera angle shown in reference (3/4, side, top…) | `views[]`: which canonical views the image shows (`front`/`side`/`top`/`three_quarter`). Only orthographic views take part in the silhouette IoU. |
| "Keep analysis concise; execution matters more than long prose" | Spec is JSON with a schema; no prose fields except short `notes`. |

**Not adopted:** lighting, environment, grading, mood, camera rig planning, "gap vs existing .blend" table (we always
model from spec; upgrade-in-place can come later), the "Active Skills" routing section.

## Adopt → Phase 6 (validation and render-compare)

Their visual-match categories become **measured** checks:

| Their category (self-rated) | Our measured check |
|---|---|
| Silhouette & proportions | Silhouette IoU per orthographic view vs masked reference; bbox ratios vs `dimensions_m` within ±10% |
| Subject faces same direction; "camera shows wrong side" = auto-fail | **Flip check:** also compute IoU against the mirrored silhouette. If mirrored IoU > unmirrored by a clear margin → fail `wrong_facing` (forward axis inverted). |
| Materials & color: value range, palette | Compare each GLB material `baseColorFactor` (or mean of its base-color texture) to the spec hex; report ΔE. Warn above a threshold (to tune in Phase 8). |
| Hero features present | Every `required_features[]` with `part_or_bake: part` must exist as a named node/mesh in the GLB. |
| Status after Phase 6 | Built: silhouette IoU, flip check, bbox ±10%, required parts by name. **Not built yet:** material color ΔE (needs base-color sampling from a masked reference; revisit if Phase 8 shows color misses). |
| Depth / "not a flat box" | Not measured in v1. Tier-2 parts present in GLB is a weak proxy; revisit if Phase 8 shows boxy failures. |

From `validation-checklist.md`, already covered by `blender-asset-qa` (don't duplicate): loose geometry, non-manifold,
flipped normals, duplicate verts, unapplied transforms, unused material slots, origin at floor contact.

## Adopt → Phase 6/7 loop policy and report

- **Gap list, max 5 items, fixed priority order** (theirs, trimmed to what applies to a GLB asset):
  1. facing/orientation wrong → 2. silhouette/proportions (lowest IoU view first) → 3. missing required feature →
  4. material color off → 5. budget overrun.
  The fix loop always takes the top gap first.
- **Max 3 iterations** (matches our plan); we add "stop early if score does not improve".
- **Defect severity + explicit verdict** (from `qa-review`): Blocker / Major / Minor, and a final `SHIP` / `SHIP_WITH_NOTES` /
  `NO_SHIP`. Mapping: any gate failure in validate = Blocker; IoU below threshold = Major; warnings = Minor.
  The report is JSON so the orchestrator can branch on it.
- "Re-check after fixes before flipping to SHIP": the verdict is computed only from the latest validate run.
- **Human escalation (our addition):** don't ask a human on every iteration. Stop and ask when the loop stalls: score
  didn't improve, scores oscillate, or the 3-iteration cap is hit. The escalation report shows the renders beside the
  reference, the gap list, and three choices: **accept**, **edit spec**, **retry**. Most stalls trace back to a wrong
  spec, which a human spots fast. The cheapest human check is approving the spec before modeling (Phase 3).
  Occasional human spot checks of passing runs calibrate the IoU threshold (Phase 8).
- **Phase 8 tuning:** `iou_min` raised 0.8 → 0.9. A Haiku radio whose antenna was a large slanted slab still scored
  0.87; all correct models scored 0.92–0.98 on the synthetic references. Real photos may need a lower value.

## Adopt → Phase 5 (budgets) and the modeling skill, from `lowpoly-style`

Concrete, testable rules:
- No Subdivision Surface modifier on export meshes (checkable: modifier type list).
- Bevel modifier: 0 or 1 segment for prop/background classes (checkable).
- Shading: flat, or smooth-by-angle ≥ 60° (record what the export uses).
- Merge coplanar faces before export (limited dissolve); checkable indirectly via tri count.
- Texture size defaults: background ≤ 512 or vertex colors (preferred); prop 512, 1024 max; hero 1024–2048.
- "Texture carries detail, not geometry" = our "bake, don't model" rule; tier-3 defaults to bake.
- "Never exceed budgets 'just a little'": budgets are hard gates, no tolerance band on tris.
- Silhouette test with a flat solid material = our silhouette render (already planned).

Their prop numbers (lowpoly prop 50–500 tris; their realistic "standard prop" 5k–15k with a 50–90% lowpoly
reduction) agree with our planned ceilings (prop ≤ 3k, background ≤ 800). Ours are ceilings, so no change needed.
Possible later addition: a `style: lowpoly` flag that scales the budget down.

**Not adopted:** PS1/PS2 era effects (affine warp, vertex jitter, fog, 320×240 render, nearest-neighbor filtering).
These are engine or render-side, not properties of a GLB. Lethal Company / Mouthwashing art direction is subjective.

## Conflicts to resolve

| Topic | arjun988 | EL4CTEO (installed) | Decision |
|---|---|---|---|
| Naming | `MAT_*`, `SM_*`, `LGT_*` | `M_*` materials, `T_*` textures | Keep EL4CTEO (already installed). Don't import theirs. |
| Material count | "8–12 for hero assets"; "1–3 for props" | n/a | Ours: 1 per asset where possible (Phase 4). Their prop range is the fallback ceiling: ≤ 3. |
| Execution | Live MCP required | Headless first, MCP optional | Headless (plan ground rule). |
