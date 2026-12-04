"""Load pipeline/budgets.json (validated against pipeline/schemas/budgets.schema.json). Stdlib only.

Usage:
  python pipeline/scripts/budgets.py prop        # prints that class's limits as JSON
  from budgets import load, for_class            # for_class("prop") -> dict, raises BudgetError
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from schema_lite import check  # noqa: E402

PIPELINE = pathlib.Path(__file__).resolve().parents[1]
BUDGETS = PIPELINE / "budgets.json"
SCHEMA = PIPELINE / "schemas" / "budgets.schema.json"


class BudgetError(ValueError):
    pass


def load(path=None):
    path = pathlib.Path(path or BUDGETS)
    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError) as ex:
        raise BudgetError(f"cannot read {path}: {ex}") from None
    errs = check(data, json.loads(SCHEMA.read_text("utf-8")))
    if errs:
        raise BudgetError(f"{path} is invalid: " + "; ".join(f"{e['path']} {e['msg']}" for e in errs))
    return data


def for_class(asset_class, path=None):
    """Limits for one class, with the global compression default filled in."""
    data = load(path)
    if asset_class not in data["classes"]:
        raise BudgetError(f"unknown asset_class {asset_class!r}; one of {sorted(data['classes'])}")
    return {"compression": data["compression"], **data["classes"][asset_class]}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    try:
        print(json.dumps(for_class(sys.argv[1])))
    except BudgetError as ex:
        print(json.dumps({"ok": False, "error": str(ex)}))
        sys.exit(1)
