# Tool versions

**Policy:** never pin an exact version. Where a feature or API we use needs one, set a **minimum** (`>=`) and record why.
Everything at or above the minimum is accepted, so new releases work without edits. The pipeline runs on any OS
(Windows, Linux, macOS) and records what it ran on.

- Raise a minimum only for a concrete reason (a feature, an API change, a fix we rely on) and write that reason in the table.
- Drop or lower a minimum when the reason no longer applies.
- Node tools: declare minimums as `>=` ranges in the root `package.json`. `pnpm-lock.yaml` pins the tested
  combination for the repo and CI; a consumer lockfile pins the versions each project actually installs.
- Below a minimum: warn the user and say what may break. Don't silently fail and don't auto-install.

Each check records the versions it ran with: `check_asset.py` writes Blender, Python, OS, gltf-transform and
gltf-validator versions into `assets/<name>/reports/report.md`.

## Finding Blender

`run_in_blender.py` checks, in order: `$BLENDER_EXE`, `blender` on PATH, the standard install folders (Windows Program
Files / Steam, macOS `/Applications`, Linux `/usr/bin`, `/opt`, snap, flatpak), then the **Microsoft Store** install.
The Store install only exposes `blender-launcher.exe`, which drops stdout. For it, `run_in_blender.py` uses
`blender-core/scripts/store_blender_shim.py` (launched with the current Python, no shell), which captures Python output and keeps the exit code
(Blender's own C-level log lines are lost).

## Minimum versions

| Tool | Minimum | Why | Below minimum |
|---|---|---|---|
| Blender | >= 5.0 | Skill text and scripts use APIs renamed in 5.0 (see `blender-core/references/api-changes-5x.md`) | `blender-core` warns, then proceeds |
| Host Python | >= 3.9 | Needed by `run_in_blender.py` (runs outside Blender) | not checked |
| Node.js | >= 20.9 | `engines` of @gltf-transform/cli (>=20) and sharp (>=20.9.0), which resizes textures | pnpm warns on install |
| gltf-transform CLI | >= 4.0 (`package.json`) | `optimize.py` uses the v4 command set: `etc1s`/`uastc --slots`, `join`, `resize --width/--height`, `meshopt`. Tested on 4.5.1. | step fails with `log_tail` |
| KTX-Software (`ktx`) | >= 4.4.0 | gltf-transform 4.5.1's `etc1s`/`uastc` check for `ktx` ≥ 4.4.0 (`KTX_SOFTWARE_VERSION_MIN`) | `optimize.py` skips KTX2 with a warning |
| gltf-validator (npm) | >= 2.0.0-dev.3.10 (`package.json`) | `gltf_validate.mjs` uses `validateBytes` and `report.issues` (`numErrors`, `messages[].severity`). Only version published/tested. It can't decode `EXT_meshopt_compression`, `KHR_draco_mesh_compression` or `KHR_texture_basisu`, so `validate.py` also validates the uncompressed raw GLB. | `validate.py` gate fails with the error |

## Raise with the user when onboarding a machine

- Blender older than 5.0 detected: expect API errors; offer to continue or upgrade.
- Store Blender auto-updates, so results can change between runs on the same machine. Recorded versions explain diffs.
- glTF exporter output (size, extensions) changes between Blender versions. Budget gates run after export, so they
  catch problems, but GLB sizes are not comparable across Blender versions.
- In a repo checkout, run `pnpm install --frozen-lockfile` at the root. Consumers get the tools with
  `pnpm add`; never install inside `node_modules`. Update the root lockfile deliberately when raising a minimum.
- KTX-Software is a system install (https://github.com/KhronosGroup/KTX-Software/releases). Ask before installing it.
  Without it, GLBs keep PNG/JPEG textures: they work, but are larger and use more GPU memory.
- `gltf-validator` on npm is published only as `2.0.0-dev.*` prereleases.

## Tested on

| Date | OS | Blender | Result |
|---|---|---|---|
| 2026-10-29 | Windows 11, Store install | 5.2.3 LTS | headless run OK |
| 2026-11-13 | Windows 11, Store install | 5.3.0 | env_report OK; upstream test suite 50/50 pass |
| 2026-11-30 | Windows 11, Store install, Node 25.2.1 | 5.3.0 | pipeline tests 48/48 (gltf-transform 4.5.1, no KTX-Software) |
| 2026-11-30 | Windows 11, Store install, Node 25.2.1, Python 3.13 | 5.3.0 | pipeline tests 117/117 incl. end-to-end blockout → check_asset (no KTX-Software) |
| 2026-11-30 | same | 5.3.0 | Phase 8: 10 agent runs (Haiku, Sonnet, Opus); pipeline tests 124/124 |
| 2026-12-04 | Linux, Python 3.14.10, Node 24.16.0, pnpm 12.25.1 | 5.3.0 found (not exercised) | 124 tests pass (Blender cases skipped); `check_skills.py` OK; `agent-modeling init` verified in a scratch project |
| 2026-12-04 | Linux, pnpm 12.26.0, installed with `pnpm add git+file://...#pkg-test` | 5.3.0 found (not exercised) | package install packs skills + runtime only; `init`, `doctor`, optimize, and glTF validation pass from `node_modules` |

## Vendored sources

| Repo | Commit | Date | License | Used for |
|---|---|---|---|---|
| https://github.com/EL4CTEO/blender-skills | 71d031dab8bc6729504d11a78cbe91945401045f | 2026-10-16 | MIT | 9 skills in `.agents/skills/blender-*` |
| https://github.com/arjun988/blender-skills | 904f095d8f36a6e72adaebb08d07f884a074743d | 2026-11-06 | MIT | Ideas only (no files copied); local reference checkout, not distributed |

Local changes to vendored files: routing trimmed (and the three project skills added to the `blender-core` table) and version wording removed (`blender-core`, five skill descriptions);
references to dropped skills removed; `run_in_blender.py` gained flatpak paths and the Store fallback;
`store_blender_shim.py` and `blender_cmd()` added; plain script output is shown when no `@@JSON@@` line is printed.
