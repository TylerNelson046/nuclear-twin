"""Phase F — dead-constant audit for the constants vault (config.py + physics/constants.py).

A constant is LIVE if a production module (outside the vault) references it, or a LIVE vault
constant's definition references it (transitively).  TEST-ONLY if only tests reference it.
DEAD otherwise.  ``python scripts/dead_constants_audit.py`` lists TEST-ONLY and DEAD names.
"""
from __future__ import annotations

import ast
from pathlib import Path

import sys as _sys
from pathlib import Path as _P
_sys.path.insert(0, str(_P(__file__).resolve().parent))
from _files import py_files  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
VAULT = ("config.py", "physics/constants.py")


def _names(node: ast.AST) -> set[str]:
    out = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
    out |= {n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute)}
    out |= {a.name for n in ast.walk(node) if isinstance(n, ast.ImportFrom) for a in n.names}
    out |= {c.args[1].value for c in ast.walk(node)
            if isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id in ("getattr", "hasattr")
            and len(c.args) >= 2 and isinstance(c.args[1], ast.Constant) and isinstance(c.args[1].value, str)}
    return out


def analyse() -> dict[str, list[str]]:
    files = py_files()
    defs: dict[str, ast.AST] = {}
    for v in VAULT:
        tree = ast.parse((ROOT / v).read_text())
        for node in tree.body:
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                tg = node.targets if isinstance(node, ast.Assign) else [node.target]
                for t in tg:
                    if isinstance(t, ast.Name) and t.id.isupper():
                        defs[t.id] = node
    prod_refs: set[str] = set()
    test_refs: set[str] = set()
    for f in files:
        if f in VAULT or f.startswith("scripts/"):
            continue
        tree = ast.parse((ROOT / f).read_text())
        # config re-exports via star-import are not tracked; attribute/Name refs cover use sites
        (test_refs if f.startswith("tests/") or f == "conftest.py" else prod_refs).update(_names(tree))
    def closure(roots: list[str]) -> set[str]:
        seen: set[str] = set()
        work = list(roots)
        while work:
            n = work.pop()
            if n in seen:
                continue
            seen.add(n)
            work.extend(r for r in _names(defs[n]) if r in defs and r not in seen)
        return seen

    live = closure([n for n in defs if n in prod_refs])
    kept_by_tests = closure([n for n in defs if n in test_refs])
    res: dict[str, list[str]] = {"test-only": [], "dead": []}
    for n in sorted(defs):
        if n in live:
            continue
        res["test-only" if n in kept_by_tests else "dead"].append(n)
    return res


if __name__ == "__main__":
    r = analyse()
    for k, v in r.items():
        print(f"{k}: {len(v)}")
        print("  " + ", ".join(v))
