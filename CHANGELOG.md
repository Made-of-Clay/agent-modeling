# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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
