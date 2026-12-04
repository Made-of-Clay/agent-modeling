#!/usr/bin/env python3
"""Decide the next step of the fix loop from the latest validate.py and compare.py reports.

Host Python 3.9+. Records each attempt in <asset_dir>/reports/history.json and returns one action:
  ship      no blockers, no majors (verdict SHIP, or SHIP_WITH_NOTES if there are warnings)
  fix       fix the listed gaps (max 5, highest priority first), then re-export, validate, compare
  escalate  stop and ask the user: iteration cap reached, or this attempt didn't beat the best one
            (fewer failed gates, or IoU up by >= min_improvement). Choices: accept, edit_spec, retry.
Severity: failed validate gates = blocker; compare failures = major; warnings = minor.
Limits (max_iterations, min_improvement) come from `render_compare` in pipeline/budgets.json.

Usage:
  python pipeline/scripts/loop_decide.py assets/<name> --validate assets/<name>/reports/validate.json \\
      [--compare assets/<name>/reports/compare.json] [--reset]
  --reset starts a new history (after the user edits the spec or chooses retry).
  A new history also starts automatically after a ship.
Prints one JSON line: {action, verdict, iteration, score, gaps, blockers, majors, minors, ...}.
Exit code: 0 ship, 1 fix, 3 escalate, 2 bad input.
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import budgets  # noqa: E402

# gate -> (priority, fix hint). Lower priority number = fix first.
GATE_HINTS = {
    "parts_present": (3, "Add or rename objects so every spec part exists with its exact name."),
    "scale": (4, "Scale the model to spec dimensions_m (apply scale), then re-export."),
    "origin": (4, "Re-export with export_glb.py (it sets the origin); check the spec origin mode."),
    "transforms_applied": (4, "Re-export with export_glb.py; don't edit the GLB by hand."),
    "tris": (5, "Run budget_report.py; cut segments/loops on the parts over budget."),
    "textures": (5, "Bake/resize textures to a power of two within texture_budget.max_size."),
    "glb_size": (5, "Smaller textures, KTX2 (install KTX-Software), or fewer tris."),
    "gltf_validator_raw": (6, "Read the validator messages; usually a re-export fixes them."),
    "gltf_validator_final": (6, "Re-run optimize.py from the raw GLB."),
    "normals": (6, "Recalculate normals; make sure every mesh has faces."),
    "empty_nodes": (6, "Delete empty objects or exclude them from export."),
    "unused_materials": (6, "Remove unused material slots."),
    "spec": (0, "The spec itself is invalid: run validate_spec.py and fix it (or ask the user)."),
}


def _gaps(validate, compare):
    gaps = []
    for g in validate.get("gates", []):
        if not g["ok"]:
            prio, hint = GATE_HINTS.get(g["gate"], (6, "See the gate message."))
            gaps.append({"priority": prio, "severity": "blocker", "what": g["gate"], "msg": g["msg"], "fix": hint})
    if compare:
        iou_min = compare.get("thresholds", {}).get("iou_min", 0)
        for v in compare.get("views", []):
            if v.get("wrong_facing"):
                gaps.append({"priority": 1, "severity": "major", "what": f"wrong_facing:{v['view']}",
                             "msg": f"mirrored model matches better ({v['iou_flipped']} vs {v['iou']})",
                             "fix": "The asset faces the wrong way: the front must face Blender -Y. Rotate 180° "
                                    "(or mirror) and apply.", "diff": v.get("diff")})
            elif v["iou"] < iou_min:
                gaps.append({"priority": 2, "severity": "major", "what": f"silhouette:{v['view']}",
                             "msg": f"IoU {v['iou']} < {iou_min} (aspect ref {v['aspect_ref']} vs model "
                                    f"{v['aspect_model']})",
                             "fix": "Compare the diff image: red = missing on the model, green = extra. "
                                    "Fix proportions of tier 1 parts first.", "diff": v.get("diff")})
        for err in compare.get("errors", []):
            gaps.append({"priority": 2, "severity": "major", "what": "compare", "msg": err,
                         "fix": "Render the spec views (render_views.py --spec) and rerun compare.py."})
    gaps.sort(key=lambda g: (g["priority"], g.get("what", "")))
    return gaps


def run(asset_dir, validate, compare=None, reset=False):
    rc = budgets.load()["render_compare"]
    hist_path = pathlib.Path(asset_dir) / "reports" / "history.json"
    history = [] if reset or not hist_path.is_file() else json.loads(hist_path.read_text("utf-8"))
    if history and history[-1].get("action") == "ship":
        history = []  # a ship ends the loop; later changes start a new one
    gaps = _gaps(validate, compare)
    blockers = [g for g in gaps if g["severity"] == "blocker"]
    majors = [g for g in gaps if g["severity"] == "major"]
    minors = list(validate.get("warnings", []))
    if compare is None or compare.get("score") is None and not compare.get("errors"):
        minors.append("no silhouette compare (no orthographic reference view)")
    score = compare.get("score") if compare else None
    iteration = len(history) + 1
    entry = {"iteration": iteration, "score": score, "blockers": len(blockers), "majors": len(majors)}

    if not blockers and not majors:
        action, reason = "ship", "all gates pass"
    elif iteration >= rc["max_iterations"]:
        action, reason = "escalate", f"iteration cap ({rc['max_iterations']}) reached"
    elif history:
        best_blockers = min(h["blockers"] for h in history)
        scores = [h["score"] for h in history if h["score"] is not None]
        better_blockers = len(blockers) < best_blockers
        better_score = score is not None and (not scores or score >= max(scores) + rc["min_improvement"])
        if better_blockers or better_score:
            action, reason = "fix", "improved on the best attempt so far"
        else:
            action, reason = "escalate", "no improvement over the best attempt (stalled or oscillating)"
    else:
        action, reason = "fix", "first attempt"
    entry["action"] = action
    hist_path.parent.mkdir(parents=True, exist_ok=True)
    hist_path.write_text(json.dumps(history + [entry], indent=1), "utf-8")

    verdict = ("SHIP" if not minors else "SHIP_WITH_NOTES") if action == "ship" else "NO_SHIP"
    report = {"action": action, "verdict": verdict, "reason": reason, "iteration": iteration,
              "max_iterations": rc["max_iterations"], "score": score,
              "gaps": gaps[:5] if action == "fix" else gaps,
              "blockers": len(blockers), "majors": len(majors), "minors": minors,
              "history": [{k: h[k] for k in ("iteration", "score", "blockers", "majors")} for h in history + [entry]]}
    if action == "escalate":
        report["ask_user"] = {
            "choices": ["accept", "edit_spec", "retry"],
            "show": [g["diff"] for g in gaps if g.get("diff")],
            "note": "Show the diff images and gaps. accept = ship as is; edit_spec = fix the spec, then rerun "
                    "with --reset; retry = more fix iterations, rerun with --reset.",
        }
    return report


def main(argv):
    pos = [a for i, a in enumerate(argv) if not a.startswith("--")
           and (i == 0 or argv[i - 1] not in ("--validate", "--compare"))]
    opt = lambda k: argv[argv.index(k) + 1] if k in argv else None  # noqa: E731
    if len(pos) != 1 or not opt("--validate"):
        print(__doc__)
        return 2
    try:
        validate = json.loads(pathlib.Path(opt("--validate")).read_text("utf-8"))
        compare = json.loads(pathlib.Path(opt("--compare")).read_text("utf-8")) if opt("--compare") else None
        report = run(pos[0], validate, compare, reset="--reset" in argv)
    except (OSError, ValueError, KeyError) as ex:
        print(json.dumps({"action": "error", "error": f"{type(ex).__name__}: {ex}"}))
        return 2
    print(json.dumps(report))
    return {"ship": 0, "fix": 1, "escalate": 3}[report["action"]]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
