#!/usr/bin/env python3
"""Check the installed skills in .agents/skills: format, token budget, links, and dangling references.

Reuses the upstream EL4CTEO validator (frontmatter rules, ~5k token cap, relative links, script contract,
_bpyx sync), then adds project checks: references to skills that aren't installed, `scripts/*.py` paths
that don't exist, and `pipeline/...` paths that don't exist.
Usage: python pipeline/scripts/check_skills.py        (exit 0 ok, 1 problems found)
"""
import importlib.util
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
SKILLS = ROOT / ".agents" / "skills"
VENDOR = ROOT / "pipeline" / "vendor" / "el4cteo"
NOT_SKILLS = {"blender-mcp", "blender-agent-skills", "blender-skills", "blender-manifest", "blender-launcher"}
SKILL_REF = re.compile(r"\bblender-[a-z]+(?:-[a-z]+)*\b")
SCRIPT_REF = re.compile(r"(?:(blender-[a-z-]+)/)?scripts/([A-Za-z0-9_]+\.(?:py|cmd))")
PIPELINE_REF = re.compile(r"\bpipeline/[\w./-]+\.(?:py|json|sh|mjs)")


def main():
    spec = importlib.util.spec_from_file_location("vs", VENDOR / "tools" / "validate_skills.py")
    vs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vs)
    vs.ROOT = ROOT
    installed = {p.name for p in SKILLS.iterdir() if p.is_dir()}
    errs, warns = [], []
    for d in sorted(p for p in SKILLS.iterdir() if p.is_dir()):
        print(f"  {d.name:<32} ~{vs.check_skill(d, errs, warns)} tok")
    shared = (VENDOR / "shared" / "_bpyx.py").read_bytes()
    errs += [f"{c.relative_to(ROOT)}: _bpyx out of sync with upstream"
             for c in SKILLS.glob("*/scripts/_bpyx.py") if c.read_bytes() != shared]
    for f in SKILLS.rglob("*"):
        if f.suffix not in (".md", ".py") or not f.is_file() or "__pycache__" in f.parts:
            continue
        text = f.read_text("utf-8")
        owner = f.relative_to(SKILLS).parts[0]
        for name in set(SKILL_REF.findall(text)) - installed - NOT_SKILLS:
            errs.append(f"{f.relative_to(ROOT)}: refers to missing skill {name}")
        for m in set(PIPELINE_REF.findall(text)):
            if not (ROOT / m).exists():
                errs.append(f"{f.relative_to(ROOT)}: project path not found {m}")
        for skill, script in set(SCRIPT_REF.findall(PIPELINE_REF.sub("", re.sub(r"\bpipeline/[\w./-]+", "", text)))):
            if not (SKILLS / (skill or owner) / "scripts" / script).exists():
                errs.append(f"{f.relative_to(ROOT)}: script not found {skill or owner}/scripts/{script}")
    for w in warns:
        print("WARN ", w)
    for e in errs:
        print("ERROR", e)
    print("FAIL" if errs else "OK", f"({len(installed)} skills)")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
