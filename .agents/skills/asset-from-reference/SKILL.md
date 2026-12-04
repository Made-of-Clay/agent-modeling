---
name: asset-from-reference
description: Turn a reference image or photo into a low-poly, size-budgeted GLB for Three.js, start to finish - spec, blockout, modeling, export, compression, validation and silhouette check, with a fixed fix-loop. Use when a user gives a reference image and wants a 3D model, game asset or GLB made from it.
license: MIT
metadata:
  author: agent-modeling
  version: "1.0.0"
---

# Asset From Reference

Do the steps **in order**. Run every command from the project root. Don't skip a step and don't run two at once.
Every script prints JSON: `"ok": true` or exit code 0 means it passed. `<name>` is the asset folder name.

## Once per machine
- `python .agents/skills/blender-core/scripts/run_in_blender.py .agents/skills/blender-core/scripts/env_report.py`: Blender works. Below 5.0: tell the user, then continue.
- No `pipeline/node_modules` folder? Run `npm install` in `pipeline/`.

## Steps
1. **Spec.** Follow the `reference-spec` skill. It ends with a valid `assets/<name>/spec.json` **approved by the user**. No approval → stop here.
2. **Check the spec.** Must print `"ok": true`:
   `python pipeline/scripts/validate_spec.py assets/<name>/spec.json`
3. **Blockout.** Builds `assets/<name>/<name>.blend`: one object per spec part, already named, sized and placed:
   `python .agents/skills/blender-core/scripts/run_in_blender.py pipeline/scripts/blockout.py -- --spec assets/<name>/spec.json`
4. **Model, tier 1 first.** Compare the blockout with the reference: only parts whose shape is wrong need edits (taper, bevel, hollow, bend). Parts that are already right need nothing; if none need edits, go to step 5. For each edit, copy [references/model_step.py](references/model_step.py) to the next `assets/<name>/model_NN.py` (one script may edit several parts), edit it, run it:
   `python .agents/skills/blender-core/scripts/run_in_blender.py --blend assets/<name>/<name>.blend assets/<name>/model_01.py`
   After each script, check the budget (every part `left` ≥ 0, `"ok": true`):
   `python .agents/skills/blender-core/scripts/run_in_blender.py --blend assets/<name>/<name>.blend pipeline/scripts/budget_report.py -- --spec assets/<name>/spec.json`
   Over budget → remove segments/loops in that part before moving on. Techniques: `blender-hardsurface-modeling`.
5. **UV and bake, only if needed.** Needed when a spec material has `needs_texture: true` or a detail has `method` `bake`/`texture`. Then use `blender-retopology-uv`, then `blender-texture-baking`, and stay within `texture_budget`. Otherwise skip.
6. **Export:**
   `python .agents/skills/blender-core/scripts/run_in_blender.py --blend assets/<name>/<name>.blend pipeline/scripts/export_glb.py -- --out assets/<name>/<name>.raw.glb`
   Errors → fix them with the table in `threejs-glb-export`, then export again.
7. **Optimize:**
   `python pipeline/scripts/optimize.py assets/<name>/<name>.raw.glb assets/<name>/<name>.glb --spec assets/<name>/spec.json`
8. **Check.** Validates, renders silhouettes, compares them with the reference, and decides what's next:
   `python pipeline/scripts/check_asset.py assets/<name>/spec.json`
   Only front/back/left/right/top references are scored (IoU, plus a mirrored IoU that catches a model facing the wrong way). Do what the exit code says:

   | exit | `action` | do this |
   |---|---|---|
   | 0 | `ship` | Go to step 9. |
   | 1 | `fix` | Fix the `gaps` **in list order**, starting with the first. Write the fixes as the next `model_NN.py`, then go back to step 4's budget check and continue from there. |
   | 3 | `escalate` | Stop. Show the user `report.md` and the diff images in `ask_user.show`. Ask: accept, edit spec, or retry. |
   | 2 | `error` | Read `error`. Usually a missing file: rerun the step that makes it. |

   A gap caused by a **wrong spec value** (e.g. `scale` fails but the model matches the spec, or the diff shows the
   spec's proportions are off): don't bend the model to it. Stop and ask the user, as for an escalation with **edit spec**.

   User's answer to an escalation:
   - **accept**: go to step 9.
   - **edit spec**: back to step 1 with their changes, redo the parts that changed, then step 6 on. At step 8, add `--reset`.
   - **retry**: fix the gaps again, step 6 on. At step 8, add `--reset`.
   - Use `--reset` only after one of these answers, never on a normal fix.
9. **Report.** Give the user: the verdict, `assets/<name>/<name>.glb`, `assets/<name>/reports/report.md`, and every note in it. For Three.js loading, see `threejs-glb-export`.
   The final GLB merges parts that share a material (fewer draw calls); `<name>.raw.glb` keeps one node per part. If the user needs parts by name in Three.js, rerun step 7 with `--keep-names`.

## Rules
- **Only `check_asset.py` decides whether the asset is done.** Don't judge the match yourself, and don't call it done on any other exit code.
- Keep part object names exactly as the blockout made them. Never delete or rename a part.
- Never edit by hand: `spec.json` (without the user's OK), `pipeline/budgets.json`, any `.glb`, or `reports/`.
- Never raise a budget to make a gate pass. Over budget → simplify, or move detail to `bake`/`texture`.
- `blockout.py` refuses to overwrite an existing `.blend` (modeling work). Use `--force` only if the user says to start over.
- A step fails twice in a row with the same error → stop and show the user the error.
- `run_in_blender.py` prints your script's `print` output; a line starting `@@JSON@@` is shown alone, as the result.
- Blender leaves `<name>.blend1` backups; ignore them.
