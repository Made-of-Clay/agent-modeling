# EL4CTEO/blender-skills (vendored subset)

Only the two files needed by `pipeline/scripts/check_skills.py` are copied here, so a clean
clone can verify skills without git submodules or the full upstream checkout.

- Source: https://github.com/EL4CTEO/blender-skills
- Commit: 71d031d ("Release 1.1.0: time-of-day and weather skills")
- License: MIT (see `LICENSE` in this folder)

Files are copied unmodified from that commit:

- `tools/validate_skills.py`
- `shared/_bpyx.py`

The installed skills live in `.agents/skills/`; see `THIRD_PARTY_NOTICES.md` at the repo root.
