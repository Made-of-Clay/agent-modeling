# agent-modeling: reference image → Three.js GLB

Agent skills and scripts that turn a reference image into a low-poly, size-budgeted GLB. How the pipeline works:
[PIPELINE.md](PIPELINE.md). This file covers **install**, **starting a project**, and **updating**.

## Install (once per machine)

| Tool | Minimum | Notes |
|---|---|---|
| Blender | 5.0 | Newer is fine. Found automatically; set `BLENDER_EXE` if not. |
| Node.js | 20.9 | Runs gltf-transform and the glTF validator. |
| Python | 3.9 | Standard library only on the host. |
| pnpm | 9 | Node dependency manager (lockfile committed). |
| KTX-Software | 4.4.0 | Optional (`ktx` on PATH). Without it, textures stay PNG/JPEG. |

Clone the tool once, pinned to a release tag:

```bash
git clone --branch v0.1.0 https://github.com/Made-of-Clay/agent-modeling.git ~/tools/agent-modeling
```

Then put its `bin/` on your `PATH` (or call the absolute path each time):

```bash
export PATH="$HOME/tools/agent-modeling/bin:$PATH"   # macOS / Linux
```

Windows PowerShell:

```powershell
git clone --branch v0.1.0 https://github.com/Made-of-Clay/agent-modeling.git "$env:USERPROFILE\tools\agent-modeling"
$env:PATH = "$env:USERPROFILE\tools\agent-modeling\bin;$env:PATH"
```

## Start a project

```bash
mkdir my-assets && cd my-assets
agent-modeling init
```

`init` is idempotent. It:

1. Checks Python, Node, pnpm, and (optionally) Blender.
2. Links `pipeline/` and `.agents/skills/` from the tool checkout into your project
   (and `.claude/skills/` if the project has a `.claude/` directory).
3. Writes `.agent-modeling.json` (the pinned ref, safe to commit) and
   `.agent-modeling.local.json` (the local tool path, ignored).
4. Adds a marked `agent-modeling` block to `AGENTS.md` and `CLAUDE.md`.
5. Creates `assets/` and installs the Node tools with `pnpm install --frozen-lockfile`.
6. Runs the skill-contract check.

Useful variants:

```bash
agent-modeling init --project ../other-assets   # set up another folder
agent-modeling init --no-deps                   # skip pnpm install
agent-modeling init --claude                    # always create .claude/skills
agent-modeling doctor                           # versions, links, missing tools
agent-modeling env                              # AGENT_MODELING_ROOT / WORKSPACE exports
```

The links mean `pipeline/...` paths in the skills work from your project root, while the tool
stays outside your repo. Do not copy the tool into a project and do not edit through the links.

## Model

Give your agent a reference image (ideally straight-on front and side views on a plain background),
one real dimension ("about 30 cm wide"), and ask for a model. The entry skill is
[asset-from-reference](.agents/skills/asset-from-reference/SKILL.md); it runs:

| step | what | script |
|---|---|---|
| 1 | Measure the images, write `assets/<name>/spec.json`, **you approve it** | `measure_reference.py`, `validate_spec.py` |
| 2 | Blockout: one named, sized object per spec part | `blockout.py` |
| 3 | Model the parts within their triangle budgets | `model_NN.py` (agent-written), `budget_report.py` |
| 4 | UV and bake (only if the spec needs textures) | vendored `blender-*` skills |
| 5 | Export, compress (Meshopt, KTX2, resize) | `export_glb.py`, `optimize.py` |
| 6 | Check: 13 gates, silhouette IoU, decide ship / fix / ask you | `check_asset.py` |

You're asked twice at most: to approve the spec, and if the fix loop stalls (3 checks, or no
improvement). Then you see the diff images and choose **accept**, **edit spec**, or **retry**.

## Output (`assets/<name>/`)

- `<name>.glb`: the asset for Three.js. Parts sharing a material are merged (fewer draw calls); rerun
  `optimize.py` with `--keep-names` to keep one named node per part.
- `<name>.raw.glb`: uncompressed, one node per part. `<name>.blend`: the Blender source.
- `reports/report.md`: verdict, every gate, IoU per view, and the tool versions used.
  `renders/*_diff.png`: white = match, red = missing on the model, green = extra on the model.

Loading needs the Meshopt decoder (and KTX2 loader if used): see
[threejs-glb-export](.agents/skills/threejs-glb-export/SKILL.md).

## Verify and troubleshoot

```bash
agent-modeling doctor
python -I pipeline/scripts/check_skills.py
python -I -m unittest discover -s pipeline/tests     # about 124 tests; Blender tests skip if absent
pnpm --dir ~/tools/agent-modeling/pipeline run verify # same checks through pnpm
```

| Symptom | Fix |
|---|---|
| "Blender not found" | Install Blender ≥ 5.0 or set `BLENDER_EXE` to the executable. |
| `pipeline/node_modules` missing | `pnpm --dir ~/tools/agent-modeling/pipeline install --frozen-lockfile` |
| `.claude/skills` missing | Re-run `agent-modeling init --claude`. |
| Renders or files in the wrong folder | Run from the project root; paths are project-relative. |
| Validator note about Meshopt | Expected: it can't decode Meshopt, so it also checks the uncompressed `.raw.glb`. |
| KTX2 skipped | Install KTX-Software (`ktx` on PATH). |
| Windows execution policy | `bin/agent-modeling.cmd` bypasses it for the shim. |

## Versioning and updates

The tool is a separate checkout, so one install serves many projects. Each project records the ref it
was set up with in `.agent-modeling.json`; commit that file to pin the contract.

```bash
git -C ~/tools/agent-modeling fetch --tags
git -C ~/tools/agent-modeling checkout v0.2.0
cd my-assets && agent-modeling init   # refresh links/config; links are unchanged
```

CI (`.github/workflows/ci.yml`) runs the skill contract and unit tests on every push, and an optional
headless-Blender job on manual dispatch. Tags are semver; changes are in [CHANGELOG.md](CHANGELOG.md), and the
pinned surface is defined in [CONTRACT.md](CONTRACT.md).

## Layout

- `.agents/skills/`: 3 project skills (`asset-from-reference`, `reference-spec`, `threejs-glb-export`) and
  9 Blender skills adapted from EL4CTEO/blender-skills (MIT, trimmed).
- `pipeline/`: scripts, schemas, `budgets.json`, tests, and the vendored validator.
- `tests/`: test references, run protocol and results ([tests/results.md](tests/results.md)).
- `bin/`: `agent-modeling` (bash) and `agent-modeling.ps1` / `.cmd` (Windows).
- `pipeline/vendor/el4cteo/`: only the upstream files needed for skill validation. Attribution:
  [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Limits and budgets

Per-class limits (triangles, texture size, materials, GLB size, IoU threshold) are in
[pipeline/budgets.json](pipeline/budgets.json). Change them there, not in skills. Defaults: prop ≤ 3,000 tris,
≤ 300 KB, ≤ 2 materials; silhouette IoU ≥ 0.9.

## Known limits

- Tested on synthetic references only (plain background, orthographic views). Real photos need a `mask` for busy
  backgrounds, and perspective makes IoU lower: the 0.9 threshold may need lowering for them.
- No material color check against the reference yet; colors come from `measure_reference.py` and are approximate.
- KTX2 not tested (KTX-Software not installed on the test machine). The pipeline originated on Windows;
  Linux verification is in progress.
