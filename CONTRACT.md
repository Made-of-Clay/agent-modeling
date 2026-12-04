# Compatibility contract

This tool is consumed by other projects, so a semver tag is a promise about the surface below.
Additive changes are minor; breaking changes are major.

## Stable

- **Skill IDs and entry point.** Directory names under `.agents/skills/`, their frontmatter `name`, and the
  entry skill `.agents/skills/asset-from-reference/SKILL.md`.
- **Pipeline CLIs.** The scripts named in the skills (`measure_reference.py`, `validate_spec.py`, `blockout.py`,
  `budget_report.py`, `export_glb.py`, `optimize.py`, `check_asset.py`, ...), their documented flags, exit codes
  (`0` ok, `1` gate failed, `2` tool/usage error), and the JSON fields they print on stdout.
- **Asset layout.** `assets/<name>/spec.json`, `<name>.blend`, `<name>.raw.glb`, `<name>.glb`, `renders/`,
  `reports/`, and the report JSON fields.
- **Spec schema.** `pipeline/schemas/spec.schema.json` and the meaning of `schema_version`.
- **Budgets.** The keys and semantics of `pipeline/budgets.json`.
- **`agent-modeling` commands.** `init`, `doctor`, `env`, `version`, and the flags shown by `--help`.
- **Environment variables.** `AGENT_MODELING_ROOT`, `AGENT_MODELING_WORKSPACE`, `BLENDER_EXE`.
- **Project pin file.** The fields of `.agent-modeling.json` (`schema_version`, `name`, `version`, `ref`).

## Not stable

- Internal Python functions and imports (import scripts only through their documented CLI or `run()` entry).
- Skill prose, wording, and reference documents.
- Human-readable report prose and Markdown formatting (the JSON fields are stable).
- Exact dependency versions. Minimums and the pnpm lockfile can move in a minor release.
- Anything not listed under "Stable".

## Enforcement

- CI runs `check_skills.py` and the unit suite on every push and pull request. The headless-Blender suite runs on
  manual dispatch and must be green before a tag.
- Tags are semver (`vX.Y.Z`). Consumers pin with
  `pnpm add -D github:Made-of-Clay/agent-modeling#vX.Y.Z` and commit their `pnpm-lock.yaml` and
  `.agent-modeling.json`.
- Changes are recorded in [CHANGELOG.md](CHANGELOG.md).
