"""Locate Node packages in both a repo checkout and an installed dependency.

Repo checkout:   <repo>/node_modules/<pkg>              (pnpm install at the root)
Legacy checkout: <repo>/pipeline/node_modules/<pkg>
Installed:       <project>/node_modules/.pnpm/agent-modeling@.../node_modules/<pkg>
                 (pnpm puts a package's deps next to it in the virtual store)
"""
import pathlib

PIPELINE = pathlib.Path(__file__).resolve().parents[1]


def search_roots():
    roots = [PIPELINE / "node_modules", PIPELINE.parent / "node_modules"]
    installed = PIPELINE.parent.parent
    if installed.name == "node_modules":
        roots.append(installed)
    return roots


def package_dir(*parts):
    """Return the first existing package path, or None."""
    for root in search_roots():
        path = root.joinpath(*parts)
        if path.exists():
            return path
    return None
