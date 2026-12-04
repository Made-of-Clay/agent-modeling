# Reference image → Three.js GLB

Agent skills and scripts that turn a reference image into a low-poly GLB within a size budget. Built so even small
models follow it reliably: every step is a script with pass/fail JSON output, and only scripts decide "done".

## Setup (once per machine)
1. Install **Blender ≥ 5.0** (any newer version works; Windows, macOS and Linux, including the Microsoft Store
   build). It is found automatically; set `BLENDER_EXE` if it isn't.
2. Install **Node.js ≥ 20.9**, **Python ≥ 3.9**, and **pnpm ≥ 9**. Add the package to each project with
   `pnpm add -D github:Made-of-Clay/agent-modeling#<tag>` and run `pnpm exec agent-modeling init`; it links
   `pipeline/` and `.agents/skills/` from `node_modules` and records the version. Each project has its own
   installed copy. See [README.md](README.md) for the full flow.
3. Optional: **KTX-Software ≥ 4.4.0** (`ktx` on PATH) for KTX2 textures. Without it, textures stay PNG/JPEG.

Version reasons and onboarding notes: [pipeline/VERSIONS.md](pipeline/VERSIONS.md).

## Use it
Give your agent a reference image (ideally straight-on front and side views on a plain background), one real
size ("about 30 cm wide"), and ask for a model. The entry skill is
[asset-from-reference](.agents/skills/asset-from-reference/SKILL.md); it runs:

| step | what | script |
|---|---|---|
| 1 | Measure the images, write `assets/<name>/spec.json`, **you approve it** | `measure_reference.py`, `validate_spec.py` |
| 2 | Blockout: one named, sized object per spec part | `blockout.py` |
| 3 | Model the parts within their triangle budgets | `model_NN.py` (agent-written), `budget_report.py` |
| 4 | UV and bake (only if the spec needs textures) | vendored `blender-*` skills |
| 5 | Export, compress (Meshopt, KTX2, resize) | `export_glb.py`, `optimize.py` |
| 6 | Check: 13 gates, silhouette IoU, decide ship / fix / ask you | `check_asset.py` |

You're asked twice at most: to approve the spec, and if the fix loop stalls (3 checks, or no improvement). Then
you see the diff images and choose **accept**, **edit spec**, or **retry**.

## Output (`assets/<name>/`)
- `<name>.glb`: the asset for Three.js. Parts sharing a material are merged (fewer draw calls); rerun
  `optimize.py` with `--keep-names` to keep one named node per part.
- `<name>.raw.glb`: uncompressed, one node per part. `<name>.blend`: the Blender source.
- `reports/report.md`: verdict, every gate, IoU per view, and the tool versions used. `renders/*_diff.png`:
  white = match, red = missing on the model, green = extra on the model.

Loading needs the Meshopt decoder (and KTX2 loader if used): see
[threejs-glb-export](.agents/skills/threejs-glb-export/SKILL.md).

## Limits and budgets
Per-class limits (triangles, texture size, materials, GLB size, IoU threshold) are in
[pipeline/budgets.json](pipeline/budgets.json). Change them there, not in skills. Defaults: prop ≤ 3,000 tris,
≤ 300 KB, ≤ 2 materials; silhouette IoU ≥ 0.9.

## Layout
- `.agents/skills/`: 3 project skills (`asset-from-reference`, `reference-spec`, `threejs-glb-export`) and 9
  Blender skills vendored from EL4CTEO/blender-skills (MIT, trimmed).
- `pipeline/`: scripts, schemas, `budgets.json`, tests (`python -I -m unittest discover -s pipeline/tests`).
- `tests/`: test references, run protocol and results ([tests/results.md](tests/results.md)).
- `pipeline/vendor/el4cteo/`: the upstream validator subset used by `check_skills.py` (MIT; attribution in
  `THIRD_PARTY_NOTICES.md`).

## Known gaps
- Tested on synthetic references only (plain background, orthographic views). Real photos need a `mask` for busy
  backgrounds, and perspective makes IoU lower: the 0.9 threshold may need lowering for them.
- No material color check against the reference yet; colors come from `measure_reference.py` and are approximate.
- KTX2 not tested (KTX-Software not installed on the test machine). The pipeline originated on Windows;
  Linux verification is in progress.
