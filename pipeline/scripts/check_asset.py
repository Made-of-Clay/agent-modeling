#!/usr/bin/env python3
"""Check an exported asset and decide the next step: validate -> render -> compare -> loop decision -> report.

Host Python 3.9+. Runs, in order:
  1. validate.py               -> reports/validate.json
  2. render_views.py (Blender) -> renders/<view>.png   (only the orthographic views the spec's images show)
  3. compare.py (Blender)      -> reports/compare.json, renders/<view>_diff.png
  4. loop_decide.py            -> reports/history.json
  5. writes reports/report.md (for the user) and reports/report.json

Usage (from the project root, after export_glb.py and optimize.py):
  python pipeline/scripts/check_asset.py assets/<name>/spec.json [--reset]
  --reset starts a new fix-loop history (after the user edits the spec or chooses retry).

Prints one JSON line: {action, verdict, reason, iteration, score, gaps, report, ask_user?}.
Exit code: 0 ship, 1 fix, 3 escalate (ask the user), 2 inputs missing or a tool failed.
"""
import datetime
import json
import pathlib
import platform
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RUN_IN_BLENDER = ROOT / ".agents" / "skills" / "blender-core" / "scripts" / "run_in_blender.py"
sys.path.insert(0, str(HERE))
import loop_decide  # noqa: E402
import node_tools  # noqa: E402
import validate as validate_mod  # noqa: E402

ORTHO = ("front", "back", "left", "right", "top")


def blender(script, *args):
    """Run a pipeline script in headless Blender; return its JSON result (or an error dict)."""
    p = subprocess.run([sys.executable, "-I", str(RUN_IN_BLENDER), str(HERE / script), "--", *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    lines = [ln for ln in p.stdout.splitlines() if ln.startswith("{")]
    try:
        return json.loads(lines[-1])
    except (IndexError, ValueError):
        return {"ok": False, "errors": [f"{script}: no result (exit {p.returncode}): {p.stdout[-300:]}{p.stderr[-300:]}"]}


def tool_versions():
    v = {"python": platform.python_version(), "os": f"{platform.system()} {platform.release()}"}
    for pkg in ("@gltf-transform/cli", "gltf-validator"):
        try:
            pkg_dir = node_tools.package_dir(*pkg.split("/"))
            v[pkg] = json.loads((pkg_dir / "package.json").read_text("utf-8"))["version"]
        except (AttributeError, OSError, ValueError, KeyError):
            v[pkg] = "not installed"
    return v


def write_md(path, name, decision, validate, compare, versions):
    lines = [f"# {name}: {decision['verdict']}", "",
             f"- Action: **{decision['action']}** ({decision['reason']}); iteration {decision['iteration']}"
             f" of {decision['max_iterations']}",
             f"- Checked: {datetime.datetime.now().isoformat(timespec='seconds')}", ""]
    s = validate.get("summary", {})
    lines += ["## Asset", "", f"- Triangles: {s.get('tris')}  |  draw calls: {s.get('draw_calls')}  |  "
              f"GLB bytes: {s.get('bytes')}", f"- Materials: {', '.join(s.get('materials', []))}",
              f"- Extensions: {', '.join(s.get('extensions', [])) or 'none'}", ""]
    lines += ["## Gates", "", "| gate | ok | value | limit | message |", "|---|---|---|---|---|"]
    for g in validate.get("gates", []):
        lines.append(f"| {g['gate']} | {'pass' if g['ok'] else '**FAIL**'} | {json.dumps(g.get('value'), ensure_ascii=False)} | "
                     f"{json.dumps(g.get('limit'), ensure_ascii=False)} | {g.get('msg', '')} |")
    lines.append("")
    if compare and compare.get("views"):
        lines += ["## Silhouette", "", f"IoU threshold {compare['thresholds']['iou_min']}. Diff: white = both, "
                  "red = reference only, green = model only.", "",
                  "| view | IoU | mirrored IoU | wrong facing | diff |", "|---|---|---|---|---|"]
        for v in compare["views"]:
            lines.append(f"| {v['view']} | {v['iou']} | {v['iou_flipped']} | {v['wrong_facing']} | {v['diff']} |")
        lines.append("")
    if decision.get("gaps"):
        lines += ["## Gaps (fix in this order)", ""]
        lines += [f"{i}. **{g['what']}** ({g['severity']}): {g['msg']} Fix: {g['fix']}"
                  for i, g in enumerate(decision["gaps"], 1)]
        lines.append("")
    if decision.get("minors"):
        lines += ["## Notes", ""] + [f"- {m}" for m in decision["minors"]] + [""]
    if decision.get("ask_user"):
        lines += ["## Decision needed", "", decision["ask_user"]["note"], "",
                  "Choices: " + ", ".join(decision["ask_user"]["choices"]), ""]
    lines += ["## Versions", ""] + [f"- {k}: {v}" for k, v in versions.items()] + [""]
    path.write_text("\n".join(lines), "utf-8")


def run(spec_path, reset=False):
    spec_path = pathlib.Path(spec_path)
    spec = json.loads(spec_path.read_text("utf-8"))
    asset = spec_path.parent
    raw = asset / f"{spec['name']}.raw.glb"
    reports, renders = asset / "reports", asset / "renders"
    reports.mkdir(exist_ok=True)

    validate, _ = validate_mod.run(str(spec_path))
    (reports / "validate.json").write_text(json.dumps(validate, default=list, indent=1), "utf-8")
    if "error" in validate:
        return {"action": "error", "error": validate["error"]}, 2

    versions = tool_versions()
    compare = None
    if any(v["view"] in ORTHO for v in spec.get("views", [])):
        rendered = blender("render_views.py", "--glb", raw, "--out", renders, "--spec", spec_path)
        versions["blender"] = rendered.get("blender", "unknown")
        if rendered.get("ok"):
            compare = blender("compare.py", "--spec", spec_path, "--renders", renders)
        else:
            compare = {"score": None, "views": [], "errors": rendered.get("errors", ["render failed"])}
        (reports / "compare.json").write_text(json.dumps(compare, indent=1), "utf-8")

    decision = loop_decide.run(str(asset), validate, compare, reset=reset)
    write_md(reports / "report.md", spec["name"], decision, validate, compare, versions)
    full = {"decision": decision, "validate": validate, "compare": compare, "versions": versions}
    (reports / "report.json").write_text(json.dumps(full, default=list, indent=1), "utf-8")
    out = {k: decision[k] for k in ("action", "verdict", "reason", "iteration", "score", "gaps")}
    if "ask_user" in decision:
        out["ask_user"] = decision["ask_user"]
    out["report"] = str(reports / "report.md")
    return out, {"ship": 0, "fix": 1, "escalate": 3}[decision["action"]]


def main(argv):
    pos = [a for a in argv if not a.startswith("--")]
    if len(pos) != 1:
        print(__doc__)
        return 2
    try:
        out, code = run(pos[0], reset="--reset" in argv)
    except (OSError, ValueError, KeyError) as ex:
        out, code = {"action": "error", "error": f"{type(ex).__name__}: {ex}"}, 2
    print(json.dumps(out, default=list))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
