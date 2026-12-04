# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.0] - 2026-12-04

### Changed

- **Breaking:** distribution is now a per-project pnpm dependency:
  `pnpm add -D github:Made-of-Clay/agent-modeling#<ref>`. Each project gets its own copy under
  `node_modules`; the machine-wide clone and `PATH` model is gone.
- Node dependencies moved from `pipeline/package.json` to the root `package.json`; the lockfile moved
  to the root with them.
- `bin/agent-modeling.mjs` replaces the bash, PowerShell, and cmd installers. It resolves the package
  root through the `node_modules` link and creates junctions on Windows.
- `agent-modeling init` no longer runs `pnpm install`; the package install provides the tools.
  `--no-deps` was removed.
- `init` adds `.agent-modeling.local.json`, `pipeline/`, `.agents/skills/`, and `.claude/skills/` to
  `.git/info/exclude` instead of only documenting them as local.
- `.agent-modeling.json` now records `name` alongside `schema_version`, `version`, and `ref`.

### Added

- A root `files` whitelist so installs ship the skills, pipeline runtime, and docs, but not the test
  fixtures or reference images.

## [0.1.0] - 2026-12-04

### Added

- `bin/agent-modeling init` / `doctor` / `env` / `version` for low-friction consumer setup.
- Separate tool checkout model: consumers link `pipeline/` and `.agents/skills/` into their project
  instead of copying the tool.
- `AGENT_MODELING_ROOT` / `AGENT_MODELING_WORKSPACE` exports via `agent-modeling env`.
- CI: skill-contract check and unit tests on push/PR, optional headless-Blender job on manual dispatch.
- `THIRD_PARTY_NOTICES.md` and a flattened EL4CTEO validator subset under `pipeline/vendor/el4cteo/`.
- `VERSION`, this changelog, `.gitattributes`, and pnpm scripts (`check`, `test`, `verify`).

### Changed

- Generated `assets/`, `__pycache__/`, local editor settings, and upstream checkouts are no longer tracked.
- Node dependency management is pnpm-only (lockfile kept, `package-lock` disabled).

### Removed

- Git submodule/gitlink entries for the upstream skill repositories.
