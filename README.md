# agent-modeling: reference image → Three.js GLB

Agent skills and scripts that turn a reference image into a low-poly, size-budgeted GLB. How the pipeline works:
[PIPELINE.md](PIPELINE.md). This file covers **install**, **starting a project**, and **updating**.

## Add to a project

| Tool | Minimum | Notes |
|---|---|---|
| Blender | 5.0 | Newer is fine. Found automatically; set `BLENDER_EXE` if not. |
| Node.js | 20.9 | Runs the CLI, gltf-transform, and the glTF validator. |
| Python | 3.9 | Standard library only on the host. |
| pnpm | 9 | Installs the package and its Node tools. |
| KTX-Software | 4.4.0 | Optional (`ktx` on PATH). Without it, textures stay PNG/JPEG. |

Add the package to each project that needs it:

```bash
cd project-a
pnpm add -D github:Made-of-Clay/agent-modeling#v0.2.0
pnpm exec agent-modeling init
```

Use `#master` for the latest commit or a tag such as `#v0.2.0` for a release. The package lands in
`node_modules/agent-modeling`, and its exact commit is pinned in that project's `pnpm-lock.yaml`.
Every project has its own copy; there is no machine-wide install to share.

The shorthand is `github:owner/repo#ref`. The full URL form is
`https://github.com/Made-of-Clay/agent-modeling.git#ref`.

`init` is idempotent. It:

1. Checks Python and Node, and detects Blender.
2. Links `pipeline/` and `.agents/skills/` from `node_modules/agent-modeling` into your project
   (and `.claude/skills/` if the project has a `.claude/` directory).
3. Writes `.agent-modeling.json` (the version `init` ran with; commit it) and
   `.agent-modeling.local.json` (the local install path; kept out of git).
4. Adds a marked `agent-modeling` block to `AGENTS.md` and `CLAUDE.md`.
5. Creates `assets/` and runs the skill-contract check.

The links and the local path are added to `.git/info/exclude`, so the files meant to be committed are
`.agent-modeling.json`, `AGENTS.md`, `CLAUDE.md`, and `assets/README.md`. Re-run `init` after
`pnpm install` or a package update, because the links point into `node_modules`.

Useful variants:

```bash
pnpm exec agent-modeling init --project ../other-assets
pnpm exec agent-modeling init --claude      # always create .claude/skills
pnpm exec agent-modeling doctor             # versions, links, missing tools
pnpm exec agent-modeling env                # AGENT_MODELING_ROOT / WORKSPACE exports
```

Unlike a global clone, each project upgrades on its own schedule. Two projects can pin different tags
and keep working at the same time.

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
pnpm exec agent-modeling doctor
python -I pipeline/scripts/check_skills.py
```

In a repo checkout, run `pnpm install` at the root and then `pnpm run verify`. That runs the skill
contract and the 124-test suite (`python -I -m unittest discover -s pipeline/tests`); Blender cases
skip when Blender is absent. The tests and their reference images are not shipped in the package.

| Symptom | Fix |
|---|---|
| "Blender not found" | Install Blender ≥ 5.0 or set `BLENDER_EXE` to the executable. |
| `node tools: MISSING` | Run `pnpm install` in the project to restore the package dependencies. |
| `pipeline: not linked` or dangling links | Run `pnpm exec agent-modeling init`. |
| `.claude/skills` missing | Run `pnpm exec agent-modeling init --claude`. |
| Renders or files in the wrong folder | Run from the project root; paths are project-relative. |
| Validator note about Meshopt | Expected: it can't decode Meshopt, so it also checks the uncompressed `.raw.glb`. |
| KTX2 skipped | Install KTX-Software (`ktx` on PATH). |

## Versioning and updates

Each project pins its own copy through the devDependency and `pnpm-lock.yaml`. `.agent-modeling.json`
records the version and ref that `init` ran with; commit it so the contract is explicit.

```bash
pnpm add -D github:Made-of-Clay/agent-modeling#v0.3.0
pnpm exec agent-modeling init
```

`#master` follows the latest commit; the lockfile freezes it until you update. Use a tag in projects
that need reproducibility. Projects upgrade independently, and the pnpm store deduplicates downloads
even though each project has its own installed copy.

CI (`.github/workflows/ci.yml`) runs the skill contract and unit tests on every push, and an optional
headless-Blender job on manual dispatch. Tags are semver; changes are in [CHANGELOG.md](CHANGELOG.md), and the
pinned surface is defined in [CONTRACT.md](CONTRACT.md).

## Layout

- `.agents/skills/`: 3 project skills (`asset-from-reference`, `reference-spec`, `threejs-glb-export`) and
  9 Blender skills adapted from EL4CTEO/blender-skills (MIT, trimmed).
- `pipeline/`: scripts, schemas, `budgets.json`, tests, and the vendored validator.
- `tests/`: test references, run protocol and results ([tests/results.md](tests/results.md));
  repo-only, not shipped in the package.
- `bin/agent-modeling.mjs`: the CLI. pnpm generates the `agent-modeling` shim from the root
  `package.json`; Windows uses the same shim.
- `package.json` / `pnpm-lock.yaml`: the package surface and the Node tools (`@gltf-transform/cli`,
  `gltf-validator`, `glob`).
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
  the package install and test suite are verified on Linux.
