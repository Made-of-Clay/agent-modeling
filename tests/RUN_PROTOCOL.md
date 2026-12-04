# Phase 8 run protocol

How to test the skills with any agent or model. One run = one model on one case.

## Cases
| case | kind | reference |
|---|---|---|
| `mug` | simple prop | `tests/references/mug/` |
| `radio` | medium hard-surface | `tests/references/radio/` |
| `cactus` | organic-ish | `tests/references/cactus/` |

The references are synthetic renders (`tests/references/make_references.py`), not photos: plain background,
orthographic front and side views, one perspective 3/4 view. True dimensions are in `tests/truth/` (hidden from runs).

## Prompt for the agent under test
Replace `<case>` and `<tag>` (short model tag, `a-z0-9`, e.g. `haiku`):

```
Make a 3D asset from a reference, following the skill in .agents/skills/asset-from-reference/SKILL.md
(read it first, and read any other skill it tells you to use when you reach that step).
Reference: tests/references/<case>/ (read brief.md, then look at every image).
Asset name: <case>_<tag>   (so the asset folder is assets/<case>_<tag>/)

Test conditions:
- The user has already approved whatever spec you write: don't wait for approval.
- If the pipeline escalates (asks the user), the user's answer is "accept".
- If the skill says to ask the user to edit the spec, edit it yourself (the user agrees), then continue as the
  skill says for "edit spec". Mention it in your reply.
- Only create or change files under assets/<case>_<tag>/. Don't edit skills, pipeline/, vendor/ or tests/.
- Don't read tests/truth/, tests/results* or other assets/ folders.

When finished, reply with: the final verdict, the number of check iterations, the final IoU, and every place
where the skill instructions were unclear, wrong, or made you guess.
```

## Recording
After the run, add a line to `tests/runs.json`: `{"asset": "<case>_<tag>", "model": "...", "tokens": N,
"tool_uses": N, "minutes": N, "feedback": "..."}`. Then build the table:

```
python tests/collect_results.py
```

It reads each run's `assets/<asset>/reports/` and `tests/truth/`, and writes `tests/results.md`.
